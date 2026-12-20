"""Бизнес-логика встреч: подбор, бронирование, исходы, неявки, коктейли."""
import random
from datetime import datetime, time, timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import Account
from core.models import Venue, VenueClosedSlot
from domain.booking import (
    transition, InvalidTransition,
    PENDING, PROPOSED, CONFIRMED, CANCELLED, COMPLETED, NOT_HELD,
    can_mark_late, can_report_no_show,
)
from domain.matching import is_compatible
from domain.outcomes import resolve_outcome, block_until, HELD, AUTO_HELD
from ledger.services import get_balance, spend
from support.audit import audit
from support.models import NotificationEvent
from support.services import notify_venue
from .models import (
    Booking, MatchQueue, SlotOccupancy, MeetingOutcome, Rating, CocktailIssue, Blocking,
)

ACTIVE_STATUSES = ['PENDING', 'PROPOSED', 'CONFIRMED']
RATING_VALUES = ('LIKED', 'DISLIKED', 'UNRATED')


# ---------- Подбор пары ----------

def load_candidate(account):
    profile = getattr(account, 'profile', None)
    if not profile:
        return None
    return {
        'account_id': account.pk,
        'gender': profile.gender,
        'city_id': profile.city_id,
        'age': profile.age,
        'age_from': profile.age_from,
        'age_to': profile.age_to,
        'balance_parts': get_balance(account)['parts'],
        'has_active_blocking': account.blockings.filter(active=True, until__gt=timezone.now()).exists(),
        'has_active_booking': has_active_booking(account),
    }


def has_active_booking(account):
    return Booking.objects.filter(status__in=ACTIVE_STATUSES).filter(
        Q(participant_a=account) | Q(participant_b=account)
    ).exists()


def start_search(account):
    candidate = load_candidate(account)
    if not candidate:
        raise ValueError('Сначала заполните анкету')
    if candidate['balance_parts'] < 1:
        raise ValueError('Недостаточно участий — пополните пакет')
    if candidate['has_active_blocking']:
        raise ValueError('Подбор недоступен: действует ограничение')
    if candidate['has_active_booking']:
        raise ValueError('Вы уже состоите в активной паре')

    MatchQueue.objects.get_or_create(account=account)
    booking = _try_pair(account, candidate)
    if booking:
        return {'status': 'MATCHED', 'booking': booking}
    return {'status': 'WAITING', 'booking': None}


def stop_search(account):
    MatchQueue.objects.filter(account=account).delete()
    return {'status': 'STOPPED'}


def matching_status(account):
    return {
        'searching': MatchQueue.objects.filter(account=account).exists(),
        'active_booking': Booking.objects.filter(status__in=ACTIVE_STATUSES).filter(
            Q(participant_a=account) | Q(participant_b=account)
        ).first(),
    }


def _try_pair(account, candidate):
    entries = list(MatchQueue.objects.exclude(account=account).order_by('created_at'))
    random.shuffle(entries)
    for entry in entries:
        other = entry.account
        other_candidate = load_candidate(other)
        if not other_candidate or not is_compatible(candidate, other_candidate):
            continue
        booking = _create_pair(account, other)
        if booking:
            return booking
    return None


@transaction.atomic
def _create_pair(a, b):
    pks = sorted([a.pk, b.pk])
    list(Account.objects.select_for_update().filter(pk__in=pks).order_by('pk').values_list('pk', flat=True))
    if has_active_booking(a) or has_active_booking(b):
        return None
    booking = Booking.objects.create(status='PENDING', participant_a=a, participant_b=b)
    MatchQueue.objects.filter(account__in=[a, b]).delete()
    audit(
        'BOOKING_CREATED', 'booking', booking.pk, actor_id='system',
        details={'participant_a': a.pk, 'participant_b': b.pk},
    )
    for participant in (a, b):
        NotificationEvent.objects.create(
            type='PAIR_FOUND', channel='IN_APP', recipient_type='ACCOUNT',
            recipient_id=str(participant.pk), payload={'booking_id': booking.pk},
            idempotency_key=f'pair:{booking.pk}:{participant.pk}',
        )
    return booking


# ---------- Слоты заведения ----------

def venue_hours(venue):
    """Список часов начала слотов (часовые слоты в границах времени работы)."""
    start = venue.open_time.hour
    end = venue.close_time.hour
    if end <= start:
        end = start + 1
    return list(range(start, end))


