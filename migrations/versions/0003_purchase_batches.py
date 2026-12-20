from alembic import op
from services.models import PurchaseBatch

revision = '0003'
down_revision = '0002'


def upgrade():
    PurchaseBatch.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    raise RuntimeError('禁止自动删除收购批号及分级结果')
