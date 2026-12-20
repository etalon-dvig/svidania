from django.db import models


class LedgerEntry(models.Model):
    class Type(models.TextChoices):
        GRANT = 'GRANT', 'Начисление'
        PURCHASE = 'PURCHASE', 'Покупка'
        SPEND = 'SPEND', 'Списание'
        REFUND = 'REFUND', 'Возврат'
        ADJUST = 'ADJUST', 'Корректировка'

    account = models.ForeignKey('accounts.Account', on_delete=models.CASCADE, related_name='ledger')
    type = models.CharField(max_length=20, choices=Type.choices)
    amount_rub = models.IntegerField(default=0)
    parts = models.IntegerField(default=0)
    ref_type = models.CharField(max_length=40, blank=True, default='')
    ref_id = models.CharField(max_length=64, blank=True, default='')
    idempotency_key = models.CharField(max_length=200, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.account_id}: {self.type} {self.parts}'

    class Meta:
        verbose_name_plural = 'ledger entries'
