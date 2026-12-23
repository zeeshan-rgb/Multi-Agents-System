"""${message}"""

from abp.core.migrate import run_sql

revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}


def upgrade() -> None:
    run_sql("REPLACE_WITH_FILE_NAME.sql")


def downgrade() -> None:
    raise NotImplementedError("Restore from a backup, or write a new forward migration.")
