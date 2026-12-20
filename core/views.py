"""Кабинет заведения: вход, бронирования, история, настройки."""
from datetime import datetime, time, timedelta

from django.contrib import messages
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from accounts.decorators import venue_required
from accounts.models import Account
from accounts.services import login_throttled, record_login_failure
from domain.booking import can_report_no_show
from meetings.models import Booking, CocktailIssue, MeetingOutcome
from meetings.services import venue_confirm_no_show, venue_nobody_came, venue_hours
from support.audit import audit
from .models import City, Venue, VenueClosedSlot
from .timezones import TIMEZONES

WEEKDAYS = [(i, name) for i, name in enumerate(['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'], start=1)]
HOURS = [f'{h:02d}:00' for h in range(24)]


def _booking_view(venue, booking):
    now = timezone.now()
    a = booking.participant_a
    b = booking.participant_b
    pa = getattr(a, 'profile', None)
    pb = getattr(b, 'profile', None)
    reporter = booking.no_show_reported_by
    in_action_window = (booking.status == 'CONFIRMED' and booking.slot_start
                        and can_report_no_show(booking.slot_start, now))
    return {
        'booking': booking,
        'a': a, 'b': b,
        'a_name': pa.name if pa else a.email,
        'b_name': pb.name if pb else b.email,
        'late': booking.late_participant,
        'has_no_show_report': reporter is not None,
        'reporter': reporter,
        'reported_no_show': booking.other_participant(reporter) if reporter else None,
        'can_confirm_no_show': in_action_window and reporter is not None,
        'can_nobody_came': in_action_window,
        'cocktails': CocktailIssue.objects.filter(booking=booking).count(),
    }


def _history_view(booking):
    outcome = MeetingOutcome.objects.filter(booking=booking).first()
    a = booking.participant_a
    b = booking.participant_b
    pa = getattr(a, 'profile', None)
    pb = getattr(b, 'profile', None)
    return {
        'booking': booking,
        'a_name': pa.name if pa else a.email,
        'b_name': pb.name if pb else b.email,
        'outcome': outcome,
        'cocktails': CocktailIssue.objects.filter(booking=booking).count(),
    }


@require_http_methods(['GET', 'POST'])
def venue_login(request):
    if request.method == 'POST':
        if login_throttled(request):
            messages.error(request, 'Слишком много попыток входа — попробуйте позже')
            return render(request, 'venue/login.html', {})

        email = (request.POST.get('email') or '').strip().lower()
        password = request.POST.get('password') or ''
        account = Account.objects.filter(email=email, role=Account.Role.VENUE_REP).first()

        if account and account.locked_until and account.locked_until > timezone.now():
            messages.error(request, 'Слишком много неверных попыток — попробуйте позже')
            return render(request, 'venue/login.html', {})

        if account and check_password(password, account.password):
            account.failed_logins = 0
            account.locked_until = None
            account.save(update_fields=['failed_logins', 'locked_until'])
            request.session['venue_account_id'] = account.pk
            request.session.cycle_key()
            audit('VENUE_LOGIN_SUCCESS', 'account', account.pk, actor_id=account.pk)
            return redirect('venue_cabinet')

        record_login_failure(request)

        if account:
            account.failed_logins += 1
            if account.failed_logins >= 5:
                account.locked_until = timezone.now() + timedelta(minutes=15)
                account.failed_logins = 0
                audit('VENUE_LOGIN_LOCKED', 'account', account.pk, actor_id=account.pk,
                      details={'email': email})
            else:
                audit('VENUE_LOGIN_FAILED', 'account', account.pk, actor_id=account.pk,
                      details={'email': email})
            account.save(update_fields=['failed_logins', 'locked_until'])
        else:
            audit('VENUE_LOGIN_FAILED', 'account', '', actor_id='',
                  details={'email': email, 'reason': 'not_found'})

        messages.error(request, 'Неверный email или пароль')
    return render(request, 'venue/login.html', {})


@require_http_methods(['POST'])
def venue_logout(request):
    account_id = request.session.get('venue_account_id')
    request.session.flush()
    if account_id:
        audit('VENUE_LOGOUT', 'account', account_id, actor_id=account_id)
    return redirect('venue_login')


@venue_required
def venue_cabinet(request):
    venue = request.venue
    tab = request.GET.get('tab', 'today')
    now = timezone.now()
    tz = venue.tz()
    now_local = timezone.localtime(now, timezone=tz)
    today_start = timezone.make_aware(datetime.combine(now_local.date(), time(0, 0)), timezone=tz)
    today_end = today_start + timedelta(days=1)

    context = {'active_tab': tab, 'venue': venue}

    if tab == 'history':
        bookings = Booking.objects.filter(venue=venue, status__in=['COMPLETED', 'CANCELLED', 'NOT_HELD'])
        context['history'] = [_history_view(b) for b in bookings.order_by('-slot_start', '-created_at')]
    elif tab == 'settings':
        context.update({
            'cities': City.objects.order_by('name'),
            'weekdays': WEEKDAYS,
            'hours': HOURS,
            'closed_slots': VenueClosedSlot.objects.filter(venue=venue),
            'venue_hours': venue_hours(venue),
            'open_hour': f'{venue.open_time.hour:02d}',
            'close_hour': f'{venue.close_time.hour:02d}',
            'timezones': TIMEZONES,
        })
    else:  # today
        today_bookings = Booking.objects.filter(
            venue=venue, status='CONFIRMED',
            slot_start__gte=today_start, slot_start__lt=today_end,
        )
        active = [b for b in today_bookings if b.slot_start <= now <= b.slot_start + timedelta(hours=1)]
        future = [b for b in today_bookings if b.slot_start > now]
        context['active'] = [_booking_view(venue, b) for b in sorted(active, key=lambda x: x.slot_start)]
        context['future'] = [_booking_view(venue, b) for b in sorted(future, key=lambda x: x.slot_start)]
        context['today'] = now_local.date()

    return render(request, 'venue/cabinet.html', context)


