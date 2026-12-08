from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import DATABASE_URL

from .models import Base

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def init_db(drop: bool = False) -> None:
    if drop:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with engine.begin() as c:  # ponytail: one hand-rolled migration; use Alembic once there is a second
        for table, col, typ in (("party", "aliases", "JSON"), ("ca", "password_hash", "VARCHAR(200)")):
            if col not in {x["name"] for x in inspect(c).get_columns(table)}:
                c.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {typ}"))


def get_db():
    with SessionLocal() as s:
        yield s


__all__ = ["engine", "SessionLocal", "Session", "init_db", "get_db"]
