from django.db import models


class Account(models.Model):
    class Role(models.TextChoices):
        PARTICIPANT = 'PARTICIPANT', 'Участник'
        ORGANIZER = 'ORGANIZER', 'Организатор'
        VENUE_REP = 'VENUE_REP', 'Представитель заведения'

    email = models.EmailField()
    password = models.CharField(max_length=128, default='')  # хеш пароля
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.PARTICIPANT)
    phone = models.CharField(max_length=20, blank=True, default='')
    telegram_username = models.CharField(max_length=64, blank=True, default='')
    telegram_chat_id = models.BigIntegerField(null=True, blank=True)  # chat_id Telegram (для заведений)
    contacts_consent_at = models.DateTimeField(null=True, blank=True)
    failed_logins = models.PositiveIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # Одна почта — один аккаунт каждого типа (участник/организатор/заведение).
        constraints = [
            models.UniqueConstraint(fields=['email', 'role'], name='uniq_account_email_role'),
        ]

    def __str__(self):
        return self.email


class Profile(models.Model):
    class Gender(models.TextChoices):
        MALE = 'MALE', 'Мужской'
        FEMALE = 'FEMALE', 'Женский'

    account = models.OneToOneField(Account, on_delete=models.CASCADE, related_name='profile')
    name = models.CharField(max_length=100)
    age = models.PositiveIntegerField()
    gender = models.CharField(max_length=10, choices=Gender.choices)
    city = models.ForeignKey('core.City', on_delete=models.PROTECT, related_name='profiles')
    age_from = models.PositiveIntegerField()
    age_to = models.PositiveIntegerField()
    is_adult = models.BooleanField(default=False)
    consent_at = models.DateTimeField(null=True, blank=True)
    offer_version = models.CharField(max_length=20, blank=True, default='')
    offer_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.name


class OtpCode(models.Model):
    email = models.EmailField(db_index=True)
    code_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    attempts = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.email} ({self.created_at:%H:%M})'
