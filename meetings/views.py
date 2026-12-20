from datetime import timedelta

from django.contrib import messages
from django.db.models import Q
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from accounts.decorators import participant_required
from core.models import Venue
from domain.booking import can_cancel, can_propose_mutual_cancel, can_mark_late, can_report_no_show, can_reschedule
from support.models import ThreatSignal
from . import services
from .models import Booking, Rating, CocktailIssue

RATING_CHOICES = [
    ('LIKED', 'Понравилось'),
    ('DISLIKED', 'Не понравилось'),
    ('UNRATED', 'Не оценивать'),
]


def _get_booking(account, booking_id):
    return Booking.objects.filter(pk=booking_id).filter(
        Q(participant_a=account) | Q(participant_b=account)
    ).first()


@participant_required
@require_http_methods(['POST'])
def matching_start(request):
    try:
        services.start_search(request.account)
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('app_home')


@participant_required
@require_http_methods(['POST'])
def matching_stop(request):
    services.stop_search(request.account)
    return redirect('app_home')


@participant_required
def booking_detail(request, booking_id):
    account = request.account
    booking = _get_booking(account, booking_id)
    if not booking:
        messages.error(request, 'Встреча не найдена')
        return redirect('app_home')

    is_proposer = booking.proposer_id == account.pk
    other = booking.other_participant(account)
    other_profile = getattr(other, 'profile', None)

    now = timezone.now()
    my_rating = Rating.objects.filter(booking=booking, participant=account).first()
    cocktails = CocktailIssue.objects.filter(booking=booking).count()

    context = {
        'booking': booking,
        'is_proposer': is_proposer,
        'is_reschedule_proposer': booking.reschedule_proposer_id == account.pk,
        'other_name': other_profile.name if other_profile else '?',
        'other_age': other_profile.age if other_profile else '?',
        'other': other,
        'can_propose': booking.status == 'PENDING'
                       or (booking.status == 'PROPOSED' and is_proposer),
        'can_confirm': booking.status == 'PROPOSED' and not is_proposer,
        'can_cancel': booking.status == 'CONFIRMED' and booking.slot_start
                      and can_cancel(booking.slot_start, now),
        'can_propose_mutual': booking.status == 'CONFIRMED' and booking.slot_start
                              and can_propose_mutual_cancel(booking.slot_start, now)
                              and booking.mutual_cancel_proposer_id is None,
        'can_confirm_mutual': booking.status == 'CONFIRMED'
                              and booking.mutual_cancel_proposer_id == other.pk
                              and booking.slot_start and now < booking.slot_start,
        'i_proposed_mutual': booking.status == 'CONFIRMED'
                             and booking.mutual_cancel_proposer_id == account.pk,
        'can_mark_late': booking.status == 'CONFIRMED' and booking.slot_start
                         and can_mark_late(booking.slot_start, now)
                         and booking.late_participant_id != account.pk,
        'other_late': booking.late_participant_id == other.pk,
        'i_late': booking.late_participant_id == account.pk,
        'can_report_no_show': booking.status == 'CONFIRMED' and booking.slot_start
                              and can_report_no_show(booking.slot_start, now)
                              and booking.no_show_reported_by_id is None,
        'no_show_reported': booking.no_show_reported_by_id is not None,
        'i_reported_no_show': booking.no_show_reported_by_id == account.pk,
        'can_reschedule': booking.status == 'CONFIRMED' and booking.slot_start
                          and can_reschedule(booking.slot_start, now),
        'can_confirm_reschedule': booking.status == 'CONFIRMED' and booking.pending_slot_start
                                  and can_reschedule(booking.pending_slot_start, now)
                                  and booking.reschedule_proposer_id != account.pk,
        'can_rate': booking.status == 'COMPLETED',
        'my_rating': my_rating,
        'rating_choices': RATING_CHOICES,
        'cocktails': cocktails,
        'blocking': account.blockings.filter(active=True).order_by('-until').first(),
        'can_threat': booking.slot_start is not None
                      and booking.slot_start <= now <= booking.slot_start + timedelta(hours=1),
        'has_threat': ThreatSignal.objects.filter(account=account, booking=booking).exists(),
        'can_repeat': booking.status in ('COMPLETED', 'CANCELLED', 'NOT_HELD')
                      and not Booking.objects.filter(repeat_of=booking).exists(),
    }
    return render(request, 'meetings/booking_detail.html', context)


