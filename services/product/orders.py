from decimal import Decimal, ROUND_HALF_UP
from fastapi import APIRouter, Request, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from common.api import actor, decimal_value, digest, require, result
from common.db import Session
from services.models import Product, ProductOrder, Spec

router = APIRouter(prefix='/tiandong/api/orders')


def present(order):
    return {**order.snapshot, 'id': order.id, 'createdAt': order.created_at.isoformat(timespec='milliseconds') + 'Z'}


def replay(order, fingerprint):
    require(order.body_hash == fingerprint, '提交内容已变化，请重新确认', 409, 'IDEMPOTENCY_CONFLICT')
    return result(present(order))


def snapshot(db, rows):
    lines, seen = [], set()
    total = Decimal('0')
    for row in rows:
        require(isinstance(row, dict), '订单明细无效')
        pid, sid = row.get('productId'), row.get('specId')
        require(all(isinstance(i, str) and 0 < len(i) <= 128 for i in (pid, sid)), '商品或规格编号无效')
        quantity = Decimal(decimal_value(row.get('quantity'), '数量'))
        product, spec = db.get(Product, pid), db.get(Spec, sid)
        require(product and product.status == '上架' and spec and spec.product_id == product.id,
                '商品或规格已失效，请刷新购物车', 409, 'CART_CHANGED')
        require(spec.id not in seen, '请合并相同规格')
        seen.add(spec.id)
        require(spec.minimum <= quantity <= spec.stock, '起订量或库存已变化，请调整数量', 409, 'CART_CHANGED')
        require(decimal_value(row.get('price'), '价格', True) == format(spec.price, '.2f'),
                '商品价格已变化，请重新确认', 409, 'CART_CHANGED')
        amount = (spec.price * quantity).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        total += amount
        lines.append(dict(productId=product.id, specId=spec.id, name=product.name,
                          specName=spec.name, quantity=str(quantity), price=format(spec.price, '.2f'),
                          amount=str(amount)))
    return dict(items=lines, total=format(total, '.2f'), status='已提交')


@router.post('')
async def submit(request: Request, body: dict):
    owner = (await actor(request))['id']
    key = request.headers.get('idempotency-key', '').strip()
    require(0 < len(key) <= 100, '缺少有效提交编号', 400, 'IDEMPOTENCY_REQUIRED')
    rows = body.get('items')
    require(isinstance(rows, list) and 1 <= len(rows) <= 100, '请选择 1 至 100 项商品')
    order_id, fingerprint = digest([owner, key])[:24].upper(), digest(rows)
    with Session() as db:
        existing = db.get(ProductOrder, order_id)
        if existing:
            return replay(existing, fingerprint)
        order = ProductOrder(id=order_id, owner=owner, body_hash=fingerprint, snapshot=snapshot(db, rows))
        db.add(order)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = db.get(ProductOrder, order_id)
            if not existing:
                raise
            return replay(existing, fingerprint)
        return result(present(order))


@router.get('')
async def history(request: Request, page: int = Query(1, ge=1), pageSize: int = Query(10, ge=1, le=50)):
    owner = (await actor(request))['id']
    with Session() as db:
        stmt = (select(ProductOrder).where(ProductOrder.owner == owner)
                .order_by(ProductOrder.created_at.desc(), ProductOrder.id.desc())
                .offset((page - 1) * pageSize).limit(pageSize + 1))
        orders = db.scalars(stmt).all()
        return result(dict(items=[present(o) for o in orders[:pageSize]], hasMore=len(orders) > pageSize))
