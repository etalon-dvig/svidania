from django.db import models


class Appeal(models.Model):
    class Type(models.TextChoices):
        RESTRICTION = 'RESTRICTION', 'Оспаривание ограничения'
        REFUND = 'REFUND', 'Возврат'
        CONTACT = 'CONTACT', 'Связь с организатором'

    class Status(models.TextChoices):
        OPEN = 'OPEN', 'Открыто'
        RESOLVED = 'RESOLVED', 'Решено'

    account = models.ForeignKey('accounts.Account', on_delete=models.CASCADE, related_name='appeals')
    type = models.CharField(max_length=20, choices=Type.choices)
    booking = models.ForeignKey(
        'meetings.Booking', on_delete=models.SET_NULL, null=True, blank=True, related_name='appeals'
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    message = models.TextField(blank=True, default='')
    decision = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.type} ({self.status})'


class ThreatSignal(models.Model):
    account = models.ForeignKey('accounts.Account', on_delete=models.CASCADE, related_name='threats')
    booking = models.ForeignKey('meetings.Booking', on_delete=models.CASCADE, related_name='threats')
    case_number = models.CharField(max_length=40, unique=True)
    status = models.CharField(max_length=20, default='OPEN')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.case_number


class NotificationEvent(models.Model):
    type = models.CharField(max_length=40)
    channel = models.CharField(max_length=20)  # IN_APP | EMAIL | TELEGRAM
    recipient_type = models.CharField(max_length=20)
    recipient_id = models.CharField(max_length=64)
    payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=20, default='PENDING')
    attempts = models.PositiveIntegerField(default=0)
    idempotency_key = models.CharField(max_length=200, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)


class AuditLog(models.Model):
    actor_id = models.CharField(max_length=64, blank=True, default='')
    action = models.CharField(max_length=100)
    entity = models.CharField(max_length=40)
    entity_id = models.CharField(max_length=64, blank=True, default='')
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
