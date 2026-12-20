from django.contrib import messages
from django.db.models import Q
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from accounts.decorators import participant_required
from meetings.models import Booking
from .audit import audit
from .models import Appeal
from .services import report_threat

APPEAL_TYPES = [
    ('RESTRICTION', 'Оспорить ограничение'),
    ('REFUND', 'Запросить возврат'),
    ('CONTACT', 'Связаться с организатором'),
]


@participant_required
@require_http_methods(['POST'])
def threat_report(request, booking_id):
    account = request.account
    booking = Booking.objects.filter(pk=booking_id).filter(
        Q(participant_a=account) | Q(participant_b=account)
    ).first()
    if not booking:
        messages.error(request, 'Встреча не найдена')
        return redirect('app_home')

    signal, created = report_threat(account, booking)
    if created:
        messages.success(request, f'Сигнал принят. Номер обращения: {signal.case_number}')
    else:
        messages.info(request, f'Вы уже сообщали об угрозе. Номер: {signal.case_number}')
    return redirect('booking_detail', booking_id=booking.pk)


@participant_required
@require_http_methods(['GET', 'POST'])
def appeal_create(request):
    account = request.account
    if request.method == 'POST':
        type_ = request.POST.get('type')
        booking_id = request.POST.get('booking_id') or None
        message = (request.POST.get('message') or '').strip()

        booking = None
        if booking_id:
            try:
                booking = Booking.objects.filter(pk=int(booking_id)).filter(
                    Q(participant_a=account) | Q(participant_b=account)
                ).first()
            except (TypeError, ValueError):
                booking = None
            if booking is None:
                messages.error(request, 'Встреча не найдена')
                return render(request, 'support/appeal.html', {'types': APPEAL_TYPES})

        if type_ in dict(APPEAL_TYPES) and message:
            appeal = Appeal.objects.create(account=account, type=type_, booking=booking, message=message)
            audit('APPEAL_CREATED', 'appeal', appeal.pk, actor_id=account.pk,
                  details={'type': type_, 'booking_id': booking.pk if booking else None})
            messages.success(request, 'Обращение принято')
            return redirect('app_home')
        messages.error(request, 'Заполните сообщение')

    return render(request, 'support/appeal.html', {'types': APPEAL_TYPES})
