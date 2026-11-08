"""Only an owner/day counter; separate transaction before inference."""
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.domain.errors import PersistenceUnavailable
from app.infrastructure.persistence.models import ChatUsageRow


class SqlChatUsageRepository:
    def __init__(self, sessions: Any):
        self.sessions = sessions

    def increment_and_get(self, user_id: UUID, usage_date: date) -> int:
        if self.sessions is None:
            raise PersistenceUnavailable
        statement = insert(ChatUsageRow).values(user_id=user_id, usage_date=usage_date, count=1)
        upsert = statement.on_conflict_do_update(
            index_elements=[ChatUsageRow.user_id, ChatUsageRow.usage_date],
            set_={'count': ChatUsageRow.count + 1}).returning(ChatUsageRow.count)
        try:
            with self.sessions.begin() as session:
                return int(session.execute(upsert).scalar_one())
        except SQLAlchemyError:
            raise PersistenceUnavailable from None