@venue_required
@require_http_methods(['POST'])
def venue_confirm_no_show_view(request, booking_id):
    booking = Booking.objects.filter(pk=booking_id, venue=request.venue).first()
    if not booking:
        messages.error(request, 'Бронь не найдена')
        return redirect('venue_cabinet')
    try:
        venue_confirm_no_show(request.venue, booking, actor_id=f'venue:{request.venue_account.pk}')
        messages.success(request, 'Неявка подтверждена, бронирование завершено')
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect(f'/venue/?tab=today')


@venue_required
@require_http_methods(['POST'])
def venue_nobody_came_view(request, booking_id):
    booking = Booking.objects.filter(pk=booking_id, venue=request.venue).first()
    if not booking:
        messages.error(request, 'Бронь не найдена')
        return redirect('venue_cabinet')
    try:
        venue_nobody_came(request.venue, booking, actor_id=f'venue:{request.venue_account.pk}')
        messages.success(request, 'Бронирование завершено как «не состоявшееся»')
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect(f'/venue/?tab=today')


@venue_required
@require_http_methods(['POST'])
def venue_settings(request):
    venue = request.venue
    form_type = request.POST.get('form_type')

    if form_type == 'password':
        current = request.POST.get('current_password') or ''
        new = request.POST.get('new_password') or ''
        new2 = request.POST.get('new_password2') or ''
        if not check_password(current, request.venue_account.password):
            messages.error(request, 'Неверный текущий пароль')
        elif len(new) < 8:
            messages.error(request, 'Новый пароль должен быть не короче 8 символов')
        elif new != new2:
            messages.error(request, 'Пароли не совпадают')
        else:
            try:
                validate_password(new)
            except ValidationError as exc:
                for msg in exc.messages:
                    messages.error(request, msg)
            else:
                request.venue_account.password = make_password(new)
                request.venue_account.save(update_fields=['password'])
                audit('VENUE_PASSWORD_CHANGED', 'account', request.venue_account.pk, actor_id=request.venue_account.pk)
                messages.success(request, 'Пароль изменён')
        return redirect('/venue/?tab=settings')

    if form_type == 'add_closed_slot':
        try:
            weekday = int(request.POST.get('weekday'))
            hour = request.POST.get('hour')  # 'HH:00'
            t = time(int(hour.split(':')[0]))
        except (TypeError, ValueError):
            messages.error(request, 'Неверно указан слот')
            return redirect('/venue/?tab=settings')
        VenueClosedSlot.objects.get_or_create(venue=venue, weekday=weekday, time=t)
        audit('VENUE_SLOT_CLOSED', 'venue', venue.pk, actor_id=request.venue_account.pk,
              details={'weekday': weekday, 'time': f'{t:%H:%M}'})
        messages.success(request, 'Слот закрыт')
        return redirect('/venue/?tab=settings')

    if form_type == 'remove_closed_slot':
        try:
            slot_id = int(request.POST.get('slot_id'))
        except (TypeError, ValueError):
            slot_id = 0
        slot = VenueClosedSlot.objects.filter(pk=slot_id, venue=venue).first()
        if slot:
            audit('VENUE_SLOT_OPENED', 'venue', venue.pk, actor_id=request.venue_account.pk,
                  details={'weekday': slot.weekday, 'time': f'{slot.time:%H:%M}'})
            slot.delete()
            messages.success(request, 'Слот снова доступен')
        return redirect('/venue/?tab=settings')

    # Основные настройки (город задаёт организатор и не редактируется заведением)
    name = (request.POST.get('name') or '').strip()
    if not name:
        messages.error(request, 'Укажите название заведения')
        return redirect('/venue/?tab=settings')

    try:
        open_t = time(int(request.POST.get('open_hour') or '10'))
        close_t = time(int(request.POST.get('close_hour') or '23'))
        tables = int(request.POST.get('tables_count') or '1')
        rate = int(request.POST.get('rate') or '0')
    except (TypeError, ValueError):
        messages.error(request, 'Неверно заполнены поля')
        return redirect('/venue/?tab=settings')

    if not (1 <= tables <= 1000):
        messages.error(request, 'Количество столиков должно быть от 1 до 1000')
        return redirect('/venue/?tab=settings')
    if not (0 <= rate <= 1_000_000):
        messages.error(request, 'Некорректная ставка за коктейль')
        return redirect('/venue/?tab=settings')

    venue.name = name
    venue.address = (request.POST.get('address') or '').strip()
    venue.open_time = open_t
    venue.close_time = close_t
    venue.tables_count = max(1, tables)
    venue.rate = max(0, rate)
    venue.paused = request.POST.get('paused') == 'on'
    tz_value = (request.POST.get('timezone') or '').strip()
    if tz_value in dict(TIMEZONES):
        venue.timezone = tz_value
    venue.save()
    audit('VENUE_SETTINGS_UPDATED', 'venue', venue.pk, actor_id=request.venue_account.pk,
          details={'name': venue.name, 'open_time': f'{open_t:%H:%M}', 'close_time': f'{close_t:%H:%M}',
                   'tables_count': venue.tables_count, 'timezone': venue.timezone})
    messages.success(request, 'Настройки сохранены')
    return redirect('/venue/?tab=settings')
