"""Django-тесты ключевых сервисов (запуск: manage.py test tests.test_services)."""
from datetime import timedelta

from django.contrib.auth.hashers import make_password
from django.test import TestCase
from django.utils import timezone

from accounts.models import Account
from core.models import City, Venue
from ledger.services import get_balance, grant, spend
from meetings.models import Booking, Blocking, CocktailIssue, MeetingOutcome, SlotOccupancy
from meetings.services import cancel, close_meeting, confirm_mutual_cancel, propose_mutual_cancel


def make_participant(email):
    return Account.objects.create(email=email, role=Account.Role.PARTICIPANT, password=make_password('x'))


class CloseMeetingTests(TestCase):
    def setUp(self):
        self.city = City.objects.create(name='Пермь')
        self.venue = Venue.objects.create(name='Тестовое', city=self.city)
        self.a = make_participant('a@test.test')
        self.b = make_participant('b@test.test')

    def _booking(self, **kwargs):
        defaults = dict(
            status='CONFIRMED',
            venue=self.venue,
            slot_start=timezone.now() - timedelta(hours=2),
            participant_a=self.a,
            participant_b=self.b,
            proposer=self.a,
        )
        defaults.update(kwargs)
        return Booking.objects.create(**defaults)

    def test_close_held(self):
        grant(self.a, 5)
        grant(self.b, 5)
        booking = self._booking()

        result = close_meeting(booking)

        booking.refresh_from_db()
        self.assertEqual(booking.status, 'COMPLETED')
        self.assertEqual(result['outcome'], 'HELD')
        self.assertEqual(booking.closed_reason, 'AUTO_HELD')
        self.assertTrue(MeetingOutcome.objects.filter(booking=booking).exists())
        self.assertEqual(CocktailIssue.objects.filter(booking=booking).count(), 2)
        # оба списали по одному участию
        self.assertEqual(get_balance(self.a)['parts'], 4)
        self.assertEqual(get_balance(self.b)['parts'], 4)
        # повторный вызов идемпотентен
        self.assertIsNone(close_meeting(booking))

    def test_close_no_show_solo(self):
        grant(self.a, 5)
        grant(self.b, 5)
        booking = self._booking()

        close_meeting(booking, no_show_participant=self.b)

        booking.refresh_from_db()
        self.assertEqual(booking.status, 'NOT_HELD')
        self.assertEqual(booking.closed_reason, 'NO_SHOW_SOLO')
        self.assertEqual(booking.no_show_participant_id, self.b.pk)
        # явившийся A не платит и получает коктейль
        self.assertEqual(get_balance(self.a)['parts'], 5)
        self.assertEqual(CocktailIssue.objects.filter(booking=booking, participant=self.a).count(), 1)
        # неявившийся B платит и блокируется на неделю
        self.assertEqual(get_balance(self.b)['parts'], 4)
        self.assertTrue(Blocking.objects.filter(account=self.b, active=True).exists())

    def test_close_nobody_came(self):
        grant(self.a, 5)
        grant(self.b, 5)
        booking = self._booking()

        close_meeting(booking, nobody_came=True)

        booking.refresh_from_db()
        self.assertEqual(booking.status, 'NOT_HELD')
        self.assertEqual(booking.closed_reason, 'NO_SHOW_BOTH')
        # оба платят, блокируются, коктейлей нет
        self.assertEqual(get_balance(self.a)['parts'], 4)
        self.assertEqual(get_balance(self.b)['parts'], 4)
        self.assertEqual(CocktailIssue.objects.filter(booking=booking).count(), 0)
        self.assertTrue(Blocking.objects.filter(account=self.a, active=True).exists())
        self.assertTrue(Blocking.objects.filter(account=self.b, active=True).exists())