def get_slots_for_date(venue, date):
    tz = venue.tz()
    slots = []
    start_dt = datetime.combine(date, venue.open_time)
    end_dt = datetime.combine(date, venue.close_time)
    if end_dt <= start_dt:
        end_dt += timedelta(days=1)
    current = start_dt
    while current < end_dt:
        start = timezone.make_aware(current, timezone=tz)
        occupied = SlotOccupancy.objects.filter(venue=venue, start_at=start).count()
        closed = VenueClosedSlot.objects.filter(
            venue=venue, weekday=date.isoweekday(), time=current.time()
        ).exists()
        slots.append({
            'hour': current.hour,
            'start_at': start,
            'occupied': occupied,
            'closed': closed,
            'available': (not closed) and occupied < venue.tables_count,
        })
        current += timedelta(hours=1)
    return slots


def parse_slot(date_str, hour_str, tz=None):
    d = datetime.strptime(date_str, '%Y-%m-%d').date()
    h = int(hour_str)
    naive = datetime.combine(d, time(h))
    if tz is not None:
        return timezone.make_aware(naive, timezone=tz)
    return timezone.make_aware(naive)


def _occupy_slot(venue, start_at, booking):
    venue = Venue.objects.select_for_update().get(pk=venue.pk)
    local = timezone.localtime(start_at, timezone=venue.tz())
    if VenueClosedSlot.objects.filter(venue=venue, weekday=local.isoweekday(), time=local.time()).exists():
        raise ValueError('Слот закрыт — выберите другое время')
    count = SlotOccupancy.objects.filter(venue=venue, start_at=start_at).count()
    if count >= venue.tables_count:
        raise ValueError('Слот занят — выберите другое время')
    SlotOccupancy.objects.create(venue=venue, start_at=start_at, seq=count + 1, booking=booking)


# ---------- Бронирование ----------

def _booking_state(booking):
    return {
        'status': booking.status,
        'venue_id': booking.venue_id,
        'slot_start': booking.slot_start,
        'pending_slot_start': booking.pending_slot_start,
        'mutual_cancel_proposer': booking.mutual_cancel_proposer_id,
    }


@transaction.atomic
def propose(account, booking, venue, slot_start):
    if slot_start.hour not in venue_hours(venue):
        raise ValueError('Выбранное время вне графика работы заведения')
    try:
        new = transition(_booking_state(booking), {'type': 'PROPOSE', 'venue_id': venue.pk, 'slot_start': slot_start})
    except InvalidTransition as exc:
        raise ValueError(str(exc))
    booking.status = new['status']
    booking.venue = venue
    booking.slot_start = new['slot_start']
    booking.proposer = account
    booking.save()
    audit(
        'BOOKING_PROPOSED', 'booking', booking.pk, actor_id=account.pk,
        details={'venue_id': venue.pk, 'slot_start': slot_start.isoformat()},
    )
    return booking


@transaction.atomic
def confirm(account, booking):
    if booking.proposer_id == account.pk:
        raise ValueError('Подтвердить должен второй участник')
    try:
        new = transition(_booking_state(booking), {'type': 'CONFIRM'})
    except InvalidTransition as exc:
        raise ValueError(str(exc))

    if get_balance(booking.participant_a)['parts'] < 1 or get_balance(booking.participant_b)['parts'] < 1:
        raise ValueError('Недостаточно участий')

    _occupy_slot(booking.venue, booking.slot_start, booking)
    booking.status = new['status']
    booking.confirmed_at = timezone.now()
    booking.save()
    audit('BOOKING_CONFIRMED', 'booking', booking.pk, actor_id=account.pk,
          details={'slot_start': booking.slot_start.isoformat() if booking.slot_start else None})
    return booking


@transaction.atomic
def cancel(account, booking):
    try:
        new = transition(_booking_state(booking), {'type': 'CANCEL', 'now': timezone.now()})
    except InvalidTransition as exc:
        raise ValueError(str(exc))
    booking.status = new['status']
    booking.cancelled_at = timezone.now()
    booking.closed_reason = 'CANCEL'
    booking.save()
    SlotOccupancy.objects.filter(booking=booking).delete()
    audit('BOOKING_CANCELLED', 'booking', booking.pk, actor_id=account.pk,
          details={'cancelled_at': booking.cancelled_at.isoformat()})
    return booking


@transaction.atomic
def propose_mutual_cancel(account, booking):
    try:
        new = transition(_booking_state(booking), {'type': 'MUTUAL_CANCEL_PROPOSE',
                                                   'account_id': account.pk, 'now': timezone.now()})
    except InvalidTransition as exc:
        raise ValueError(str(exc))
    booking.mutual_cancel_proposer = account
    booking.mutual_cancel_requested_at = timezone.now()
    booking.save()
    other = booking.other_participant(account)
    NotificationEvent.objects.create(
        type='MUTUAL_CANCEL_REQUESTED', channel='IN_APP', recipient_type='ACCOUNT',
        recipient_id=str(other.pk), payload={'booking_id': booking.pk},
        idempotency_key=f'mutual-cancel:{booking.pk}:{other.pk}',
    )
    audit('BOOKING_MUTUAL_CANCEL_PROPOSED', 'booking', booking.pk, actor_id=account.pk)
    return booking


