"""Шаблонные фильтры для отображения времени в часовом поясе заведения."""
from django import template
from django.utils import timezone

from core.timezones import zone_for

register = template.Library()


@register.filter
def localtz(value, tz_name):
    """Возвращает aware-datetime как наивное местное время в поясе tz_name.

    Возвращается наивный datetime, чтобы следующий фильтр `|date` не применял
    повторную конвертацию (Django `date` конвертирует только aware-значения).
    """
    if value is None:
        return value
    return timezone.localtime(value, timezone=zone_for(tz_name)).replace(tzinfo=None)
