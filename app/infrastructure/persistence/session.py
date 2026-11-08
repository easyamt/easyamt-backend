"""Synchronous PostgreSQL connections; credentials and driver errors stay private."""
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from app.domain.errors import PersistenceUnavailable
from app.infrastructure.persistence.repositories import SqlDocumentRepository

class Database:
    def __init__(self, database_url: str):
        self.engine = None
        self.sessions = None
        if not database_url:
            return
        try:
            url = make_url(database_url)
            if url.drivername != "postgresql+psycopg":
                return
            self.engine = create_engine(
                url, pool_pre_ping=True, pool_size=2, max_overflow=0,
                pool_timeout=5, hide_parameters=True,
                connect_args={"connect_timeout": 5, "options": "-c statement_timeout=5000"},
            )
            self.sessions = sessionmaker(bind=self.engine, expire_on_commit=False)
        except (SQLAlchemyError, ValueError):
            self.engine = None

    def is_ready(self) -> bool:
        if self.engine is None:
            return False
        try:
            with self.engine.connect() as connection:
                return connection.execute(text("SELECT 1")).scalar_one() == 1
        except SQLAlchemyError:
            return False

    def close(self) -> None:
        if self.engine is not None:
            self.engine.dispose()

    def email_exists(self, email: str) -> bool:
        """Read only the existence flag; never fetch passwords or user records."""
        if self.engine is None:
            raise PersistenceUnavailable
        try:
            with self.engine.connect() as connection:
                return bool(connection.execute(text(
                    "SELECT EXISTS (SELECT 1 FROM auth.users WHERE lower(email) = lower(:email))"
                ), {"email": email}).scalar_one())
        except SQLAlchemyError:
            raise PersistenceUnavailable from None

    @contextmanager
    def documents(self):
        """Commit before the route returns; rollback on any failed operation."""
        if self.sessions is None:
            raise PersistenceUnavailable
        try:
            with self.sessions() as session:
                with session.begin():
                    yield SqlDocumentRepository(session)
        except SQLAlchemyError:
            raise PersistenceUnavailable from None
