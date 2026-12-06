from datetime import datetime, timezone
from sqlalchemy import create_engine, String, Integer, JSON, DateTime, Text, Numeric, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from common.config import settings


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)

class Base(DeclarativeBase):
    pass

engine = create_engine(settings.database_url, pool_pre_ping=True, **({'connect_args': {'check_same_thread': False}} if settings.database_url.startswith('sqlite') else {'pool_size': 2, 'max_overflow': 2, 'pool_recycle': 300}))
Session = sessionmaker(engine, expire_on_commit=False)

def db_session():
    with Session() as db:
        yield db

class Record:
    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), default='')
    status: Mapped[str] = mapped_column(String(32), default='')
    owner: Mapped[str] = mapped_column(String(128), default='', index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)
