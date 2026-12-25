"""Отправка сообщений через Telegram-бота."""
import os
import socket
import struct

import requests
from django.conf import settings

# mixed-port mihomo на хосте, если прокси не задан явно.
DEFAULT_PROXY_PORT = 7890


def _default_gateway():
    """IP шлюза текущей Docker-сети (он же адрес хоста в этой сети)."""
    try:
        with open('/proc/net/route', encoding='ascii') as fh:
            next(fh, None)
            for line in fh:
                fields = line.split()
                if len(fields) >= 3 and fields[1] == '00000000':
                    try:
                        return socket.inet_ntoa(struct.pack('<L', int(fields[2], 16)))
                    except (OSError, ValueError):
                        return None
    except OSError:
        return None
    return None


def telegram_proxies():
    """Прокси для запросов к api.telegram.org или None.

    Приоритет у TELEGRAM_PROXY_URL. Если он пуст, а код запущен в Docker,
    берём шлюз текущей bridge-сети: именно на нём в проде слушает mihomo.
    """
    url = (settings.TELEGRAM_PROXY_URL or '').strip()
    if not url and os.path.exists('/.dockerenv'):
        gateway = _default_gateway()
        if gateway:
            url = f'http://{gateway}:{DEFAULT_PROXY_PORT}'
    if not url:
        return None
    return {'http': url, 'https': url}


def send_telegram_message(chat_id, text):
    """Отправляет сообщение в Telegram. Возвращает True при успехе."""
    token = settings.TELEGRAM_BOT_TOKEN
    if not token:
        raise RuntimeError('TELEGRAM_BOT_TOKEN не задан')
    url = f'https://api.telegram.org/bot{token}/sendMessage'
    resp = requests.post(
        url,
        json={'chat_id': chat_id, 'text': text},
        timeout=15,
        proxies=telegram_proxies(),
    )
    data = resp.json()
    if not data.get('ok'):
        raise RuntimeError(f'Telegram API error: {data}')
    return True


def organizer_chat_ids():
    """Список chat_id организатора (TELEGRAM_ORGANIZER_CHAT_ID, можно несколько через запятую)."""
    raw = settings.TELEGRAM_ORGANIZER_CHAT_ID
    if not raw:
        return []
    return [part.strip() for part in str(raw).split(',') if part.strip()]
