import re
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from fastapi import Request
from sqlalchemy import select

from common.api import actor, digest, require, result
from common.db import Session, now
from services.models import Purchase, PurchaseBatch
from services.purchase.trace import trace_url
from services.purchase.daily import next_prefix


def filter_purchases(stmt, keyword, supply_date, status):
    p = Purchase.payload
    if status:
        require(status in ('待联系', '洽谈中', '已完成', '已撤回'), '收购状态无效')
        stmt = stmt.where(Purchase.status == status)
    if supply_date:
        try:
            valid = date.fromisoformat(supply_date).isoformat() == supply_date
        except ValueError:
            valid = False
        require(valid, '请选择有效的供货日期')
        stmt = stmt.where(p['supplyDate'].as_string() == supply_date)
    q = keyword.strip()
    if not q:
        return stmt
    region = p['region']
    location = (region[0].as_string() + region[1].as_string()
                + region[2].as_string() + p['address'].as_string())
    batch = select(PurchaseBatch.purchase_id).where(
        PurchaseBatch.batch_no.contains(q.upper(), autoescape=True))
    return stmt.where(Purchase.name.contains(q, autoescape=True)
                      | location.contains(q, autoescape=True)
                      | p['supplyDate'].as_string().contains(q, autoescape=True)
                      | Purchase.id.in_(batch))


SOURCE_FIELDS = ('name', 'region', 'address', 'supplyDate', 'category')


def recorder_snapshot(user):
    # Keep a stable account reference without copying the OpenID into the source snapshot.
    ref = digest(['purchase-recorder', user['id']])
    name = (user.get('name') or '').strip() or f"{user['role']} · {ref[:8].upper()}"
    return {'enteredBy': name, 'enteredByRef': ref}


def attach_batches(db, items):
    if not items:
        return
    lookup = {item['id']: item for item in items}
    for item in items:
        item['grades'] = []
    query = select(PurchaseBatch).where(PurchaseBatch.purchase_id.in_(lookup.keys()))
    for row in db.scalars(query.order_by(PurchaseBatch.grade)):
        item = lookup[row.purchase_id]
        if not item['grades']:
            item['batchSource'] = {key: row.source.get(key) for key in SOURCE_FIELDS}
            # Older rows only have the last editor. Never attribute them to that editor.
            item['enteredBy'] = row.source.get('enteredBy')
        item['grades'].append({
            **grade_values(row), 'batchNo': row.batch_no, 'qrUrl': trace_url(row) + '/qr.png'
        })


def grade_values(row):
    amount = (row.weight * row.price).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return {'grade': row.grade, 'weight': format(row.weight, '.2f'),
            'price': format(row.price, '.2f'), 'amount': format(amount, '.2f')}


def owner_grades(db, sale_id):
    query = select(PurchaseBatch).where(PurchaseBatch.purchase_id == sale_id)
    return [grade_values(row) for row in db.scalars(query.order_by(PurchaseBatch.grade))]


def parse_grades(rows):
    require(isinstance(rows, list) and len(rows) == 4, '请提交 1 至 4 级分级结果')
    values = {}
    for row in rows:
        require(isinstance(row, dict) and set(row) == {'grade', 'weight', 'price'}, '分级字段无效')
        grade = row['grade']
        require(type(grade) is int and 1 <= grade <= 4 and grade not in values, '等级重复或无效')
        weight, price = str(row['weight']), str(row['price'])
        require(all(re.fullmatch(r'[0-9]{1,6}(\.[0-9]{1,2})?', v) for v in (weight, price)),
                '重量和单价须为非负数，最多六位整数、两位小数')
        weight, price = Decimal(weight), Decimal(price)
        require(not weight or price > 0, f'{grade} 级有重量，请填写正数单价')
        values[grade] = (weight, price)
    require(any(w for w, _ in values.values()), '请至少填写一个等级的实际重量')
    return values


async def save_grades(id: str, request: Request, body: dict):
    user = await actor(request, 'admin')
    require(set(body) <= {'version', 'grades'}, '仅可提交版本和分级明细，录入人由系统自动记录')
    values = parse_grades(body.get('grades'))
    with Session.begin() as db:
        sale = db.scalar(select(Purchase).where(Purchase.id == id).with_for_update())
        require(sale is not None, '出售信息不存在', 404, 'NOT_FOUND')
        require(sale.status != '已撤回', '已撤回记录不可分级', 409, 'STATE_CONFLICT')
        require(type(body.get('version')) is int and body['version'] == sale.version,
                '资料已更新，请重新加载', 409, 'VERSION_CONFLICT')
        existing = {r.grade: r for r in db.scalars(
            select(PurchaseBatch).where(PurchaseBatch.purchase_id == id))}
        stamp = now()
        require(not existing or len(existing) == 4, '分级记录不完整，请核对批号', 409, 'STATE_CONFLICT')
        prefix = None if existing else next_prefix(db, stamp)
        if existing:
            source = next(iter(existing.values())).source
        else:
            source = {key: sale.payload.get(key) for key in SOURCE_FIELDS}
            source.update(name=sale.name, **recorder_snapshot(user))
        for grade, (weight, price) in values.items():
            row = existing.get(grade)
            if row is None:
                row = PurchaseBatch(purchase_id=id, grade=grade, batch_no=f'{prefix}-S{grade}',
                                    source=source, created_at=stamp)
                db.add(row)
            row.weight, row.price = weight, price
            row.actor, row.updated_at = user['id'], stamp
        sale.version += 1
        sale.updated_at = stamp
        db.flush()
        response = {'id': id, 'version': sale.version, 'updatedAt': stamp.isoformat()+'Z'}
        attach_batches(db, [response])
        return result(response)
