"""Rows that are kept but no longer shown: removed by a moderator, or deleted
by their author and waiting to be erased."""

from typing import Any

from sqlalchemy import and_, event
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria

INCLUDE_REMOVED = "include_removed"


def hide_when_set(model: Any, *columns: Any) -> None:
    """Make rows of `model` with any of `columns` set invisible to every query.

    In one place, so a new query can't forget it. The row stays, with its
    likes and replies, so it can come back whole. Code that must see hidden
    rows says so: .execution_options(include_removed=True).

    Following a relationship on an object already loaded is the exception:
    SQLAlchemy can't filter that, so the code doing it has to check.
    """
    visible = and_(*(column.is_(None) for column in columns))

    @event.listens_for(Session, "do_orm_execute")
    def _hide(state: ORMExecuteState) -> None:
        if (
            state.is_select
            and not state.is_column_load
            and not state.is_relationship_load
            and not state.execution_options.get(INCLUDE_REMOVED, False)
        ):
            state.statement = state.statement.options(
                with_loader_criteria(model, visible, include_aliases=True)
            )
