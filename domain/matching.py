"""Совместимость пары (ТЗ, раздел 4.3)."""

MALE = 'MALE'
FEMALE = 'FEMALE'


def is_compatible(a, b):
    """Проверяет совместимость двух кандидатов.

    a, b — dict с ключами: account_id, gender, city_id, age, age_from, age_to,
    balance_parts, has_active_blocking, has_active_booking.
    """
    if a['account_id'] == b['account_id']:
        return False
    if a['gender'] == b['gender']:
        return False
    if a['city_id'] != b['city_id']:
        return False
    if not _age_in_range(a['age'], b):
        return False
    if not _age_in_range(b['age'], a):
        return False
    if a['balance_parts'] < 1 or b['balance_parts'] < 1:
        return False
    if a['has_active_blocking'] or b['has_active_blocking']:
        return False
    if a['has_active_booking'] or b['has_active_booking']:
        return False
    return True


def _age_in_range(age, target):
    return target['age_from'] <= age <= target['age_to']
