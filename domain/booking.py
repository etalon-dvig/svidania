"""Машина состояний бронирования (новый план обработки встреч).

Чистые функции без побочных эффектов.
"""
from datetime import timedelta

PENDING = 'PENDING'
PROPOSED = 'PROPOSED'
CONFIRMED = 'CONFIRMED'
CANCELLED = 'CANCELLED'
COMPLETED = 'COMPLETED'
NOT_HELD = 'NOT_HELD'

HOUR = timedelta(hours=1)
CANCEL_DEADLINE = 6 * HOUR           # односторонняя отмена ≥ 6 ч до начала
MUTUAL_CANCEL_CUTOFF = 30 * timedelta(minutes=1)  # обоюдная отмена скрывается за 30 мин
RESCHEDULE_DEADLINE = 1 * HOUR       # перенос ≥ 1 ч до начала
LATE_WINDOW_BEFORE = 30 * timedelta(minutes=1)   # «я опаздываю» — с 30 мин до
LATE_WINDOW_AFTER = 5 * timedelta(minutes=1)     # ... до 5 мин после начала
NO_SHOW_REPORT_DELAY = 10 * timedelta(minutes=1)  # неявка фиксируется через 10 мин


class InvalidTransition(Exception):
    pass


def can_cancel(slot_start, now):
    """Односторонняя отмена: не позднее 6 часов до начала."""
    return slot_start - now >= CANCEL_DEADLINE


def can_propose_mutual_cancel(slot_start, now):
    """Обоюдная отмена: после 6-часового рубежа и не позднее 30 минут до начала."""
    return CANCEL_DEADLINE > slot_start - now >= MUTUAL_CANCEL_CUTOFF


def can_reschedule(slot_start, now):
    return slot_start - now >= RESCHEDULE_DEADLINE


def can_mark_late(slot_start, now):
    """Кнопка «я опаздываю» видна с 30 мин до начала и до 5 мин после."""
    return slot_start - LATE_WINDOW_BEFORE <= now <= slot_start + LATE_WINDOW_AFTER


def can_report_no_show(slot_start, now):
    """Неявку можно отметить через 10 минут после начала и до автозакрытия (+1 ч)."""
    return slot_start + NO_SHOW_REPORT_DELAY <= now <= slot_start + HOUR


def transition(booking, action):
    """Применяет действие к брони и возвращает новое состояние.

    booking — dict с ключами: status, venue_id, slot_start, pending_slot_start,
    mutual_cancel_proposer. action — dict с ключом 'type' и доп. полями.
    """
    b = dict(booking)
    b.setdefault('mutual_cancel_proposer', None)
    atype = action['type']

    if atype == 'PROPOSE':
        if b['status'] not in (PENDING, PROPOSED):
            raise InvalidTransition(f"Нельзя предложить время из статуса {b['status']}")
        b['status'] = PROPOSED
        b['venue_id'] = action['venue_id']
        b['slot_start'] = action['slot_start']

    elif atype == 'CONFIRM':
        if b['status'] != PROPOSED:
            raise InvalidTransition(f"Подтвердить можно только из статуса PROPOSED (текущий: {b['status']})")
        b['status'] = CONFIRMED

    elif atype == 'CANCEL':
        if b['status'] in (CANCELLED, COMPLETED, NOT_HELD):
            raise InvalidTransition(f"Нельзя отменить из статуса {b['status']}")
        if b['status'] == CONFIRMED and b['slot_start'] and not can_cancel(b['slot_start'], action['now']):
            raise InvalidTransition("Односторонняя отмена доступна не позднее чем за 6 часов")
        b['status'] = CANCELLED

    elif atype == 'MUTUAL_CANCEL_PROPOSE':
        if b['status'] != CONFIRMED or not b['slot_start']:
            raise InvalidTransition("Обоюдную отмену можно предложить только по подтверждённой встрече")
        if not can_propose_mutual_cancel(b['slot_start'], action['now']):
            raise InvalidTransition("Обоюдная отмена доступна в окне от 6 часов до 30 минут до начала")
        b['mutual_cancel_proposer'] = action['account_id']

    elif atype == 'MUTUAL_CANCEL_CONFIRM':
        if b['status'] != CONFIRMED:
            raise InvalidTransition("Подтвердить обоюдную отмену можно только по подтверждённой встрече")
        if b['mutual_cancel_proposer'] is None:
            raise InvalidTransition("Нет запроса на обоюдную отмену")
        if b['mutual_cancel_proposer'] == action['account_id']:
            raise InvalidTransition("Подтвердить обоюдную отмену должен второй участник")
        b['status'] = CANCELLED
        b['mutual_cancel_proposer'] = None

    elif atype == 'RESCHEDULE_PROPOSE':
        if b['status'] != CONFIRMED or not b['slot_start']:
            raise InvalidTransition("Перенос доступен только для подтверждённой брони")
        if not can_reschedule(b['slot_start'], action['now']):
            raise InvalidTransition("Перенос доступен не позднее чем за 1 час до начала")
        b['pending_slot_start'] = action['slot_start']

    elif atype == 'RESCHEDULE_CONFIRM':
        if b['status'] != CONFIRMED or not b['pending_slot_start']:
            raise InvalidTransition("Нет предложенного времени для подтверждения переноса")
        if not can_reschedule(b['pending_slot_start'], action['now']):
            raise InvalidTransition("Новое время должно быть не ближе чем за 1 час до начала")
        b['slot_start'] = b['pending_slot_start']
        b['pending_slot_start'] = None

    elif atype == 'COMPLETE':
        if b['status'] != CONFIRMED:
            raise InvalidTransition(f"Завершить можно только подтверждённую встречу (текущий: {b['status']})")
        b['status'] = COMPLETED

    elif atype == 'NOT_HELD':
        if b['status'] != CONFIRMED:
            raise InvalidTransition(f"Отметить как несостоявшуюся можно только подтверждённую встречу (текущий: {b['status']})")
        b['status'] = NOT_HELD

    else:
        raise InvalidTransition(f"Неизвестное действие: {atype}")

    return b
