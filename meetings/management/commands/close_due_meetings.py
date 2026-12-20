import logging
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from meetings.models import Booking
from meetings.services import close_meeting

logger = logging.getLogger('svidania.meetings')


class Command(BaseCommand):
    help = 'Закрывает встречи, у которых истекло часовое окно (запускать по cron каждую минуту).'

    def handle(self, *args, **options):
        due = Booking.objects.filter(
            status='CONFIRMED',
            slot_start__lt=timezone.now() - timedelta(hours=1),
        )
        closed = 0
        for booking in due:
            close_meeting(booking)
            closed += 1
        self.stdout.write(f'Закрыто встреч: {closed}')
        if closed:
            logger.info('close_due_meetings: закрыто встреч %s', closed)
