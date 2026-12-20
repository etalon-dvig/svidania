from datetime import time

from django.db import models


class City(models.Model):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        verbose_name_plural = 'cities'

    def __str__(self):
        return self.name


class Venue(models.Model):
    city = models.ForeignKey(City, on_delete=models.SET_NULL, null=True, blank=True, related_name='venues')
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=300, blank=True, default='')
    # Аккаунт представителя заведения (вход в админку заведения по email+паролю).
    account = models.OneToOneField(
        'accounts.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='venue'
    )
    timezone = models.CharField('Часовой пояс', max_length=64, default='Asia/Yekaterinburg')
    open_time = models.TimeField(default=time(10, 0))
    close_time = models.TimeField(default=time(23, 0))
    tables_count = models.PositiveIntegerField(default=1)
    avg_check = models.PositiveIntegerField(null=True, blank=True)
    rate = models.PositiveIntegerField(default=0)  # ставка за коктейль
    paused = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    def tz(self):
        """Часовой пояс заведения как ZoneInfo."""
        from .timezones import zone_for
        return zone_for(self.timezone)


class VenueClosedSlot(models.Model):
    """Закрытый (недоступный для бронирования) слот заведения по дню недели и времени."""
    venue = models.ForeignKey(Venue, on_delete=models.CASCADE, related_name='closed_slots')
    weekday = models.PositiveSmallIntegerField()  # 1=Пн .. 7=Вс (ISO)
    time = models.TimeField()

    class Meta:
        ordering = ['weekday', 'time']
        constraints = [
            models.UniqueConstraint(fields=['venue', 'weekday', 'time'], name='uniq_venue_closed_slot'),
        ]

    def __str__(self):
        return f'{self.venue_id}: {self.weekday} {self.time:%H:%M}'


class VenueApplication(models.Model):
    """Заявка от заведения (самоподача)."""

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'На рассмотрении'
        APPROVED = 'APPROVED', 'Одобрено'
        REJECTED = 'REJECTED', 'Отклонено'

    # Основные данные
    name = models.CharField('Название заведения', max_length=200)
    city = models.CharField('Город', max_length=100)
    address = models.CharField('Адрес заведения', max_length=300)
    admin_name = models.CharField('Имя администратора', max_length=200)
    admin_phone = models.CharField('Телефон администратора', max_length=50)
    avg_check = models.PositiveIntegerField('Средний чек на гостя (₽)')
    tables_count = models.PositiveIntegerField('Сколько столиков готовы выделять одновременно')
    open_time = models.TimeField('С какого времени (начало работы)')
    close_time = models.TimeField('До какого времени (конец работы)')
    timezone = models.CharField('Часовой пояс заведения', max_length=64)
    booking_days = models.JSONField('Дни приёма бронирований (Пн–Вс)', default=list)  # 1=Пн .. 7=Вс

    # Данные для договора
    legal_name = models.CharField('Наименование организации или ФИО ИП', max_length=300)
    inn = models.CharField('ИНН партнёра', max_length=12)
    representative_name = models.CharField('ФИО уполномоченного представителя', max_length=200)
    authority_basis = models.CharField('Основание полномочий', max_length=300)
    offer_accepted = models.BooleanField('Подтверждаю полномочия и принятие оферты', default=False)

    # Реквизиты для оплаты коктейлей
    payee_name = models.CharField('Наименование получателя', max_length=300)
    payee_inn = models.CharField('ИНН получателя', max_length=12)
    kpp = models.CharField('КПП организации', max_length=9, blank=True, default='')
    account_number = models.CharField('Расчётный счёт', max_length=20)
    bank_name = models.CharField('Банк получателя', max_length=200)
    bic = models.CharField('БИК', max_length=9)
    correspondent_account = models.CharField('Корреспондентский счёт', max_length=20, blank=True, default='')

    # Согласие и обязательства
    requirements_accepted = models.BooleanField(
        'Подтверждаю: в часы бронирования доступны столики, кухня, напитки и администратор',
        default=False,
    )
    data_consent = models.BooleanField('Согласие на обработку данных', default=False)

    # Модерация
    status = models.CharField('Статус', max_length=20, choices=Status.choices, default=Status.PENDING)
    review_note = models.TextField('Комментарий модератора', blank=True, default='')
    reviewed_at = models.DateTimeField('Рассмотрено', null=True, blank=True)
    created_at = models.DateTimeField('Создано', auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Заявка от заведения'
        verbose_name_plural = 'Заявки от заведений'

    def __str__(self):
        return f'{self.name} ({self.get_status_display()})'


class Offer(models.Model):
    """Текст оферты с датой редакции и указателем на актуальную редакцию."""

    class Kind(models.TextChoices):
        PUBLIC = 'PUBLIC', 'Публичная оферта'
        VENUE = 'VENUE', 'Оферта для заведений'

    kind = models.CharField('Вид', max_length=20, choices=Kind.choices)
    text = models.TextField('Текст оферты')
    edition_date = models.DateField('Дата редакции')
    is_current = models.BooleanField('Актуальная редакция', default=False)
    created_at = models.DateTimeField('Создано', auto_now_add=True)

    class Meta:
        ordering = ['kind', '-edition_date']
        verbose_name = 'Оферта'
        verbose_name_plural = 'Оферты'
        constraints = [
            models.UniqueConstraint(
                fields=['kind'],
                condition=models.Q(is_current=True),
                name='uniq_current_offer_per_kind',
            ),
        ]

    def __str__(self):
        return f'{self.get_kind_display()} ({self.edition_date})'

    @classmethod
    def current(cls, kind):
        return cls.objects.filter(kind=kind, is_current=True).first()
