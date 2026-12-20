"""Начальные данные: города, заведения с аккаунтами, оферты, участники, история.

Идемпотентен: повторный запуск не дублирует данные.
"""
import random
from datetime import date, time, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import Account, Profile
from core.models import City, Venue, Offer
from ledger.services import get_balance, grant
from meetings.models import Booking
from meetings.services import close_meeting, has_active_booking

OFFER_EDITION_DATE = date(2026, 12, 11)
PASSWORD = '1234567890'
PARTS_PER_USER = 20

# (email, название, город, часовой пояс)
VENUE_SPECS = [
    ('test1@t.t', 'Пельменная', 'Пермь', 'Asia/Yekaterinburg'),
    ('test2@t.t', 'Рэсторан', 'Пермь', 'Asia/Yekaterinburg'),
    ('test3@t.t', 'макдоналдс', 'Москва', 'Europe/Moscow'),
]

MALE_NAMES = ['Александр', 'Дмитрий', 'Михаил', 'Иван', 'Сергей',
              'Андрей', 'Николай', 'Максим', 'Артём', 'Егор']
FEMALE_NAMES = ['Анна', 'Мария', 'Елена', 'Ольга', 'Наталья',
                'Татьяна', 'Екатерина', 'Ирина', 'Светлана', 'Юлия']


