"""Отправка сообщений через Telegram-бота."""
import requests
from django.conf import settings


def send_telegram_message(chat_id, text):
    """Отправляет сообщение в Telegram. Возвращает True при успехе."""
    token = settings.TELEGRAM_BOT_TOKEN
    if not token:
        raise RuntimeError('TELEGRAM_BOT_TOKEN не задан')
    url = f'https://api.telegram.org/bot{token}/sendMessage'
    resp = requests.post(url, json={'chat_id': chat_id, 'text': text}, timeout=15)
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
