import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

application = get_wsgi_application()

# Автозапуск Telegram-бота вместе с сервером (в фоновом потоке).
# Отключается переменной TELEGRAM_BOT_AUTOSTART=false.
if os.environ.get('TELEGRAM_BOT_AUTOSTART', 'true').lower() in ('1', 'true', 'yes', 'on'):
    try:
        from support.bot import start_bot_thread
        start_bot_thread()
    except Exception:  # noqa: BLE001 — бот не должен ронять старт сервера
        import logging
        logging.getLogger('svidania.bot').exception('Не удалось автозапустить Telegram-бота')
