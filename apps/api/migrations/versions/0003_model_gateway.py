"""model gateway"""

from abp.core.migrate import run_sql

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    run_sql("0003_model_gateway.sql")


def downgrade() -> None:
    raise NotImplementedError("Restore from a backup, or write a new forward migration.")
