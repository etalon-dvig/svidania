"""Проверка доменной логики (запускается и напрямую, и через pytest)."""
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from domain.outcomes import (  # noqa: E402
    resolve_outcome, block_until, HELD, NOT_HELD, NO_SHOW_SOLO, NO_SHOW_BOTH, AUTO_HELD,
)
from domain.booking import (  # noqa: E402
    transition, can_cancel, can_reschedule, can_mark_late, can_report_no_show,
    can_propose_mutual_cancel, InvalidTransition,
    PENDING, PROPOSED, CONFIRMED, CANCELLED, COMPLETED, NOT_HELD as ST_NOT_HELD,
)
from domain.matching import is_compatible, MALE, FEMALE  # noqa: E402

H = timedelta(hours=1)
START = datetime(2026, 1, 10, 12, 0)
A_ID, B_ID = 'a', 'b'


def _check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def _candidate(**over):
    c = dict(account_id='x', gender=MALE, city_id='c1', age=30, age_from=25, age_to=35,
             balance_parts=1, has_active_blocking=False, has_active_booking=False)
    c.update(over)
    return c


def test_outcomes():
    # По умолчанию — оба явились: 2 коктейля, списание у обоих, без блоков.
    r = resolve_outcome(A_ID, B_ID)
    _check(r['outcome'] == HELD and r['reason'] == AUTO_HELD, 'по умолчанию HELD')
    _check(r['spend_a'] and r['spend_b'] and not r['block_a'] and not r['block_b'], 'held: списание, без блоков')
    _check(r['cocktails'] == ['a', 'b'], 'held: 2 коктейля')

    # Не пришёл A → B получает коктейль, B не платит, A блок + списание.
    r = resolve_outcome(A_ID, B_ID, no_show_participant_id=A_ID)
    _check(r['outcome'] == NOT_HELD and r['reason'] == NO_SHOW_SOLO, 'solo A')
    _check(r['spend_a'] and not r['spend_b'] and r['block_a'] and not r['block_b'], 'solo A: списание/блок')
    _check(r['cocktails'] == ['b'], 'solo A: коктейль B')

    # Не пришёл B.
    r = resolve_outcome(A_ID, B_ID, no_show_participant_id=B_ID)
    _check(r['spend_b'] and not r['spend_a'] and r['block_b'] and not r['block_a'], 'solo B')
    _check(r['cocktails'] == ['a'], 'solo B: коктейль A')

    # Никто не пришёл.
    r = resolve_outcome(A_ID, B_ID, nobody_came=True)
    _check(r['outcome'] == NOT_HELD and r['reason'] == NO_SHOW_BOTH, 'nobody')
    _check(r['spend_a'] and r['spend_b'] and r['block_a'] and r['block_b'], 'nobody: оба платят и блокируются')
    _check(r['cocktails'] == [], 'nobody: без коктейлей')


def test_block_until():
    _check(block_until(datetime(2026, 1, 10, 12, 0)) == datetime(2026, 1, 17, 12, 0), '+7 дней')


