from datetime import date, timedelta
from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from fastapi import APIRouter, Request

from common.api import actor, decimal_value, require, result
from common.db import Session, now
from services.models import DailyPrice, PurchaseSequence

router = APIRouter(prefix='/tiandong/api')


def local_day(stamp):
    return (stamp + timedelta(hours=8)).date()


def next_prefix(db, stamp):
    # The upsert holds the day's row lock until the entire grading transaction commits.
    day = local_day(stamp)
    values = dict(day=day, serial=1)
    if db.get_bind().dialect.name == 'mysql':
        stmt = mysql_insert(PurchaseSequence).values(**values).on_duplicate_key_update(
            serial=PurchaseSequence.serial + 1)
    else:
        stmt = sqlite_insert(PurchaseSequence).values(**values).on_conflict_do_update(
            index_elements=['day'], set_={'serial': PurchaseSequence.serial + 1})
    db.execute(stmt)
    serial = db.scalar(select(PurchaseSequence.serial).where(PurchaseSequence.day == day).with_for_update())
    return f'TD{day:%Y%m%d}-{serial:02d}'


def parse_day(value):
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        parsed = None
    require(parsed is not None and parsed.isoformat() == value and parsed.year >= 1000,
            '请使用有效日期 YYYY-MM-DD')
    return parsed


def quote(day, record):
    return result({'date': day.isoformat(), 'version': record.version if record else 0,
                   'prices': record.prices if record else []})


@router.get('/purchases/prices/today')
def today():
    day = local_day(now())
    with Session() as db:
        return quote(day, db.get(DailyPrice, day))


@router.get('/admin/purchases/prices/{day}')
async def view_prices(day: str, request: Request):
    await actor(request, 'admin')
    day = parse_day(day)
    with Session() as db:
        return quote(day, db.get(DailyPrice, day))


@router.put('/admin/purchases/prices/{day}')
async def save_prices(day: str, request: Request, body: dict):
    user = await actor(request, 'admin')
    day = parse_day(day)
    version, prices = body.get('version'), body.get('prices')
    require(type(version) is int and version >= 0, '请提供价格版本')
    require(isinstance(prices, list) and len(prices) == 4, '请完整填写四个等级的价格')
    values = [decimal_value(v, f'{i} 级价格') for i, v in enumerate(prices, 1)]
    require(all(len(v) <= 9 for v in values), '价格不能超过 999999.99 元')
    with Session.begin() as db:
        row = db.scalar(select(DailyPrice).where(DailyPrice.day == day).with_for_update())
        require(version == (row.version if row else 0), '价格已变更，请重新加载', 409, 'VERSION_CONFLICT')
        if not row:
            row = DailyPrice(day=day)
            db.add(row)
        row.prices, row.version = values, version + 1
        row.actor, row.updated_at = user['id'], now()
        db.flush()
        return quote(day, row)
