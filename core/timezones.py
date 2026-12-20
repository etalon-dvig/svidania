"""Часовые пояса: список для форм и сопоставление города -> пояс."""
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings

DEFAULT_TIMEZONE = 'Asia/Yekaterinburg'

TIMEZONES = [
    ('Europe/Kaliningrad', 'Калининград (UTC+2)'),
    ('Europe/Moscow', 'Москва (UTC+3)'),
    ('Europe/Samara', 'Самара (UTC+4)'),
    ('Asia/Yekaterinburg', 'Пермь и Екатеринбург (UTC+5)'),
    ('Asia/Omsk', 'Омск (UTC+6)'),
    ('Asia/Krasnoyarsk', 'Красноярск (UTC+7)'),
    ('Asia/Irkutsk', 'Иркутск (UTC+8)'),
    ('Asia/Yakutsk', 'Якутск (UTC+9)'),
    ('Asia/Vladivostok', 'Владивосток (UTC+10)'),
    ('Asia/Magadan', 'Магадан (UTC+11)'),
    ('Asia/Kamchatka', 'Камчатка (UTC+12)'),
]

CITY_TO_TIMEZONE = {
    'калининград': 'Europe/Kaliningrad',
    'москва': 'Europe/Moscow',
    'санкт-петербург': 'Europe/Moscow',
    'спб': 'Europe/Moscow',
    'самара': 'Europe/Samara',
    'пермь': 'Asia/Yekaterinburg',
    'екатеринбург': 'Asia/Yekaterinburg',
    'омск': 'Asia/Omsk',
    'красноярск': 'Asia/Krasnoyarsk',
    'иркутск': 'Asia/Irkutsk',
    'якутск': 'Asia/Yakutsk',
    'владивосток': 'Asia/Vladivostok',
    'магадан': 'Asia/Magadan',
    'камчатка': 'Asia/Kamchatka',
}


def zone_for(name):
    """ZoneInfo по имени с fallback на дефолтный пояс сервиса."""
    try:
        return ZoneInfo(name or DEFAULT_TIMEZONE)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(settings.TIME_ZONE or DEFAULT_TIMEZONE)


def city_timezone(city_name):
    """Пояс города по названию (fallback — дефолтный пояс)."""
    key = (city_name or '').strip().lower()
    return CITY_TO_TIMEZONE.get(key, DEFAULT_TIMEZONE)
