from alembic import op
from services.models import PurchaseSequence, DailyPrice

revision = '0004'
down_revision = '0003'


def upgrade():
    for model in (PurchaseSequence, DailyPrice):
        model.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError('禁止自动删除每日价格和收购单号计数')
