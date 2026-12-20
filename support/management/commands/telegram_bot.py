from django.core.management.base import BaseCommand

from support.bot import run_bot


class Command(BaseCommand):
    help = 'Runs the Telegram bot (long polling).'

    def handle(self, *args, **options):
        run_bot()
