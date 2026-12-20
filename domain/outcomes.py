"""Матрица исходов встречи (новый план: явка по умолчанию, неявку подтверждает заведение).

Чистые функции без побочных эффектов — единственный источник правды по списанию
участий, блокировкам и выдаче коктейлей.

Правило по умолчанию: участники считаются явившимися (никаких действий не нужно).
Неявку фиксирует только заведение: либо «не пришёл один» (no_show_participant_id),
либо «никто не пришёл» (nobody_came).
"""
from datetime import timedelta

HELD = 'HELD'              # Состоялась (оба явились)
NOT_HELD = 'NOT_HELD'      # Не состоялась (есть неявка)

NO_SHOW_SOLO = 'NO_SHOW_SOLO'   # не пришёл один участник
NO_SHOW_BOTH = 'NO_SHOW_BOTH'   # никто не пришёл
AUTO_HELD = 'AUTO_HELD'         # автозакрытие, оба явились

BLOCK_DURATION_DAYS = 7    # блок за неявку — неделя


def resolve_outcome(participant_a_id, participant_b_id, no_show_participant_id=None, nobody_came=False):
    """Определяет исход встречи по факту неявки.

    Возвращает dict: outcome, reason, spend_a, spend_b, block_a, block_b, cocktails.
    spend_a/spend_b — списать одно участие; block_a/block_b — наложить блок на неделю;
    cocktails — список ключей ('a'/'b') участников, которым выдать коктейль.
    """
    if nobody_came:
        return {
            'outcome': NOT_HELD, 'reason': NO_SHOW_BOTH,
            'spend_a': True, 'spend_b': True, 'block_a': True, 'block_b': True,
            'cocktails': [],
        }

    if no_show_participant_id == participant_a_id:
        return {
            'outcome': NOT_HELD, 'reason': NO_SHOW_SOLO,
            'spend_a': True, 'spend_b': False, 'block_a': True, 'block_b': False,
            'cocktails': ['b'],
        }

    if no_show_participant_id == participant_b_id:
        return {
            'outcome': NOT_HELD, 'reason': NO_SHOW_SOLO,
            'spend_a': False, 'spend_b': True, 'block_a': False, 'block_b': True,
            'cocktails': ['a'],
        }

    # По умолчанию — оба явились.
    return {
        'outcome': HELD, 'reason': AUTO_HELD,
        'spend_a': True, 'spend_b': True, 'block_a': False, 'block_b': False,
        'cocktails': ['a', 'b'],
    }


def block_until(from_dt):
    """Срок окончания блокировки за неявку: +7 дней."""
    return from_dt + timedelta(days=BLOCK_DURATION_DAYS)
