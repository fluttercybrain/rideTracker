"""merge_branches

Revision ID: 9cd2e84ba408
Revises: 15f448dc938f, a2b3c4d5e6f7
Create Date: 2026-05-08 15:39:08.913000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9cd2e84ba408'
down_revision: Union[str, None] = ('15f448dc938f', 'a2b3c4d5e6f7')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