class SpendTests(TestCase):
    def setUp(self):
        self.account = make_participant('c@test.test')

    def test_spend_idempotent(self):
        grant(self.account, 2)
        self.assertIsNotNone(spend(self.account, 1, 'Booking', '1', 'k:1'))
        self.assertEqual(get_balance(self.account)['parts'], 1)
        self.assertIsNone(spend(self.account, 1, 'Booking', '1', 'k:1'))
        self.assertEqual(get_balance(self.account)['parts'], 1)

    def test_spend_insufficient(self):
        grant(self.account, 1)
        with self.assertRaises(ValueError):
            spend(self.account, 2, 'Booking', '1', 'k:2')


class CancelTests(TestCase):
    def setUp(self):
        self.city = City.objects.create(name='Пермь')
        self.venue = Venue.objects.create(name='Тестовое', city=self.city)
        self.a = make_participant('a@test.test')
        self.b = make_participant('b@test.test')

    def _booking(self, slot_start):
        return Booking.objects.create(
            status='CONFIRMED', venue=self.venue, slot_start=slot_start,
            participant_a=self.a, participant_b=self.b, proposer=self.a,
        )

    def test_cancel_before_deadline(self):
        booking = self._booking(timezone.now() + timedelta(hours=8))
        SlotOccupancy.objects.create(venue=self.venue, start_at=booking.slot_start, seq=1, booking=booking)

        cancel(self.a, booking)

        booking.refresh_from_db()
        self.assertEqual(booking.status, 'CANCELLED')
        self.assertEqual(booking.closed_reason, 'CANCEL')
        self.assertIsNotNone(booking.cancelled_at)
        self.assertFalse(SlotOccupancy.objects.filter(booking=booking).exists())

    def test_cancel_too_late(self):
        booking = self._booking(timezone.now() + timedelta(hours=2))
        with self.assertRaises(ValueError):
            cancel(self.a, booking)


class MutualCancelTests(TestCase):
    def setUp(self):
        self.city = City.objects.create(name='Пермь')
        self.venue = Venue.objects.create(name='Тестовое', city=self.city)
        self.a = make_participant('a@test.test')
        self.b = make_participant('b@test.test')

    def _booking(self, slot_start):
        return Booking.objects.create(
            status='CONFIRMED', venue=self.venue, slot_start=slot_start,
            participant_a=self.a, participant_b=self.b, proposer=self.a,
        )

    def test_mutual_cancel_flow(self):
        # 2 часа до начала — в окне обоюдной отмены
        booking = self._booking(timezone.now() + timedelta(hours=2))
        propose_mutual_cancel(self.a, booking)
        booking.refresh_from_db()
        self.assertEqual(booking.mutual_cancel_proposer_id, self.a.pk)
        self.assertEqual(booking.status, 'CONFIRMED')  # статус не меняется до подтверждения

        confirm_mutual_cancel(self.b, booking)
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'CANCELLED')
        self.assertEqual(booking.closed_reason, 'MUTUAL_CANCEL')
        self.assertIsNone(booking.mutual_cancel_proposer)

    def test_mutual_cancel_propose_too_early(self):
        # 8 часов — ещё доступна односторонняя отмена, обоюдная запрещена
        booking = self._booking(timezone.now() + timedelta(hours=8))
        with self.assertRaises(ValueError):
            propose_mutual_cancel(self.a, booking)

    def test_mutual_cancel_propose_too_late(self):
        # 10 минут — позже 30-минутного рубежа
        booking = self._booking(timezone.now() + timedelta(minutes=10))
        with self.assertRaises(ValueError):
            propose_mutual_cancel(self.a, booking)

    def test_mutual_cancel_confirm_requires_proposal(self):
        booking = self._booking(timezone.now() + timedelta(hours=2))
        with self.assertRaises(ValueError):
            confirm_mutual_cancel(self.b, booking)

    def test_mutual_cancel_confirm_wrong_party(self):
        booking = self._booking(timezone.now() + timedelta(hours=2))
        propose_mutual_cancel(self.a, booking)
        # подтвердить должен второй участник, а не инициатор
        with self.assertRaises(ValueError):
            confirm_mutual_cancel(self.a, booking)
