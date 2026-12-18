"""Captura cambios ORM después de commit, sin leer valores de negocio.

Se registra una vez sobre Session (también usada por AsyncSession). El evento
HTTP describe la operación; database.commit confirma los recursos persistidos.
No modifica, hace flush ni confirma transacciones de la aplicación.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import event
from sqlalchemy.orm import ORMExecuteState, Session

from app.audit import code, current, emit, identifier

_PENDING = "corestream_audit_changes"
_FLUSH = "corestream_audit_flush"


@event.listens_for(Session, "before_flush")
def capture_flush(session: Session, flush_context: Any, instances: Any) -> None:
    if current.get() is None:
        return
    pending = []
    for objects, operation in ((session.new, "create"), (session.dirty, "update"),
                               (session.deleted, "delete")):
        for obj in objects:
            if operation == "update" and not session.is_modified(obj, include_collections=True):
                continue
            pending.append((obj, operation))
    session.info[_FLUSH] = pending


@event.listens_for(Session, "after_flush_postexec")
def capture_ids(session: Session, flush_context: Any) -> None:
    for obj, operation in session.info.pop(_FLUSH, []):
        table = getattr(obj, "__tablename__", "unknown")
        transaction = session.get_nested_transaction() or session.get_transaction()
        session.info.setdefault(_PENDING, {}).setdefault(transaction, []).append({
            "type": code(table), "id": identifier(obj.__dict__.get("id")), "operation": operation,
        })


@event.listens_for(Session, "do_orm_execute", retval=True)
def capture_bulk(state: ORMExecuteState) -> Any:
    declared_type = state.execution_options.get("audit_resource_type")
    if current.get() is not None and (state.is_update or state.is_delete or state.is_insert or declared_type):
        result = state.invoke_statement()
        if getattr(result, "rowcount", None) == 0:
            return result
        table = declared_type or getattr(getattr(state.statement, "table", None), "name", "unknown")
        operation = (state.execution_options.get("audit_operation") if declared_type else
                     "bulk_update" if state.is_update else "bulk_delete" if state.is_delete else "bulk_insert")
        transaction = state.session.get_nested_transaction() or state.session.get_transaction()
        state.session.info.setdefault(_PENDING, {}).setdefault(transaction, []).append({
            "type": code(table), "id": None,
            "operation": code(operation), "affected_rows": getattr(result, "rowcount", None),
        })
        return result
    return None


@event.listens_for(Session, "after_commit")
def committed(session: Session) -> None:
    transaction = session.get_nested_transaction() or session.get_transaction()
    pending = session.info.get(_PENDING, {})
    changes = pending.pop(transaction, [])
    if transaction is not None and transaction.nested:
        pending.setdefault(transaction.parent, []).extend(changes)
        return  # Releasing a SAVEPOINT does not commit the enclosing transaction.
    session.info.pop(_PENDING, None)
    context = current.get()
    if changes and context:
        context.commits += 1
        batches = (len(changes) + 99) // 100
        for offset in range(0, len(changes), 100):
            emit("database.commit", "success", kind="mutation", persistence="committed",
                 changes=changes[offset:offset + 100], change_count=len(changes),
                 batch=offset // 100 + 1, batches=batches)


@event.listens_for(Session, "after_rollback")
def rolled_back(session: Session) -> None:
    transaction = session.get_nested_transaction() or session.get_transaction()
    session.info.get(_PENDING, {}).pop(transaction, None)
    session.info.pop(_FLUSH, None)


@event.listens_for(Session, "after_transaction_end")
def transaction_closed(session: Session, transaction: Any) -> None:
    if transaction.parent is None:
        session.info.pop(_PENDING, None)
        session.info.pop(_FLUSH, None)
