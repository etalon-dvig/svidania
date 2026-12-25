"""Настройки Django для сервиса «Свидания вслепую»."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / '.env')
except ImportError:
    pass


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).lower() in ('1', 'true', 'yes', 'on')


SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', 'dev-secret-key')
DEBUG = env_bool('DJANGO_DEBUG', False)
ALLOWED_HOSTS = [h.strip() for h in os.environ.get('DJANGO_ALLOWED_HOSTS', '*').split(',') if h.strip()]

# В продакшене не даём стартовать со слабым/плейсхолдерным ключом.
if not DEBUG and (len(SECRET_KEY) < 50 or SECRET_KEY in ('dev-secret-key', 'change-me')):
    raise RuntimeError(
        'DJANGO_SECRET_KEY не задан или слишком слабый для продакшена '
        '(сгенерируйте ключ длиной 50+ символов)'
    )

# В продакшене запрещаем wildcard-хост (Host header injection).
if not DEBUG and '*' in ALLOWED_HOSTS:
    raise RuntimeError(
        'DJANGO_ALLOWED_HOSTS не должен быть "*" в продакшене — укажите домен'
    )

# --- Hardening продакшена (HTTPS/куки/HSTS). В dev не включаем. ---
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get('DJANGO_HSTS_SECONDS', '31536000'))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'accounts',
    'core',
    'meetings',
    'ledger',
    'support',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # WhiteNoise отдаёт собранную статику (STATIC_ROOT) через gunicorn,
    # когда DEBUG=False. Без него /static/ на проде возвращает 404.
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'accounts.context_processors.account',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

if env_bool('USE_SQLITE', False):
    # Локальная проверка без PostgreSQL.
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.environ.get('POSTGRES_DB', 'blind'),
            'USER': os.environ.get('POSTGRES_USER', 'blind'),
            'PASSWORD': os.environ.get('POSTGRES_PASSWORD', 'blind'),
            'HOST': os.environ.get('POSTGRES_HOST', 'localhost'),
            'PORT': os.environ.get('POSTGRES_PORT', '5432'),
        }
    }

# Кэш (файловый — общий для worker'ов одного хоста). Используется для rate-limit'а входа.
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.filebased.FileBasedCache',
        'LOCATION': BASE_DIR / '.cache',
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'ru-ru'
# Часовой пояс сервиса. От него зависит трактовка времени встреч и «сегодня»
# в кабинете заведения. Для Перми/Екатеринбурга — Asia/Yekaterinburg (UTC+5).
# Учёт пояса каждого заведения по отдельности — в отложенных задачах.
TIME_ZONE = os.environ.get('DJANGO_TIME_ZONE', 'Asia/Yekaterinburg')
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static']

# Сжатые версии статики для WhiteNoise. Manifest-хранилище здесь не нужно:
# в шаблонах пути к CSS/JS прописаны напрямую (/static/assets/...).
STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage',
    },
}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# --- Email (OTP-коды, чеки). SMTP включается только при полных данных,
# иначе (dev) код печатается в консоль. ---
_smtp_password = os.environ.get('SMTP_API_KEY') or os.environ.get('SMTP_PASS')
if os.environ.get('SMTP_HOST') and os.environ.get('SMTP_USER') and _smtp_password:
    EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
    EMAIL_HOST = os.environ.get('SMTP_HOST')
    EMAIL_PORT = int(os.environ.get('SMTP_PORT', '465'))
    # 465 — SMTPS (TLS сразу), 587/25 — STARTTLS. Раньше SSL включался всегда,
    # поэтому смена порта на 587 ломала отправку.
    if EMAIL_PORT == 465:
        EMAIL_USE_SSL = True
        EMAIL_USE_TLS = False
    else:
        EMAIL_USE_SSL = False
        EMAIL_USE_TLS = env_bool('SMTP_USE_TLS', True)
    EMAIL_HOST_USER = os.environ.get('SMTP_USER', '')
    EMAIL_HOST_PASSWORD = _smtp_password
    # Без таймаута недоступный SMTP «вешает» gunicorn-worker: тот погибает по
    # таймауту 30 с (SystemExit не ловится `except Exception` в register),
    # запрос получает 500 вместо Telegram-fallback.
    EMAIL_TIMEOUT = int(os.environ.get('EMAIL_TIMEOUT', '10'))
else:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# Адрес отправителя. Для SMTP должен совпадать с ящиком SMTP_USER,
# поэтому если EMAIL_FROM — заглушка, берём SMTP_USER.
_email_from = (os.environ.get('EMAIL_FROM') or '').strip()
if not _email_from or '@example.com' in _email_from or '@' not in _email_from:
    _email_from = os.environ.get('SMTP_USER', '').strip() or 'no-reply@example.com'
DEFAULT_FROM_EMAIL = _email_from

# --- CAPTCHA (Yandex SmartCaptcha) ---
YANDEX_CAPTCHA_SERVER_KEY = os.environ.get('CAPTCHA_SERVER_KEY', '')

# --- Telegram (бот для уведомлений организатора/заведения) ---
TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')
TELEGRAM_ORGANIZER_CHAT_ID = os.environ.get('TELEGRAM_ORGANIZER_CHAT_ID', '')
# Автозапуск бота вместе с сервером (в потоке). Для нескольких worker'ов
# отключите и запускайте отдельной командой `manage.py telegram_bot`.
TELEGRAM_BOT_AUTOSTART = env_bool('TELEGRAM_BOT_AUTOSTART', True)
# HTTP-прокси только для запросов к Bot API (например, mihomo на хосте VPS).
# Пусто — в Docker прокси определяется автоматически по шлюзу bridge-сети.
TELEGRAM_PROXY_URL = (os.environ.get('TELEGRAM_PROXY_URL') or '').strip()

# Публичный адрес сервиса (для ссылок в письмах).
PUBLIC_BASE_URL = (os.environ.get('PUBLIC_BASE_URL') or '').strip().rstrip('/') or 'http://127.0.0.1:8000'

# --- Срок действия OTP-кода и лимиты ---
OTP_TTL_SECONDS = 600       # 10 минут
OTP_MAX_ATTEMPTS = 5        # 5 неверных попыток
OTP_SEND_LIMIT = 5          # не более 5 кодов за окно
OTP_SEND_WINDOW_SECONDS = 3600  # окно 1 час

# --- Логирование: консоль + ротация файлов (logs/) ---
# Слои:
#   * `svidania.audit`  — бизнес-журнал (AuditLog в БД + logs/audit.log + консоль);
#   * `svidania.*`      — технические логи приложений (logs/app.log + консоль);
#   * `svidania.auth`   — консольные события входа/OTP (без записи кодов в файлы);
#   * `svidania.bot`    — Telegram-бот.
LOG_DIR = BASE_DIR / 'logs'
LOG_DIR.mkdir(exist_ok=True)
LOG_LEVEL = os.environ.get('DJANGO_LOG_LEVEL', 'INFO')

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{asctime} {levelname:8s} {name} {message}',
            'style': '{',
        },
        'simple': {
            'format': '{levelname:8s} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'simple',
        },
        'file': {
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'app.log'),
            'maxBytes': 5 * 1024 * 1024,
            'backupCount': 5,
            'formatter': 'verbose',
            'encoding': 'utf-8',
        },
        'audit_file': {
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(LOG_DIR / 'audit.log'),
            'maxBytes': 5 * 1024 * 1024,
            'backupCount': 5,
            'formatter': 'verbose',
            'encoding': 'utf-8',
        },
    },
    'root': {
        'handlers': ['console', 'file'],
        'level': LOG_LEVEL,
    },
    'loggers': {
        'django': {
            'handlers': ['console', 'file'],
            'level': LOG_LEVEL,
            'propagate': False,
        },
        # Строки «GET / ... 200» оставляем только в консоли, не раздувая app.log.
        'django.server': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
        'svidania': {
            'handlers': ['console', 'file'],
            'level': LOG_LEVEL,
            'propagate': False,
        },
        'svidania.audit': {
            'handlers': ['console', 'audit_file'],
            'level': 'INFO',
            'propagate': False,
        },
        'svidania.auth': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
        'svidania.bot': {
            'handlers': ['console', 'file'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}
