"""Сервисный слой support: сигналы об угрозе, уведомления организатору."""
from django.conf import settings

from .audit import audit
from .models import NotificationEvent, ThreatSignal
from .telegram import organizer_chat_ids, send_telegram_message

DAYS_OF_WEEK = {1: 'Пн', 2: 'Вт', 3: 'Ср', 4: 'Чт', 5: 'Пт', 6: 'Сб', 7: 'Вс'}


def report_threat(account, booking):
    """Создаёт сигнал об угрозе. Повторное нажатие возвращает существующий."""
    existing = ThreatSignal.objects.filter(account=account, booking=booking).first()
    if existing:
        return existing, False
    signal = ThreatSignal.objects.create(
        account=account,
        booking=booking,
        case_number=f'THR-{booking.pk}-{account.pk}',
    )
    audit('THREAT_REPORTED', 'booking', booking.pk, actor_id=account.pk,
          details={'case_number': signal.case_number})
    return signal, True


def _format_venue_application(app):
    days = ', '.join(DAYS_OF_WEEK.get(d, str(d)) for d in (app.booking_days or [])) or '—'
    lines = [
        '🏢 Новая заявка от заведения',
        '',
        f'Название: {app.name}',
        f'Город: {app.city}',
        f'Адрес: {app.address}',
        f'Администратор: {app.admin_name}',
        f'Телефон: {app.admin_phone}',
        f'Средний чек: {app.avg_check} ₽',
        f'Столиков одновременно: {app.tables_count}',
        f'Часы работы: {app.open_time}–{app.close_time}',
        f'Часовой пояс: {app.timezone}',
        f'Дни бронирований: {days}',
        '',
        '📄 Договор:',
        f'Организация / ИП: {app.legal_name}',
        f'ИНН: {app.inn}',
        f'Представитель: {app.representative_name}',
        f'Основание полномочий: {app.authority_basis}',
        '',
        '🏦 Реквизиты:',
        f'Получатель: {app.payee_name or "—"}',
        f'ИНН: {app.payee_inn or "—"}',
        f'КПП: {app.kpp or "—"}',
        f'Расчётный счёт: {app.account_number or "—"}',
        f'Банк: {app.bank_name or "—"}',
        f'БИК: {app.bic or "—"}',
        f'Корр. счёт: {app.correspondent_account or "—"}',
    ]
    return '\n'.join(lines)


def _notify_organizer(text, event_type, idempotency_prefix):
    """Отправляет text во все чаты организатора (синхронно).

    Если какой-то чат недоступен — ставит для него уведомление в очередь
    (доотправит `process_notifications`). Возвращает True, если хотя бы в один
    чат сообщение ушло сразу; None, если Telegram не настроен.
    """
    token = settings.TELEGRAM_BOT_TOKEN
    chat_ids = organizer_chat_ids()
    if not token or not chat_ids:
        return None
    sent_any = False
    for chat_id in chat_ids:
        try:
            send_telegram_message(chat_id, text)
            sent_any = True
        except Exception:
            NotificationEvent.objects.create(
                type=event_type,
                channel='TELEGRAM',
                recipient_type='ORGANIZER',
                recipient_id=chat_id,
                payload={'text': text},
                idempotency_key=f'{idempotency_prefix}:{chat_id}',
            )
            audit('NOTIFICATION_QUEUED', 'notification', idempotency_prefix,
                  actor_id='system', details={'channel': 'TELEGRAM', 'recipient': chat_id})
    return sent_any


def notify_organizer_venue_application(application):
    """Telegram-уведомление организатору о новой заявке от заведения."""
    return _notify_organizer(
        _format_venue_application(application),
        'VENUE_APPLICATION',
        f'venue-app:{application.pk}',
    )


def notify_organizer_new_account(account):
    """Telegram-уведомление организатору о регистрации нового пользователя."""
    text = f'👤 Новый пользователь зарегистрировался\n\nEmail: {account.email}'
    return _notify_organizer(text, 'NEW_ACCOUNT', f'new-account:{account.pk}')


def notify_organizer_otp_fallback(email, code, purpose='регистрация'):
    """Telegram-уведомление организатору: письмо с кодом не ушло — код в ТГ."""
    text = (
        f'🔑 {purpose.capitalize()} — письмо не отправилось\n\n'
        f'Email: {email}\n'
        f'Код подтверждения: {code}\n\n'
        'Отправить письмо с кодом не удалось.'
    )
    return _notify_organizer(text, 'OTP_FALLBACK', f'otp-fallback:{email}:{code}')


def notify_venue(venue, text, event_type, idempotency_prefix):
    """Telegram-уведомление заведению (на привязанный chat_id).

    Если Telegram не настроен или chat_id не привязан — ничего не отправляет
    (возвращает None). При сбое уведомление ставится в очередь NotificationEvent.
    """
    token = settings.TELEGRAM_BOT_TOKEN
    chat_id = venue.account.telegram_chat_id if venue.account_id else None
    if not token or not chat_id:
        return None
    try:
        send_telegram_message(chat_id, text)
        return True
    except Exception:
        NotificationEvent.objects.create(
            type=event_type,
            channel='TELEGRAM',
            recipient_type='VENUE',
            recipient_id=str(chat_id),
            payload={'text': text},
            idempotency_key=f'{idempotency_prefix}:{chat_id}',
        )
        audit('NOTIFICATION_QUEUED', 'notification', idempotency_prefix,
              actor_id='system', details={'channel': 'TELEGRAM', 'recipient': chat_id})
        return False
