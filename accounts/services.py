"""Сервисные функции аутентификации (OTP по email, доступ заведения)."""
import hashlib
import hmac
import secrets
import string
import time

from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail

from .models import Account


def generate_code() -> str:
    return f'{secrets.randbelow(1_000_000):06d}'


def generate_password(length: int = 12) -> str:
    alphabet = string.ascii_letters + string.digits
    return ''.join(secrets.choice(alphabet) for _ in range(length))


def hash_code(code: str) -> str:
    secret = settings.SECRET_KEY.encode()
    return hmac.new(secret, code.encode(), hashlib.sha256).hexdigest()


def send_otp_email(email: str, code: str) -> None:
    send_mail(
        'Код подтверждения email — Свидания вслепую',
        f'Ваш код подтверждения: {code}\nКод действует 10 минут.',
        settings.DEFAULT_FROM_EMAIL,
        [email],
        fail_silently=False,
    )


def email_is_configured() -> bool:
    """True, если письма уходят через SMTP (иначе — dev-консоль, реально не отправляются)."""
    return settings.EMAIL_BACKEND == 'django.core.mail.backends.smtp.EmailBackend'


def send_venue_credentials_email(email: str, password: str, venue_name: str, login_url: str) -> None:
    send_mail(
        'Доступ в кабинет заведения — Свидания вслепую',
        f'Ваше заведение «{venue_name}» зарегистрировано в сервисе «Свидания вслепую».\n\n'
        f'Вход в кабинет заведения: {login_url}\n'
        f'Логин (email): {email}\n'
        f'Пароль: {password}\n\n'
        f'После первого входа обязательно смените пароль в разделе «Настройки» кабинета.\n'
        f'Чтобы получать уведомления в Telegram, отправьте боту команду:\n'
        f'/auth {email} {password}',
        settings.DEFAULT_FROM_EMAIL,
        [email],
        fail_silently=False,
    )


def verify_captcha(token: str) -> None:
    """Проверка Yandex SmartCaptcha на сервере. В dev без ключа пропускается."""
    key = settings.YANDEX_CAPTCHA_SERVER_KEY
    if not key:
        return
    import requests

    resp = requests.post(
        'https://smartcaptcha.yandexcloud.net/validate',
        json={'secret': key, 'token': token},
        timeout=10,
    )
    if resp.json().get('status') != 'ok':
        raise PermissionError('Проверка CAPTCHA не пройдена')


def get_current_account(request):
    account_id = request.session.get('account_id')
    if not account_id:
        return None
    try:
        return Account.objects.get(pk=account_id)
    except Account.DoesNotExist:
        return None


def get_current_venue_account(request):
    """Аккаунт заведения (role=VENUE_REP) из отдельной сессии venue_account_id."""
    account_id = request.session.get('venue_account_id')
    if not account_id:
        return None
    try:
        return Account.objects.get(pk=account_id, role=Account.Role.VENUE_REP)
    except Account.DoesNotExist:
        return None


# --- Rate-limit входа по IP (защита от перебора и «блокировки чужих аккаунтов») ---

LOGIN_THROTTLE_LIMIT = 10            # не более N неудачных попыток
LOGIN_THROTTLE_WINDOW_SECONDS = 600  # за окно (10 минут)


def client_ip(request):
    """IP клиента (с учётом reverse-proxy)."""
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    if xff:
        return xff.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '') or 'unknown'


def login_throttled(request):
    """True, если с этого IP уже слишком много неудачных попыток входа."""
    key = f'login-fail:{client_ip(request)}'
    now = time.time()
    attempts = [t for t in cache.get(key, []) if now - t < LOGIN_THROTTLE_WINDOW_SECONDS]
    return len(attempts) >= LOGIN_THROTTLE_LIMIT


def record_login_failure(request):
    """Фиксирует неудачную попытку входа с IP клиента."""
    key = f'login-fail:{client_ip(request)}'
    now = time.time()
    attempts = [t for t in cache.get(key, []) if now - t < LOGIN_THROTTLE_WINDOW_SECONDS]
    attempts.append(now)
    cache.set(key, attempts, LOGIN_THROTTLE_WINDOW_SECONDS)
