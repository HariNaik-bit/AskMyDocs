from collections.abc import Iterator

from fastapi import HTTPException, Request
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.exc import ArgumentError, SQLAlchemyError


def postgres_url(value: str):
    if value.startswith("postgres://"):
        value = "postgresql://" + value.removeprefix("postgres://")
    try:
        url = make_url(value)
    except (ArgumentError, ValueError):
        raise ValueError("DATABASE_URL is not a valid PostgreSQL connection URL.") from None
    if url.drivername not in {"postgresql", "postgresql+psycopg"}:
        raise ValueError("DATABASE_URL must be a PostgreSQL URL using psycopg.")
    return url.set(drivername="postgresql+psycopg")


def session_factory(value: str):
    engine = create_engine(postgres_url(value), pool_pre_ping=True, hide_parameters=True,
                           pool_size=5, max_overflow=2, pool_timeout=5, pool_recycle=300,
                           connect_args={"connect_timeout": 5})
    return sessionmaker(engine, expire_on_commit=False)


def get_db(request: Request) -> Iterator[Session]:
    factory = request.app.state.db
    if factory is None:
        raise HTTPException(503, "Configure DATABASE_URL and run the database migrations.")
    with factory() as session:
        try:
            yield session
        except SQLAlchemyError:
            session.rollback()
            raise HTTPException(503, "The database is temporarily unavailable.") from None
