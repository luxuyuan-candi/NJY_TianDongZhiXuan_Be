"""Public, per-grade trace labels. Never serialize an admin sale here."""
import hmac
import re
from datetime import date, timedelta
from html import escape
from io import BytesIO
from pathlib import Path
from string import Template

import qrcode
from fastapi import APIRouter
from fastapi.responses import HTMLResponse, Response
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select

from common.api import digest
from common.config import settings
from common.db import Session
from services.models import Purchase, PurchaseBatch

router = APIRouter(prefix='/tiandong/api/purchases/trace')
PAGE = Template(Path(__file__).with_name('trace.html').read_text(encoding='utf8'))
HEADERS = {
    'Cache-Control': 'no-store',
    'X-Robots-Tag': 'noindex, nofollow',
    'Referrer-Policy': 'no-referrer',
    'X-Content-Type-Options': 'nosniff',
    'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",
}


def trace_tag(row):
    # Include the random parent UUID and the entire grade-specific number. Keep
    # this version stable for printed labels, including pre-existing batches.
    return digest(['purchase-trace-v1', row.purchase_id, row.batch_no])[:32]


def trace_url(row):
    return f'{settings.trace_base}/{row.batch_no}/{trace_tag(row)}'


def lookup(batch_no, tag):
    if not (re.fullmatch(r'TD[0-9]{8}-(?:[0-9A-F]{12}-|[0-9]{2,10}-S)[1-4]', batch_no)
            and re.fullmatch('[0-9a-f]{32}', tag)):
        return None, 404
    with Session() as db:
        pair = db.execute(select(PurchaseBatch, Purchase.status)
                          .join(Purchase, Purchase.id == PurchaseBatch.purchase_id)
                          .where(PurchaseBatch.batch_no == batch_no)).first()
        if not pair or not hmac.compare_digest(trace_tag(pair[0]), tag):
            return None, 404
        if pair[1] == '已撤回':
            return None, 410
        return pair[0], 200


def public_fields(row):
    source = row.source or {}
    region = source.get('region')
    area = '未记录'
    if (isinstance(region, list) and len(region) == 3
            and all(isinstance(part, str) and re.fullmatch(r'[\u3400-\u9fff·]{1,28}', part)
                    for part in region)):
        area = ' '.join(dict.fromkeys(region))
    try:
        supply = date.fromisoformat(source.get('supplyDate')).isoformat()
    except (ValueError, TypeError):
        supply = '未记录'
    category = source.get('category')
    return {
        'number': row.batch_no, 'grade': str(row.grade),
        'category': category if category in ('鲜天冬', '干天冬') else '天冬',
        'weight': format(row.weight * 2, '.2f'), 'area': area, 'supply': supply,
        'graded': (row.created_at + timedelta(hours=8)).date().isoformat(),
        'note': '该等级暂无实收重量' if not row.weight else '',
    }


@router.get('/{batch_no}/{tag}', response_class=HTMLResponse)
def trace_page(batch_no: str, tag: str):
    row, status = lookup(batch_no, tag)
    if not row:
        message = '该批次已撤回' if status == 410 else '未找到该批次，请核对二维码'
        return HTMLResponse(PAGE.substitute(content=f'<h1>{message}</h1>'), status, headers=HEADERS)
    fields = {k: escape(v) for k, v in public_fields(row).items()}
    return HTMLResponse(PAGE.substitute(content=DETAIL.substitute(fields)), headers=HEADERS)


DETAIL = Template("""
<section>
  <h1>$category <span>$grade 级</span></h1>
  <p>本级实收重量</p><strong>$weight <small>斤</small></strong>
  <aside>$note</aside>
</section>
<dl>
  <dt>批号</dt><dd class="number">$number</dd>
  <dt>产地</dt><dd>$area</dd>
  <dt>供货日期</dt><dd>$supply</dd>
  <dt>分级日期</dt><dd>$graded</dd>
</dl>
""")


@router.get('/{batch_no}/{tag}/qr.png', response_class=Response,
            responses={200: {'content': {'image/png': {}}}})
def trace_image(batch_no: str, tag: str):
    row, status = lookup(batch_no, tag)
    if not row:
        return Response(status_code=status, headers=HEADERS)
    qr = qrcode.QRCode(box_size=12, border=4, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(trace_url(row), optimize=0)
    code = qr.make_image().convert('L')
    # Keep the four-module quiet zone and print the number below it so saved
    # labels remain distinguishable outside the mini program.
    label = Image.new('L', (code.width, code.height + 56), 255)
    label.paste(code)
    ImageDraw.Draw(label).text((code.width / 2, code.height + 12), batch_no,
                               fill=0, font=ImageFont.load_default(size=30), anchor='mm')
    buffer = BytesIO()
    label.save(buffer, format='PNG')
    return Response(buffer.getvalue(), media_type='image/png', headers=HEADERS)
