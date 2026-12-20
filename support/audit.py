"""Бизнес-журнал (audit log) + техническое логирование ключевых событий.

Единая точка записи событий в модель `AuditLog` (БД) с дублированием в
технический лог `svidania.audit` (файл `logs/audit.log` + консоль). Это
обеспечивает достоверный учёт действий в системе: жизненный цикл встреч,
начисление/списание участий, блокировки, входы и обращения.

Запись в БД не должна ломать бизнес-операцию, поэтому при сбое записи
ошибка фиксируется в технический лог, а само событие не роняет вызывающий код.
"""
import logging

from .models import AuditLog

logger = logging.getLogger('svidania.audit')


def audit(action, entity='', entity_id='', actor_id='', details=None):
    """Записывает событие в бизнес-журнал и в технический лог.

    Аргументы:
        action    — имя действия (например, ``BOOKING_CONFIRMED``);
        entity    — тип сущности (``booking``, ``account``, ``ledger``…);
        entity_id — идентификатор сущности (строка);
        actor_id  — кто совершил действие (``account_id``, ``chat_id``, ``system``);
        details   — dict с дополнительными данными (старый/новый статус и т.п.).

    ``details`` сохраняется в JSONField: даты/время следует передавать как
    строки (``.isoformat()``), чтобы журнал читался в админке.
    """
    details = details or {}
    try:
        AuditLog.objects.create(
            actor_id=str(actor_id or ''),
            action=action,
            entity=entity,
            entity_id=str(entity_id or ''),
            details=details,
        )
    except Exception:  # noqa: BLE001 — журнал не должен ронять бизнес-операцию
        logger.exception('Не удалось записать AuditLog: %s %s:%s', action, entity, entity_id)
        return

    logger.info('%s %s:%s actor=%s %s', action, entity, entity_id, actor_id or '-', details or '')
