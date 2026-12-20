import logging

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.utils import timezone

from support.models import NotificationEvent
from support.telegram import send_telegram_message

logger = logging.getLogger('svidania.notifications')

MAX_ATTEMPTS = 5


class Command(BaseCommand):
    help = 'Отправляет pending-уведомления по email и Telegram (запускать по cron).'

    def handle(self, *args, **options):
        events = NotificationEvent.objects.filter(channel__in=['EMAIL', 'TELEGRAM'], status='PENDING')
        sent = 0
        for event in events:
            try:
                if event.channel == 'EMAIL':
                    send_mail(
                        event.payload.get('subject', 'Свидания вслепую'),
                        event.payload.get('text', ''),
                        settings.DEFAULT_FROM_EMAIL,
                        [event.recipient_id],
                        fail_silently=False,
                    )
                elif event.channel == 'TELEGRAM':
                    send_telegram_message(event.recipient_id, event.payload.get('text', ''))
                event.status = 'SENT'
                event.sent_at = timezone.now()
                event.save(update_fields=['status', 'sent_at'])
                sent += 1
            except Exception:
                logger.exception('Ошибка отправки уведомления %s -> %s', event.channel, event.recipient_id)
                event.attempts += 1
                if event.attempts >= MAX_ATTEMPTS:
                    event.status = 'FAILED'
                event.save(update_fields=['attempts', 'status'])
        self.stdout.write(f'Отправлено уведомлений: {sent}')
        if sent:
            logger.info('process_notifications: отправлено %s', sent)