class Command(BaseCommand):
    help = 'Создаёт начальные данные: города, заведения, оферты, участников и историю встреч.'

    def handle(self, *args, **options):
        cities = self._seed_cities()
        self._seed_offers()
        self._seed_superuser()
        venues = self._seed_venues(cities)
        users = self._seed_users(cities['Пермь'])
        self._seed_bookings(venues, users)

        self.stdout.write(
            f'Городов: {City.objects.count()}, заведений: {Venue.objects.count()}, '
            f'участников: {Account.objects.filter(role=Account.Role.PARTICIPANT).count()}, '
            f'броней: {Booking.objects.count()}'
        )

    # --- Города, оферты, суперпользователь ---

    def _seed_cities(self):
        cities = {}
        for name in ('Пермь', 'Москва'):
            city, _ = City.objects.get_or_create(name=name)
            cities[name] = city
        return cities

    def _seed_offers(self):
        specs = [
            (Offer.Kind.PUBLIC, 'ОФЕРТА ПОЛЬЗОВАТЕЛЮ.txt'),
            (Offer.Kind.VENUE, 'ОФЕРТА ЗАВЕДЕНИЮ.txt'),
        ]
        for kind, filename in specs:
            if Offer.objects.filter(kind=kind, is_current=True).exists():
                continue
            path = settings.BASE_DIR / filename
            text = path.read_text(encoding='utf-8')
            Offer.objects.create(kind=kind, text=text, edition_date=OFFER_EDITION_DATE, is_current=True)

    def _seed_superuser(self):
        User = get_user_model()
        if User.objects.filter(is_superuser=True).exists():
            return
        if settings.DEBUG:
            User.objects.create_superuser('admin', 'admin@example.com', 'admin')
            self.stdout.write(self.style.WARNING('Создан суперпользователь admin / admin — смените пароль!'))
        else:
            self.stdout.write(self.style.WARNING(
                'Продакшен: суперпользователь не создан. Выполните manage.py createsuperuser вручную.'
            ))

    # --- Заведения с аккаунтами ---

    def _seed_venues(self, cities):
        venues = []
        for email, name, city_name, tz_name in VENUE_SPECS:
            account, _ = Account.objects.get_or_create(
                email=email, role=Account.Role.VENUE_REP,
                defaults={'password': make_password(PASSWORD)},
            )
            city = cities[city_name]
            venue, _ = Venue.objects.get_or_create(
                name=name,
                defaults={
                    'city': city,
                    'address': 'г. Пермь' if city_name == 'Пермь' else 'г. Москва',
                    'account': account,
                    'open_time': time(10, 0),
                    'close_time': time(23, 0),
                    'tables_count': 4,
                    'rate': 300,
                    'timezone': tz_name,
                },
            )
            if venue.account_id != account.pk:
                venue.account = account
                venue.save(update_fields=['account'])
            if venue.city_id != city.pk:
                venue.city = city
                venue.save(update_fields=['city'])
            if venue.timezone != tz_name:
                venue.timezone = tz_name
                venue.save(update_fields=['timezone'])
            venues.append(venue)
            self.stdout.write(self.style.SUCCESS(f'Заведение: {name} ({email}, {city_name}, {tz_name})'))
        return venues

    # --- Участники (20 человек в Перми, реальные имена) ---

    def _seed_users(self, perm):
        users = []
        for i in range(1, 21):
            email = f'user{i}@user.test'
            account, _ = Account.objects.get_or_create(
                email=email, role=Account.Role.PARTICIPANT,
                defaults={'password': make_password(PASSWORD)},
            )
            if not account.password:
                account.password = make_password(PASSWORD)
                account.save(update_fields=['password'])

            male = i % 2 == 1
            name = MALE_NAMES[(i - 1) // 2] if male else FEMALE_NAMES[(i - 1) // 2]
            gender = Profile.Gender.MALE if male else Profile.Gender.FEMALE
            Profile.objects.get_or_create(
                account=account,
                defaults={
                    'name': name,
                    'age': 20 + (i % 6),
                    'gender': gender,
                    'city': perm,
                    'age_from': 20,
                    'age_to': 30,
                    'is_adult': True,
                    'consent_at': timezone.now(),
                    'offer_version': '1.0',
                    'offer_at': timezone.now(),
                },
            )

            balance = get_balance(account)['parts']
            if balance < PARTS_PER_USER:
                grant(account, PARTS_PER_USER - balance, ref_type='seed', ref_id='initial', actor_id='seed')

            users.append(account)
            self.stdout.write(f'Участник: {email} ({name})')
        return users

    # --- История и активные встречи ---

    def _seed_bookings(self, venues, users):
        perm_venues = [v for v in venues if v.city and v.city.name == 'Пермь']
        males = users[0::2]
        females = users[1::2]
        pairs = list(zip(males, females))  # 10 пар

        # История с разными исходами: по 10 на каждое пермское заведение.
        for venue in perm_venues:
            if Booking.objects.filter(venue=venue).count() >= 10:
                continue
            for k in range(10):
                a, b = pairs[k % len(pairs)]
                slot_start = timezone.now() - timedelta(days=10 - k, hours=k % 3)
                booking = Booking.objects.create(
                    status='CONFIRMED',
                    venue=venue,
                    slot_start=slot_start,
                    participant_a=a,
                    participant_b=b,
                    proposer=a,
                    confirmed_at=slot_start - timedelta(hours=5),
                )
                if k < 5:
                    # Оба явились — состоялась, 2 коктейля.
                    close_meeting(booking)
                elif k < 7:
                    # Не пришёл один участник (поочерёдно).
                    no_show = b if k == 5 else a
                    close_meeting(booking, no_show_participant=no_show)
                elif k == 7:
                    # Никто не пришёл.
                    close_meeting(booking, nobody_came=True)
                else:
                    # Отменена.
                    booking.status = Booking.Status.CANCELLED
                    booking.closed_reason = 'CANCEL'
                    booking.cancelled_at = slot_start - timedelta(hours=6)
                    booking.save()
            self.stdout.write(self.style.SUCCESS(f'История встреч для «{venue.name}»: 10 бронирований'))

        # Активные встречи: не менее 9 в сумме по Перми, завершение в текущем часе.
        active_count = Booking.objects.filter(venue__in=perm_venues, status='CONFIRMED').count()
        if active_count < 9:
            now = timezone.now()
            created = 0
            for a, b in pairs:
                if created >= 9 - active_count:
                    break
                if has_active_booking(a) or has_active_booking(b):
                    continue
                # Начало 20–50 минут назад: встреча активна и завершится в ближайший час.
                slot_start = now - timedelta(minutes=random.randint(20, 50))
                Booking.objects.create(
                    status='CONFIRMED',
                    venue=perm_venues[created % len(perm_venues)],
                    slot_start=slot_start,
                    participant_a=a,
                    participant_b=b,
                    proposer=a,
                    confirmed_at=slot_start - timedelta(hours=5),
                )
                created += 1
            self.stdout.write(self.style.SUCCESS(f'Активных встреч по Перми: {Booking.objects.filter(venue__in=perm_venues, status="CONFIRMED").count()}'))
