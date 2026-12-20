from django.db import models


class Booking(models.Model):
    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Ожидает'
        PROPOSED = 'PROPOSED', 'Предложено время'
        CONFIRMED = 'CONFIRMED', 'Подтверждено'
        CANCELLED = 'CANCELLED', 'Отменено'
        COMPLETED = 'COMPLETED', 'Состоялось'
        NOT_HELD = 'NOT_HELD', 'Не состоялось'

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    venue = models.ForeignKey('core.Venue', on_delete=models.PROTECT, null=True, blank=True, related_name='bookings')
    slot_start = models.DateTimeField(null=True, blank=True)
    pending_slot_start = models.DateTimeField(null=True, blank=True)  # предложенное новое время (перенос)
    proposer = models.ForeignKey(
        'accounts.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='proposed_bookings'
    )
    reschedule_proposer = models.ForeignKey(
        'accounts.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+'
    )
    participant_a = models.ForeignKey('accounts.Account', on_delete=models.PROTECT, related_name='bookings_a')
    participant_b = models.ForeignKey('accounts.Account', on_delete=models.PROTECT, related_name='bookings_b')
    repeat_of = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='repeats')

    # Обоюдная отмена
    mutual_cancel_proposer = models.ForeignKey(
        'accounts.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+'
    )
    mutual_cancel_requested_at = models.DateTimeField(null=True, blank=True)

    # Опоздание («я опаздываю»)
    late_participant = models.ForeignKey(
        'accounts.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+'
    )
    late_at = models.DateTimeField(null=True, blank=True)

    # Отчёт о неявке пары (кто сообщил) и подтверждённый заведением неявившийся
    no_show_reported_by = models.ForeignKey(
        'accounts.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+'
    )
    no_show_reported_at = models.DateTimeField(null=True, blank=True)
    no_show_participant = models.ForeignKey(
        'accounts.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+'
    )

    # Как завершилась встреча: AUTO_HELD | NO_SHOW_SOLO | NO_SHOW_BOTH | CANCEL | MUTUAL_CANCEL
    closed_reason = models.CharField(max_length=30, blank=True, default='')

    confirmed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['participant_a'],
                condition=models.Q(status__in=['PENDING', 'PROPOSED', 'CONFIRMED']),
                name='uniq_active_booking_as_a',
            ),
            models.UniqueConstraint(
                fields=['participant_b'],
                condition=models.Q(status__in=['PENDING', 'PROPOSED', 'CONFIRMED']),
                name='uniq_active_booking_as_b',
            ),
        ]

    def __str__(self):
        return f'Booking {self.pk} ({self.status})'

    def other_participant(self, account):
        return self.participant_b if self.participant_a_id == account.pk else self.participant_a


class SlotOccupancy(models.Model):
    venue = models.ForeignKey('core.Venue', on_delete=models.CASCADE, related_name='occupancies')
    start_at = models.DateTimeField()
    seq = models.PositiveIntegerField()  # 1..tables_count
    booking = models.OneToOneField(Booking, on_delete=models.CASCADE, related_name='occupancy')

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['venue', 'start_at', 'seq'], name='uniq_venue_slot_seq'),
        ]
        indexes = [models.Index(fields=['venue', 'start_at'])]


class MeetingOutcome(models.Model):
    booking = models.OneToOneField(Booking, on_delete=models.CASCADE, related_name='outcome')
    outcome = models.CharField(max_length=30)  # HELD | NOT_HELD
    reason = models.CharField(max_length=30, blank=True, default='')  # AUTO_HELD | NO_SHOW_SOLO | NO_SHOW_BOTH
    completed_at = models.DateTimeField()

    def __str__(self):
        return f'{self.booking_id}: {self.outcome}'


class Rating(models.Model):
    """Оценка свидания участником (не влияет на исход встречи)."""

    class Value(models.TextChoices):
        LIKED = 'LIKED', 'Понравилось'
        DISLIKED = 'DISLIKED', 'Не понравилось'
        UNRATED = 'UNRATED', 'Не оценивать'

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name='ratings')
    participant = models.ForeignKey('accounts.Account', on_delete=models.CASCADE, related_name='ratings')
    value = models.CharField(max_length=20, choices=Value.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['booking', 'participant'], name='uniq_rating_per_participant'),
        ]


class CocktailIssue(models.Model):
    """Выданный бесплатный коктейль (источник правды по учёту коктейлей)."""

    class Source(models.TextChoices):
        HELD = 'HELD', 'Обоюдная явка'
        SOLO = 'SOLO', 'Неявка одного участника'

    venue = models.ForeignKey('core.Venue', on_delete=models.CASCADE, related_name='cocktail_issues')
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name='cocktail_issues')
    participant = models.ForeignKey('accounts.Account', on_delete=models.CASCADE, related_name='cocktail_issues')
    source = models.CharField(max_length=20, choices=Source.choices)
    created_by = models.CharField(max_length=64, blank=True, default='')  # actor_id
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['booking', 'participant'], name='uniq_cocktail_per_booking_participant'),
        ]

    def __str__(self):
        return f'{self.booking_id}: {self.participant_id} ({self.source})'


class Blocking(models.Model):
    account = models.ForeignKey('accounts.Account', on_delete=models.CASCADE, related_name='blockings')
    until = models.DateTimeField()
    reason = models.CharField(max_length=200)
    active = models.BooleanField(default=True)
    revoked_by = models.CharField(max_length=200, blank=True, default='')
    revoked_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f'{self.account_id} до {self.until}'


class MatchQueue(models.Model):
    account = models.OneToOneField('accounts.Account', on_delete=models.CASCADE, related_name='match_queue')
    created_at = models.DateTimeField(auto_now_add=True)
