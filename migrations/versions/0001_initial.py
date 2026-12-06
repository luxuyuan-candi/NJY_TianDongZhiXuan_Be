from alembic import op
from common.db import Base
import services.models
revision='0001'
down_revision=None
branch_labels=None
depends_on=None

def upgrade():Base.metadata.create_all(op.get_bind())
def downgrade():raise RuntimeError('禁止自动破坏性降级；请单独评审数据迁移')