def test_booking():
    b0 = {'status': PENDING, 'venue_id': None, 'slot_start': None, 'pending_slot_start': None,
          'mutual_cancel_proposer': None}
    b1 = transition(b0, {'type': 'PROPOSE', 'venue_id': 'v1', 'slot_start': START})
    _check(b1['status'] == PROPOSED and b1['slot_start'] == START, 'propose')
    b2 = transition(b1, {'type': 'CONFIRM'})
    _check(b2['status'] == CONFIRMED, 'confirm')
    b3 = transition(b2, {'type': 'COMPLETE'})
    _check(b3['status'] == COMPLETED, 'complete')
    b3n = transition(b2, {'type': 'NOT_HELD'})
    _check(b3n['status'] == ST_NOT_HELD, 'not_held')

    def _raises(fn):
        try:
            fn()
            return False
        except InvalidTransition:
            return True

    _check(_raises(lambda: transition(b0, {'type': 'CONFIRM'})), 'нельзя confirm из PENDING')

    at6 = START - 6 * H
    under6 = at6 + timedelta(seconds=1)
    _check(can_cancel(START, at6) is True, 'отмена ровно за 6ч')
    _check(can_cancel(START, under6) is False, 'отмена <6ч запрещена')
    _check(transition(b2, {'type': 'CANCEL', 'now': at6})['status'] == CANCELLED, 'отмена за 6ч')
    _check(_raises(lambda: transition(b2, {'type': 'CANCEL', 'now': under6})), 'отмена <6ч throws')

    # Обоюдная отмена.
    _check(can_propose_mutual_cancel(START, under6) is True, 'обоюдная отмена доступна после 6ч рубежа')
    _check(can_propose_mutual_cancel(START, at6) is False, 'обоюдная отмена недоступна ровно за 6ч (есть односторонняя)')
    cut = START - 29 * timedelta(minutes=1)
    _check(can_propose_mutual_cancel(START, cut) is False, 'обоюдная отмена скрыта за 30 мин')
    m1 = transition(b2, {'type': 'MUTUAL_CANCEL_PROPOSE', 'account_id': A_ID, 'now': under6})
    _check(m1['mutual_cancel_proposer'] == A_ID, 'mutual propose')
    _check(_raises(lambda: transition(m1, {'type': 'MUTUAL_CANCEL_CONFIRM', 'account_id': A_ID})), 'нельзя самому подтвердить')
    m2 = transition(m1, {'type': 'MUTUAL_CANCEL_CONFIRM', 'account_id': B_ID})
    _check(m2['status'] == CANCELLED and m2['mutual_cancel_proposer'] is None, 'mutual confirm')

    # Окна опоздания и неявки.
    _check(can_mark_late(START, START - 30 * timedelta(minutes=1)) is True, 'опоздание: -30 мин')
    _check(can_mark_late(START, START + 5 * timedelta(minutes=1)) is True, 'опоздание: +5 мин')
    _check(can_mark_late(START, START + 6 * timedelta(minutes=1)) is False, 'опоздание: +6 мин нельзя')
    _check(can_report_no_show(START, START + 10 * timedelta(minutes=1)) is True, 'неявка: +10 мин')
    _check(can_report_no_show(START, START + 9 * timedelta(minutes=1)) is False, 'неявка: до +10 мин нельзя')

    # Перенос.
    at1 = START - 1 * H
    under1 = at1 + timedelta(seconds=1)
    _check(can_reschedule(START, at1) is True, 'перенос ровно за 1ч')
    _check(can_reschedule(START, under1) is False, 'перенос <1ч запрещён')
    new_start = START + 2 * H
    r1 = transition(b2, {'type': 'RESCHEDULE_PROPOSE', 'slot_start': new_start, 'now': at1})
    _check(r1['status'] == CONFIRMED and r1['pending_slot_start'] == new_start, 'перенос: pending')
    r2 = transition(r1, {'type': 'RESCHEDULE_CONFIRM', 'now': new_start - 1 * H})
    _check(r2['slot_start'] == new_start and r2['pending_slot_start'] is None, 'перенос: применён')


def test_matching():
    _check(is_compatible(_candidate(account_id='m'), _candidate(account_id='f', gender=FEMALE)) is True, 'совместимы')
    _check(is_compatible(_candidate(account_id='m'), _candidate(account_id='m2')) is False, 'одинаковый пол')
    _check(is_compatible(_candidate(account_id='m'), _candidate(account_id='f', gender=FEMALE, city_id='c2')) is False, 'город')
    _check(is_compatible(_candidate(account_id='m', age=40), _candidate(account_id='f', gender=FEMALE)) is False, 'возраст')
    _check(is_compatible(_candidate(account_id='m', balance_parts=0), _candidate(account_id='f', gender=FEMALE)) is False, 'нет участий')
    _check(is_compatible(_candidate(account_id='m', has_active_blocking=True), _candidate(account_id='f', gender=FEMALE)) is False, 'блокировка')
    _check(is_compatible(_candidate(account_id='m', has_active_booking=True), _candidate(account_id='f', gender=FEMALE)) is False, 'в паре')


def main():
    test_outcomes()
    test_block_until()
    test_booking()
    test_matching()
    print('OK: все проверки доменной логики прошли')


if __name__ == '__main__':
    main()
