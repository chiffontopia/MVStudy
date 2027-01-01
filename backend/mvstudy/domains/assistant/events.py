"""E1 只补发已完成工具的最少元数据，绝不重放工具本身。"""

import logging
from datetime import datetime, timezone
from time import monotonic
from uuid import uuid4

from sqlalchemy import Text, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Mapped, Session, mapped_column

from mvstudy.db import Base
from mvstudy.domains.analytics import record_event

log = logging.getLogger(__name__)


class PendingToolEvent(Base):
    __tablename__ = "pending_tool_events"

    event_id: Mapped[str] = mapped_column(Text, primary_key=True)
    payload: Mapped[dict] = mapped_column(JSONB)


def stage_event(session: Session, tool: str, actor: dict, params: dict, result: dict | None) -> None:
    event = {
        "event_id": f"tool.finished:{uuid4().hex}", "type": "tool.finished",
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "user_id": actor["user_id"], "tool": tool,
        "status": "succeeded" if result is not None else "failed",
        "run_id": result.get("run_id") if result is not None else None,
    }
    if result is not None and tool == "run_algorithm":
        event.update({key: params.get(key) for key in ("case_id", "version", "class_id")})
    session.add(PendingToolEvent(event_id=event["event_id"], payload=event))


def failure_kind(error: Exception) -> str:
    # SQL 异常正文可能含连接信息和完整查询参数。
    code = getattr(error.orig, "sqlstate", None) if isinstance(error, DBAPIError) else None
    return type(error).__name__ + (f"/{code}" if code else "")


def limit_wait(session: Session, deadline: float) -> None:
    remaining_ms = max(1, int((deadline - monotonic()) * 1000))
    session.execute(text("SELECT set_config('statement_timeout', :ms, true)"), {"ms": str(remaining_ms)})


def deliver_pending(session: Session, deadline: float) -> None:
    deadline = min(deadline, monotonic() + 1)
    if monotonic() >= deadline:
        return
    pending = select(PendingToolEvent).limit(100).with_for_update(skip_locked=True)
    with session.begin():
        limit_wait(session, deadline)
        for row in session.scalars(pending):
            if monotonic() >= deadline:
                break
            try:
                limit_wait(session, deadline)
                with session.begin_nested():
                    record_event(row.payload, session)
                    session.delete(row)
            except Exception as error:
                log.warning("工具事件待补发：%s (%s)", row.event_id, failure_kind(error))
                if isinstance(error, OperationalError):
                    break


def publish_pending(factory, deadline):
    try:
        with factory() as session:
            deliver_pending(session, deadline)
    except Exception as error:
        log.warning("工具事件待补发 (%s)", failure_kind(error))
