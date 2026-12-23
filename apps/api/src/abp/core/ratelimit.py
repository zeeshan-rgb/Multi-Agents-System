import hashlib

from fastapi import HTTPException
from sqlalchemy import text

from abp.core.db import Database


def limit(db: Database, action: str, subject: str, *, times: int, minutes: int) -> None:
    """Fixed-window limit, stored in the database so that it holds across processes.

    It commits on its own, so a failed attempt still counts.
    """
    bucket = f"{action}:{hashlib.sha256(subject.lower().encode()).hexdigest()[:32]}"
    with db.accounts() as conn:
        window = conn.execute(
            text("SELECT date_bin(make_interval(mins => :m), now(), 'epoch'::timestamptz)"), {"m": minutes}
        ).scalar_one()
        conn.execute(
            text("DELETE FROM rate_limits WHERE bucket = :b AND window_start < :w"),
            {"b": bucket, "w": window},
        )
        hits = conn.execute(
            text(
                "INSERT INTO rate_limits VALUES (:b, :w, 1) "
                "ON CONFLICT (bucket, window_start) DO UPDATE SET hits = rate_limits.hits + 1 RETURNING hits"
            ),
            {"b": bucket, "w": window},
        ).scalar_one()
    if hits > times:
        raise HTTPException(429, "Too many attempts. Try again later.", {"Retry-After": str(minutes * 60)})
