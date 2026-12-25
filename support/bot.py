"""Telegram-бот: команды организатора и заведений, long polling.

Команды организатора (проверка по TELEGRAM_ORGANIZER_CHAT_ID):
  /reg_venue email название город — регистрирует заведение, генерирует пароль, шлёт письмо.
  /help — список команд.
  /accounts, /topup_meet, /topup_money — служебные.

Команды заведений (любой chat_id):
  /auth email пароль — привязывает Telegram chat_id к аккаунту заведения.
"""
import logging
import threading
import time
from datetime import timedelta

import requests
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.utils import timezone

from accounts.models import Account
from accounts.services import email_is_configured, generate_password, send_venue_credentials_email
from core.models import City, Venue
from core.timezones import city_timezone
from ledger.services import get_balance, grant
from support.audit import audit
from support.telegram import organizer_chat_ids, send_telegram_message, telegram_proxies

logger = logging.getLogger('svidania.bot')

POLL_TIMEOUT = 30          # long polling timeout (секунды)
MAX_MESSAGE_LEN = 4000     # лимит Telegram 4096, берём с запасом


class Bot:
    def __init__(self):
        self.base_url = f'https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}'
        self.organizer_ids = set(organizer_chat_ids())

    def run(self):
        offset = 0
        logger.info('Telegram bot started (long polling)')
        while True:
            try:
                updates = self._get_updates(offset)
                for update in updates:
                    offset = update['update_id'] + 1
                    self._handle_update(update)
            except KeyboardInterrupt:
                logger.info('Telegram bot stopped')
                return
            except Exception:
                logger.exception('Telegram bot polling error')
                time.sleep(5)

    # --- Telegram API ---

    def _get_updates(self, offset):
        resp = requests.get(
            f'{self.base_url}/getUpdates',
            params={'timeout': POLL_TIMEOUT, 'offset': offset},
            timeout=POLL_TIMEOUT + 15,
            proxies=telegram_proxies(),
        )
        data = resp.json()
        return data.get('result', []) if data.get('ok') else []

    def _handle_update(self, update):
        message = update.get('message')
        if not message:
            return
        chat_id = message.get('chat', {}).get('id')
        text = (message.get('text') or '').strip()
        if not text.startswith('/'):
            return
        parts = text.split()
        command = parts[0].split('@')[0]
        args = parts[1:]

        if command == '/auth':
            self._handle_auth(chat_id, args)
        elif command == '/reg_venue':
            if str(chat_id) in self.organizer_ids:
                self._handle_reg_venue(chat_id, args)
        elif command == '/help':
            if str(chat_id) in self.organizer_ids:
                self._send_help(chat_id)
        elif command == '/accounts':
            if str(chat_id) in self.organizer_ids:
                self._send_accounts(chat_id)
        elif command == '/topup_meet':
            if str(chat_id) in self.organizer_ids:
                self._handle_topup(chat_id, args, kind='parts')
        elif command == '/topup_money':
            if str(chat_id) in self.organizer_ids:
                self._handle_topup(chat_id, args, kind='money')

    # --- Команды заведения ---

    def _handle_auth(self, chat_id, args):
        if len(args) != 2:
            send_telegram_message(chat_id, 'Формат: /auth email пароль')
            return
        email = args[0].strip().lower()
        password = args[1]
        account = Account.objects.filter(email=email, role=Account.Role.VENUE_REP).first()

        if account is not None and account.locked_until and account.locked_until > timezone.now():
            send_telegram_message(chat_id, 'Слишком много неверных попыток — попробуйте позже.')
            return

        if account is None or not check_password(password, account.password):
            if account is not None:
                account.failed_logins += 1
                if account.failed_logins >= 5:
                    account.locked_until = timezone.now() + timedelta(minutes=15)
                    account.failed_logins = 0
                account.save(update_fields=['failed_logins', 'locked_until'])
            send_telegram_message(chat_id, 'Неверный email или пароль.')
            return

        account.failed_logins = 0
        account.locked_until = None
        account.telegram_chat_id = chat_id
        account.save(update_fields=['failed_logins', 'locked_until', 'telegram_chat_id'])
        venue = getattr(account, 'venue', None)
        audit('VENUE_TG_BOUND', 'account', account.pk, actor_id=f'tg:{chat_id}')
        name = venue.name if venue else email
        send_telegram_message(chat_id, f'Telegram привязан к заведению «{name}». Уведомления будут приходить сюда.')

    # --- Команды организатора ---

    def _handle_reg_venue(self, chat_id, args):
        if len(args) < 3:
            send_telegram_message(chat_id, 'Формат: /reg_venue email название город')
            return
        email = args[0].strip().lower()
        name = ' '.join(args[1:-1]).strip()
        city_name = args[-1].strip()
        if not name or not city_name:
            send_telegram_message(chat_id, 'Формат: /reg_venue email название город')
            return
        try:
            validate_email(email)
        except ValidationError:
            send_telegram_message(chat_id, 'Некорректный email.')
            return
        if Account.objects.filter(email=email, role=Account.Role.VENUE_REP).exists():
            send_telegram_message(chat_id, f'Заведение с email {email} уже зарегистрировано.')
            return

        city_name = city_name.strip()
        # iexact некорректно работает с кириллицей в SQLite — сравниваем в Python.
        city = next((c for c in City.objects.all() if c.name.strip().lower() == city_name.lower()), None)
        if city is None:
            city = City.objects.create(name=city_name.title())

        password = generate_password()
        account = Account.objects.create(email=email, role=Account.Role.VENUE_REP, password=make_password(password))
        venue = Venue.objects.create(name=name, account=account, city=city, timezone=city_timezone(city_name))
        login_url = f"{settings.PUBLIC_BASE_URL}/venue/login/"

        email_sent = False
        if email_is_configured():
            try:
                send_venue_credentials_email(email, password, name, login_url)
                email_sent = True
            except Exception:
                logger.exception('Не удалось отправить письмо заведению %s', email)

        audit('VENUE_CREATED', 'venue', venue.pk, actor_id=f'tg:{chat_id}',
              details={'email': email, 'name': name, 'city': city.name})

        email_note = 'Письмо с паролем отправлено на email.' if email_sent else '⚠️ Отправить письмо с паролем не удалось.'
        send_telegram_message(
            chat_id,
            f'Заведение «{name}» создано.\n'
            f'Город: {city.name}\n'
            f'Логин: {email}\n'
            f'Пароль: {password}\n'
            f'Ссылка на вход: {login_url}\n\n'
            f'{email_note}',
        )

    def _send_help(self, chat_id):
        text = (
            'Команды организатора:\n'
            '/reg_venue email название город — зарегистрировать заведение (пароль придёт в Telegram и на email)\n'
            '/accounts — список аккаунтов\n'
            '/topup_meet email количество — начислить участия участнику\n'
            '/topup_money email количество — начислить рубли участнику\n'
            '/help — список команд\n'
            '\nКоманды заведения:\n'
            '/auth email пароль — привязать Telegram к кабинету заведения'
        )
        send_telegram_message(chat_id, text)

    def _send_accounts(self, chat_id):
        accounts = Account.objects.order_by('created_at')
        if not accounts.exists():
            send_telegram_message(chat_id, 'Аккаунтов пока нет.')
            return
        lines = [
            f'{a.email} — {timezone_display(a.created_at)}'
            for a in accounts
        ]
        header = f'Аккаунты ({len(lines)}):'
        for chunk in self._chunk_text(header, lines):
            send_telegram_message(chat_id, chunk)

    def _handle_topup(self, chat_id, args, kind):
        if kind == 'parts':
            usage = 'Формат: /topup_meet email количество'
            label = 'участий'
        else:
            usage = 'Формат: /topup_money email количество'
            label = 'рублей'

        if len(args) != 2:
            send_telegram_message(chat_id, usage)
            return

        email = args[0].strip().lower()
        try:
            validate_email(email)
        except ValidationError:
            send_telegram_message(chat_id, 'Некорректный email.')
            return
        try:
            count = int(args[1])
        except ValueError:
            send_telegram_message(chat_id, 'Количество должно быть целым числом.')
            return
        if count <= 0:
            send_telegram_message(chat_id, 'Количество должно быть больше нуля.')
            return

        account = Account.objects.filter(email=email, role=Account.Role.PARTICIPANT).first()
        if account is None:
            send_telegram_message(chat_id, f'Аккаунт участника {email} не найден.')
            return

        if kind == 'parts':
            grant(account, count, ref_type='telegram', ref_id='topup_meet', actor_id=f'tg:{chat_id}')
        else:
            grant(account, 0, amount_rub=count, ref_type='telegram', ref_id='topup_money', actor_id=f'tg:{chat_id}')

        balance = get_balance(account)
        logger.info('Topup %s=%s for %s by tg:%s', kind, count, email, chat_id)
        send_telegram_message(
            chat_id,
            f'Начислено {count} {label} для {email}.\n'
            f'Баланс: {balance["parts"]} участий, {balance["amount_rub"]} ₽',
        )

    def _chunk_text(self, header, lines):
        chunks = []
        current = header
        for line in lines:
            candidate = f'{current}\n{line}'
            if len(candidate) > MAX_MESSAGE_LEN:
                chunks.append(current)
                current = line
            else:
                current = candidate
        if current:
            chunks.append(current)
        return chunks


def timezone_display(dt):
    from django.utils import timezone
    return timezone.localtime(dt).strftime('%d.%m.%Y')


def run_bot():
    """Запускает long polling бота (блокирующий цикл)."""
    token = settings.TELEGRAM_BOT_TOKEN
    if not token:
        logger.error('TELEGRAM_BOT_TOKEN is not set')
        return
    Bot().run()


_bot_thread_started = False


def start_bot_thread():
    """Запускает бота в фоновом потоке (автозапуск вместе с сервером).

    Идемпотентен в пределах одного процесса. Для нескольких gunicorn-worker'ов
    отключите автозапуск (TELEGRAM_BOT_AUTOSTART=false) и запускайте бота
    отдельной командой `manage.py telegram_bot`.
    """
    global _bot_thread_started
    token = settings.TELEGRAM_BOT_TOKEN
    if not token or _bot_thread_started:
        return None
    _bot_thread_started = True
    thread = threading.Thread(target=run_bot, daemon=True, name='telegram-bot')
    thread.start()
    logger.info('Telegram bot autostarted in background thread')
    return thread