@transaction.atomic
def confirm_mutual_cancel(account, booking):
    try:
        new = transition(_booking_state(booking), {'type': 'MUTUAL_CANCEL_CONFIRM', 'account_id': account.pk})
    except InvalidTransition as exc:
        raise ValueError(str(exc))
    booking.status = new['status']
    booking.cancelled_at = timezone.now()
    booking.mutual_cancel_proposer = None
    booking.closed_reason = 'MUTUAL_CANCEL'
    booking.save()
    SlotOccupancy.objects.filter(booking=booking).delete()
    audit('BOOKING_MUTUAL_CANCEL_CONFIRMED', 'booking', booking.pk, actor_id=account.pk)
    return booking


@transaction.atomic
def mark_late(account, booking):
    if booking.status != CONFIRMED or not booking.slot_start:
        raise ValueError('Опоздание отмечается только по подтверждённой встрече')
    if not can_mark_late(booking.slot_start, timezone.now()):
        raise ValueError('Кнопка «я опаздываю» доступна с 30 минут до начала и до 5 минут после')
    booking.late_participant = account
    booking.late_at = timezone.now()
    booking.save()

    other = booking.other_participant(account)
    NotificationEvent.objects.create(
        type='LATE_NOTICE', channel='IN_APP', recipient_type='ACCOUNT',
        recipient_id=str(other.pk), payload={'booking_id': booking.pk, 'late_account': account.pk},
        idempotency_key=f'late:{booking.pk}:{other.pk}',
    )
    if booking.venue:
        local_slot = timezone.localtime(booking.slot_start, timezone=booking.venue.tz())
        notify_venue(
            booking.venue,
            f'⏰ Участник {account.email} опаздывает на встречу #{booking.pk} '
            f'({local_slot.strftime("%d.%m %H:%M")}).',
            'LATE_NOTICE', f'late-venue:{booking.pk}',
        )
    audit('LATE_MARKED', 'booking', booking.pk, actor_id=account.pk)
    return booking


@transaction.atomic
def report_no_show(account, booking):
    if booking.status != CONFIRMED or not booking.slot_start:
        raise ValueError('Отметить неявку можно только по подтверждённой встрече')
    if not can_report_no_show(booking.slot_start, timezone.now()):
        raise ValueError('Отметить неявку можно через 10 минут после начала встречи')
    if booking.no_show_reported_by_id:
        raise ValueError('Неявка уже отмечена')
    booking.no_show_reported_by = account
    booking.no_show_reported_at = timezone.now()
    booking.save()

    if booking.venue:
        no_show = booking.other_participant(account)
        notify_venue(
            booking.venue,
            f'🚨 Участник {account.email} сообщил, что его пара ({no_show.email}) не пришла '
            f'на встречу #{booking.pk}. Подтвердите неявку в кабинете заведения.',
            'NO_SHOW_REPORT', f'no-show:{booking.pk}',
        )
    audit('NO_SHOW_REPORTED', 'booking', booking.pk, actor_id=account.pk)
    return booking


@transaction.atomic
def save_rating(account, booking, value):
    if booking.status != COMPLETED:
        raise ValueError('Оценить можно только состоявшуюся встречу')
    if value not in RATING_VALUES:
        raise ValueError('Некорректная оценка')
    Rating.objects.update_or_create(booking=booking, participant=account, defaults={'value': value})
    audit('RATING_SAVED', 'booking', booking.pk, actor_id=account.pk, details={'value': value})
    return value


@transaction.atomic
def request_repeat(account, booking):
    if booking.status not in (COMPLETED, CANCELLED, NOT_HELD):
        raise ValueError('Повтор доступен после завершения или отмены встречи')
    if Booking.objects.filter(repeat_of=booking).exists():
        raise ValueError('Повторная встреча уже запрошена')
    other = booking.other_participant(account)
    if has_active_booking(account) or has_active_booking(other):
        raise ValueError('Один из участников уже состоит в активной паре')
    if get_balance(account)['parts'] < 1 or get_balance(other)['parts'] < 1:
        raise ValueError('Недостаточно участий для повторной встречи')

    new_booking = Booking.objects.create(
        status=PENDING, participant_a=account, participant_b=other, repeat_of=booking,
    )
    audit('BOOKING_REPEAT_REQUESTED', 'booking', new_booking.pk, actor_id=account.pk,
          details={'repeat_of': booking.pk})
    NotificationEvent.objects.create(
        type='REPEAT_REQUESTED', channel='IN_APP', recipient_type='ACCOUNT',
        recipient_id=str(other.pk), payload={'booking_id': new_booking.pk},
        idempotency_key=f'repeat:{new_booking.pk}:{other.pk}',
    )
    return new_booking


