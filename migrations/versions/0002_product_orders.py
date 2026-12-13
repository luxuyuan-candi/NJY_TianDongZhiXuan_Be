from alembic import op
from services.models import ProductOrder

revision = '0002'
down_revision = '0001'

def upgrade():
    ProductOrder.__table__.create(op.get_bind(), checkfirst=True)

def downgrade():
    raise RuntimeError('禁止自动删除历史订单')
