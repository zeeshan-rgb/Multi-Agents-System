from pathlib import Path
from typing import Any, cast

from alembic import op

SQL_DIR = Path(__file__).resolve().parents[3] / "migrations" / "sql"


def run_sql(filename: str) -> None:
    """Run a whole SQL file inside the migration's transaction, with no parameter parsing."""
    connection = cast(Any, op.get_bind().connection.driver_connection)
    connection.execute((SQL_DIR / filename).read_text(encoding="utf-8"))