# ---------- Действия заведения ----------

def _ensure_venue_booking(venue, booking):
    if booking.venue_id != venue.pk:
        raise ValueError('Бронь не относится к этому заведению')
    if booking.status != CONFIRMED or not booking.slot_start:
        raise ValueError('Действие доступно только по активной брони')
    if not can_report_no_show(booking.slot_start, timezone.now()):
        raise ValueError('Действие доступно через 10 минут после начала встречи')


@transaction.atomic
def venue_confirm_no_show(venue, booking, actor_id='system'):
    """Заведение подтверждает неявку одного участника и завершает бронирование."""
    _ensure_venue_booking(venue, booking)
    if booking.no_show_reported_by_id is None:
        raise ValueError('Нет отчёта о неявке от участника')
    no_show = booking.other_participant(booking.no_show_reported_by)
    audit('NO_SHOW_CONFIRMED', 'booking', booking.pk, actor_id=actor_id,
          details={'no_show': no_show.pk, 'reported_by': booking.no_show_reported_by_id})
    return close_meeting(booking, no_show_participant=no_show, actor_id=actor_id)


@transaction.atomic
def venue_nobody_came(venue, booking, actor_id='system'):
    """Заведение отмечает, что никто не пришёл."""
    _ensure_venue_booking(venue, booking)
    audit('NO_SHOW_BOTH_CONFIRMED', 'booking', booking.pk, actor_id=actor_id)
    return close_meeting(booking, nobody_came=True, actor_id=actor_id)


# ---------- Завершение ----------

@transaction.atomic
def close_meeting(booking, no_show_participant=None, nobody_came=False, actor_id='system'):
    """Идемпотентное завершение встречи: исход, списание, блокировки, коктейли."""
    result = resolve_outcome(
        booking.participant_a_id,
        booking.participant_b_id,
        no_show_participant_id=(no_show_participant.pk if no_show_participant else None),
        nobody_came=nobody_came,
    )

    # Идемпотентно и безопасно при гонке: get_or_create вернёт уже существующий исход.
    _, created = MeetingOutcome.objects.get_or_create(
        booking=booking,
        defaults={'outcome': result['outcome'], 'reason': result['reason'], 'completed_at': timezone.now()},
    )
    if not created:
        return None

    booking.status = COMPLETED if result['outcome'] == HELD else NOT_HELD
    booking.closed_reason = result['reason']
    booking.completed_at = timezone.now()
    if no_show_participant is not None:
        booking.no_show_participant = no_show_participant
    booking.save()

    if result['spend_a']:
        spend(booking.participant_a, 1, 'Booking', str(booking.pk),
              f'spend:{booking.pk}:{booking.participant_a_id}', actor_id=actor_id)
    if result['spend_b']:
        spend(booking.participant_b, 1, 'Booking', str(booking.pk),
              f'spend:{booking.pk}:{booking.participant_b_id}', actor_id=actor_id)

    window_closed = booking.slot_start + timedelta(hours=1) if booking.slot_start else timezone.now()
    if result['block_a']:
        until = block_until(window_closed)
        Blocking.objects.create(account=booking.participant_a, until=until,
                                reason=f'Неявка на встречу {booking.pk}')
        audit('BLOCK_CREATED', 'account', booking.participant_a_id, actor_id=actor_id,
              details={'booking_id': booking.pk, 'until': until.isoformat()})
    if result['block_b']:
        until = block_until(window_closed)
        Blocking.objects.create(account=booking.participant_b, until=until,
                                reason=f'Неявка на встречу {booking.pk}')
        audit('BLOCK_CREATED', 'account', booking.participant_b_id, actor_id=actor_id,
              details={'booking_id': booking.pk, 'until': until.isoformat()})

    if booking.venue:
        source = CocktailIssue.Source.HELD if result['reason'] == AUTO_HELD else CocktailIssue.Source.SOLO
        for key in result['cocktails']:
            participant = booking.participant_a if key == 'a' else booking.participant_b
            CocktailIssue.objects.create(
                venue=booking.venue, booking=booking, participant=participant,
                source=source, created_by=str(actor_id),
            )
            audit('COCKTAIL_ISSUED', 'cocktail', booking.pk, actor_id=actor_id,
                  details={'participant': participant.pk, 'venue_id': booking.venue_id, 'source': source})

    audit(
        'BOOKING_COMPLETED', 'booking', booking.pk, actor_id=actor_id,
        details={
            'outcome': result['outcome'],
            'reason': result['reason'],
            'spend_a': result['spend_a'],
            'spend_b': result['spend_b'],
            'block_a': result['block_a'],
            'block_b': result['block_b'],
            'cocktails': len(result['cocktails']),
        },
    )
    return result