@participant_required
@require_http_methods(['GET', 'POST'])
def propose(request, booking_id):
    account = request.account
    booking = _get_booking(account, booking_id)
    if not booking:
        return redirect('app_home')

    if booking.status not in ('PENDING', 'PROPOSED'):
        messages.error(request, 'Изменить заведение или время можно только до подтверждения встречи')
        return redirect('booking_detail', booking_id=booking.pk)

    profile = getattr(account, 'profile', None)
    venues = Venue.objects.filter(city=profile.city, paused=False).order_by('name') if profile else Venue.objects.none()
    # Объединённый список часов работы всех доступных заведений.
    hours = sorted({h for v in venues for h in services.venue_hours(v)})

    if request.method == 'POST':
        venue_id = request.POST.get('venue')
        date_str = request.POST.get('date')
        hour_str = request.POST.get('hour')
        try:
            venue = Venue.objects.get(pk=venue_id, paused=False, city_id=(profile.city_id if profile else -1))
            slot_start = services.parse_slot(date_str, hour_str, venue.tz())
        except (Venue.DoesNotExist, ValueError):
            messages.error(request, 'Неверно выбраны заведение или время')
            return render(request, 'meetings/propose.html', {'booking': booking, 'venues': venues, 'hours': hours})

        try:
            services.propose(account, booking, venue, slot_start)
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect('booking_detail', booking_id=booking.pk)

    return render(request, 'meetings/propose.html', {'booking': booking, 'venues': venues, 'hours': hours})


@participant_required
@require_http_methods(['POST'])
def confirm(request, booking_id):
    account = request.account
    booking = _get_booking(account, booking_id)
    if not booking:
        return redirect('app_home')
    try:
        services.confirm(account, booking)
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('booking_detail', booking_id=booking.pk)


@participant_required
@require_http_methods(['POST'])
def cancel(request, booking_id):
    account = request.account
    booking = _get_booking(account, booking_id)
    if not booking:
        return redirect('app_home')
    try:
        services.cancel(account, booking)
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('booking_detail', booking_id=booking.pk)


@participant_required
@require_http_methods(['POST'])
def mutual_cancel_propose(request, booking_id):
    account = request.account
    booking = _get_booking(account, booking_id)
    if not booking:
        return redirect('app_home')
    try:
        services.propose_mutual_cancel(account, booking)
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('booking_detail', booking_id=booking.pk)


@participant_required
@require_http_methods(['POST'])
def mutual_cancel_confirm(request, booking_id):
    account = request.account
    booking = _get_booking(account, booking_id)
    if not booking:
        return redirect('app_home')
    try:
        services.confirm_mutual_cancel(account, booking)
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('booking_detail', booking_id=booking.pk)


@participant_required
@require_http_methods(['POST'])
def mark_late(request, booking_id):
    account = request.account
    booking = _get_booking(account, booking_id)
    if not booking:
        return redirect('app_home')
    try:
        services.mark_late(account, booking)
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('booking_detail', booking_id=booking.pk)


@participant_required
@require_http_methods(['POST'])
def report_no_show(request, booking_id):
    account = request.account
    booking = _get_booking(account, booking_id)
    if not booking:
        return redirect('app_home')
    try:
        services.report_no_show(account, booking)
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('booking_detail', booking_id=booking.pk)


@participant_required
@require_http_methods(['POST'])
def rate(request, booking_id):
    account = request.account
    booking = _get_booking(account, booking_id)
    if not booking:
        return redirect('app_home')
    value = request.POST.get('rating')
    if value not in dict(RATING_CHOICES):
        messages.error(request, 'Неверная оценка')
    else:
        try:
            services.save_rating(account, booking, value)
        except ValueError as exc:
            messages.error(request, str(exc))
    return redirect('booking_detail', booking_id=booking.pk)


@participant_required
@require_http_methods(['GET', 'POST'])
def reschedule(request, booking_id):
    account = request.account
    booking = _get_booking(account, booking_id)
    if not booking:
        return redirect('app_home')

    if booking.status != 'CONFIRMED' or not booking.slot_start or not can_reschedule(booking.slot_start, timezone.now()):
        messages.error(request, 'Перенос встречи доступен не позднее чем за час до начала')
        return redirect('booking_detail', booking_id=booking.pk)

    if request.method == 'POST':
        try:
            tz = booking.venue.tz() if booking.venue else None
            slot_start = services.parse_slot(request.POST.get('date'), request.POST.get('hour'), tz)
        except ValueError:
            messages.error(request, 'Неверно указано время')
            return redirect('reschedule', booking_id=booking.pk)
        try:
            services.reschedule_propose(account, booking, slot_start)
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect('booking_detail', booking_id=booking.pk)

    hours = services.venue_hours(booking.venue) if booking.venue else list(range(10, 23))
    return render(request, 'meetings/reschedule.html', {'booking': booking, 'hours': hours})


@participant_required
@require_http_methods(['POST'])
def reschedule_confirm(request, booking_id):
    account = request.account
    booking = _get_booking(account, booking_id)
    if not booking:
        return redirect('app_home')
    if booking.status != 'CONFIRMED' or not booking.pending_slot_start \
            or not can_reschedule(booking.pending_slot_start, timezone.now()):
        messages.error(request, 'Перенос больше недоступен')
        return redirect('booking_detail', booking_id=booking.pk)
    try:
        services.reschedule_confirm(account, booking)
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('booking_detail', booking_id=booking.pk)


@participant_required
@require_http_methods(['POST'])
def repeat_request(request, booking_id):
    account = request.account
    booking = _get_booking(account, booking_id)
    if not booking:
        return redirect('app_home')
    try:
        services.request_repeat(account, booking)
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('app_home')
