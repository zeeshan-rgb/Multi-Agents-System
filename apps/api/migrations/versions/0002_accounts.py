"""accounts"""

from abp.core.migrate import run_sql

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    run_sql("0002_accounts.sql")


def downgrade() -> None:
    raise NotImplementedError("Restore from a backup, or write a new forward migration.")
