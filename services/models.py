from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import String, Integer, JSON, DateTime, Numeric, Text, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column
from common.db import Base, Record, now

class User(Base):
    __tablename__ = 'users'
    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), default='')
    phone: Mapped[str] = mapped_column(String(32), default='')
    avatar: Mapped[str] = mapped_column(Text, default='')
    role: Mapped[str] = mapped_column(String(20), default='普通用户')
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class RoleGuard(Base):
    __tablename__='user_role_guard'
    id: Mapped[int] = mapped_column(Integer,primary_key=True)
    version: Mapped[int] = mapped_column(Integer,default=1)

class RoleEvent(Base):
    __tablename__='user_role_changes'
    id: Mapped[str]=mapped_column(String(64),primary_key=True)
    actor: Mapped[str]=mapped_column(String(128))
    target: Mapped[str]=mapped_column(String(128))
    before_role: Mapped[str]=mapped_column(String(20))
    after_role: Mapped[str]=mapped_column(String(20))
    created_at: Mapped[datetime]=mapped_column(DateTime,default=now)

class Category(Record,Base):
    __tablename__='product_categories'
    __table_args__=(UniqueConstraint('name'),)
class Product(Record,Base):
    __tablename__='products'
class ProductOrder(Base):
    __tablename__ = 'product_orders'
    __table_args__ = (Index('ix_orders_owner_created', 'owner', 'created_at'),)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner: Mapped[str] = mapped_column(String(128))
    body_hash: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class Spec(Base):
    __tablename__='product_specs'
    __table_args__=(UniqueConstraint('product_id','name'),)
    id: Mapped[str]=mapped_column(String(64),primary_key=True)
    product_id: Mapped[str]=mapped_column(String(128),index=True)
    name: Mapped[str]=mapped_column(String(100))
    price: Mapped[float]=mapped_column(Numeric(14,2))
    minimum: Mapped[float]=mapped_column(Numeric(14,2))
    stock: Mapped[float]=mapped_column(Numeric(14,2))
class Purchase(Record,Base):
    __tablename__='purchase_intents'
class PurchaseSequence(Base):
    __tablename__ = 'purchase_daily_sequences'
    day: Mapped[date] = mapped_column(primary_key=True)
    serial: Mapped[int] = mapped_column(Integer)


class DailyPrice(Base):
    __tablename__ = 'purchase_daily_prices'
    day: Mapped[date] = mapped_column(primary_key=True)
    prices: Mapped[list] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer)
    actor: Mapped[str] = mapped_column(String(128))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class PurchaseBatch(Base):
    __tablename__ = 'purchase_grade_batches'
    __table_args__ = (UniqueConstraint('purchase_id', 'grade'),)
    batch_no: Mapped[str] = mapped_column(String(32), primary_key=True)
    purchase_id: Mapped[str] = mapped_column(String(128))
    grade: Mapped[int] = mapped_column(Integer)
    weight: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    price: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    source: Mapped[dict] = mapped_column(JSON)
    actor: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class PurchaseEvent(Base):
    __tablename__='purchase_status_events'
    id: Mapped[str]=mapped_column(String(64),primary_key=True)
    purchase_id: Mapped[str]=mapped_column(String(128),index=True)
    actor: Mapped[str]=mapped_column(String(128))
    previous: Mapped[str]=mapped_column(String(32))
    status: Mapped[str]=mapped_column(String(32))
    created_at: Mapped[datetime]=mapped_column(DateTime,default=now)
class Land(Record,Base):
    __tablename__='lands'
class Article(Record,Base):
    __tablename__='articles'
class Expert(Record,Base):
    __tablename__='experts'
class CustomerService(Record,Base):
    __tablename__='customer_service_settings'
class File(Base):
    __tablename__='files'
    id: Mapped[str]=mapped_column(String(64),primary_key=True)
    owner: Mapped[str]=mapped_column(String(128),index=True)
    object_key: Mapped[str]=mapped_column(String(512),unique=True)
    mime: Mapped[str]=mapped_column(String(64))
    size: Mapped[int]=mapped_column(Integer)
    width: Mapped[int]=mapped_column(Integer)
    height: Mapped[int]=mapped_column(Integer)
    created_at: Mapped[datetime]=mapped_column(DateTime,default=now)
class FileReference(Base):
    __tablename__='file_references'
    __table_args__=(UniqueConstraint('file_id','service','record_id','slot'),)
    id: Mapped[str]=mapped_column(String(64),primary_key=True)
    file_id: Mapped[str]=mapped_column(String(64),index=True)
    service: Mapped[str]=mapped_column(String(40))
    record_id: Mapped[str]=mapped_column(String(128))
    slot: Mapped[str]=mapped_column(String(40))
class Diagnosis(Record,Base):
    __tablename__='diagnosis_tasks'
    __table_args__=(UniqueConstraint('owner','scope','idem_key'),Index('ix_diag_state_lease','status','lease_until'))
    scope: Mapped[str]=mapped_column(String(180))
    idem_key: Mapped[str]=mapped_column(String(100))
    body_hash: Mapped[str]=mapped_column(String(64))
    attempts: Mapped[int]=mapped_column(Integer,default=0)
    lease_until: Mapped[datetime|None]=mapped_column(DateTime,nullable=True)
    next_retry_at: Mapped[datetime|None]=mapped_column(DateTime,nullable=True)
    deleted_at: Mapped[datetime|None]=mapped_column(DateTime,nullable=True)
class Outbox(Base):
    __tablename__='diagnosis_outbox'
    id: Mapped[str]=mapped_column(String(64),primary_key=True)
    task_id: Mapped[str]=mapped_column(String(128),index=True)
    available_at: Mapped[datetime]=mapped_column(DateTime,index=True)
    sent_at: Mapped[datetime|None]=mapped_column(DateTime,nullable=True)
    lease_until: Mapped[datetime|None]=mapped_column(DateTime,nullable=True)
class Attempt(Base):
    __tablename__='diagnosis_attempts'
    id: Mapped[str]=mapped_column(String(64),primary_key=True)
    task_id: Mapped[str]=mapped_column(String(128),index=True)
    number: Mapped[int]=mapped_column(Integer)
    detail: Mapped[dict]=mapped_column(JSON,default=dict)
    created_at: Mapped[datetime]=mapped_column(DateTime,default=now)
class Idempotency(Base):
    __tablename__='purchase_idempotency'
    __table_args__=(UniqueConstraint('owner','idem_key'),)
    id: Mapped[str]=mapped_column(String(64),primary_key=True)
    owner: Mapped[str]=mapped_column(String(128))
    idem_key: Mapped[str]=mapped_column(String(100))
    body_hash: Mapped[str]=mapped_column(String(64))
    record_id: Mapped[str]=mapped_column(String(128))
