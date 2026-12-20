"""Учёт пакетов/участий/баланса (источник правды по балансу)."""
import uuid

from django.db import IntegrityError, transaction
from django.db.models import Sum

from accounts.models import Account
from support.audit import audit

from .models import LedgerEntry


def get_balance(account):
    agg = account.ledger.aggregate(parts=Sum('parts'), amount=Sum('amount_rub'))
    return {'parts': agg['parts'] or 0, 'amount_rub': agg['amount'] or 0}


def grant(account, parts, amount_rub=0, ref_type='', ref_id='', actor_id='system'):
    """Начисление пакета (организатор в MVP; позже — после оплаты)."""
    entry = LedgerEntry.objects.create(
        account=account,
        type='GRANT',
        parts=parts,
        amount_rub=amount_rub,
        ref_type=ref_type,
        ref_id=ref_id,
        idempotency_key=f'grant:{account.pk}:{uuid.uuid4().hex}',
    )
    audit(
        'LEDGER_GRANT',
        'account',
        account.pk,
        actor_id=actor_id,
        details={'parts': parts, 'amount_rub': amount_rub, 'ref_type': ref_type, 'ref_id': ref_id},
    )
    return entry


@transaction.atomic
def spend(account, parts, ref_type, ref_id, idempotency_key, actor_id='system'):
    """Списание участий. Идемпотентно по idempotency_key."""
    if LedgerEntry.objects.filter(idempotency_key=idempotency_key).exists():
        return None
    # Сериализуем списания по аккаунту, чтобы параллельные операции не уводили баланс в минус.
    Account.objects.select_for_update().get(pk=account.pk)
    if get_balance(account)['parts'] < parts:
        raise ValueError('Недостаточно участий')
    try:
        with transaction.atomic():
            entry = LedgerEntry.objects.create(
                account=account,
                type='SPEND',
                parts=-parts,
                amount_rub=0,
                ref_type=ref_type,
                ref_id=ref_id,
                idempotency_key=idempotency_key,
            )
    except IntegrityError:
        # Гонка: параллельное списание с тем же idempotency_key уже прошло.
        return None
    audit(
        'LEDGER_SPEND',
        'account',
        account.pk,
        actor_id=actor_id,
        details={'parts': parts, 'ref_type': ref_type, 'ref_id': ref_id},
    )
    return entry
