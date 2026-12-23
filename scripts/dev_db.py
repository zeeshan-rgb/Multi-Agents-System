"""Local PostgreSQL for development. Usage: python scripts/dev_db.py init | start | stop | status

Nothing is installed as a service. Set ABP_PG_HOME to use another location.
"""

import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

HOME = Path(os.environ.get("ABP_PG_HOME", "D:/AI-Startup"))
BIN = HOME / "postgresql-18" / "pgsql" / "bin"
DATA = HOME / "postgres-data"
LOG = HOME / "postgres.log"
PORT = 55432
ENV_FILE = Path(__file__).resolve().parents[1] / "apps" / "api" / ".env"


def run(tool: str, *args: str, **kwargs: object) -> int:
    return subprocess.run([str(BIN / f"{tool}.exe"), *args], **kwargs).returncode  # type: ignore[call-overload]


def start() -> int:
    if run("pg_ctl", "-D", str(DATA), "status", stdout=subprocess.DEVNULL) == 0:
        print("Already running.")
        return 0
    # Without DEVNULL the server keeps the caller's output open, and the caller never returns.
    code = run(
        "pg_ctl", "-D", str(DATA), "-l", str(LOG), "-w", "-t", "30", "start",
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    print(f"Running on 127.0.0.1:{PORT}" if code == 0 else f"Could not start. See {LOG}")
    return code


def init() -> int:
    if DATA.exists() or ENV_FILE.exists():
        print(f"Nothing changed: {DATA if DATA.exists() else ENV_FILE} already exists.")
        return 1
    owner, app, auth = (secrets.token_urlsafe(24) for _ in range(3))
    with tempfile.TemporaryDirectory(dir=HOME) as folder:
        password_file = Path(folder) / "pw"
        password_file.write_text(owner)
        code = run(
            "initdb", "-D", str(DATA), "-U", "abp_owner", "-A", "scram-sha-256", f"--pwfile={password_file}",
            "-E", "UTF8", "--no-locale", stdout=subprocess.DEVNULL,
        )
    if code:
        return code
    with (DATA / "postgresql.conf").open("a") as conf:
        conf.write(f"\nport = {PORT}\nlisten_addresses = '127.0.0.1'\nshared_buffers = 64MB\nmax_connections = 40\n")
    url = "postgresql+psycopg://{}:{}@127.0.0.1:%d/abp" % PORT
    ENV_FILE.write_text(
        "# Local development only. Not committed.\n"
        f"ABP_MIGRATION_DATABASE_URL={url.format('abp_owner', owner)}\n"
        f"ABP_APP_DATABASE_URL={url.format('app_user', app)}\n"
        f"ABP_AUTH_DATABASE_URL={url.format('auth_user', auth)}\n"
    )
    if code := start():
        return code
    sql = (
        f"CREATE ROLE app_user LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD '{app}';"
        f"CREATE ROLE auth_user LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD '{auth}';"
    )
    # Passwords go through the environment and stdin so that they never appear in a process list.
    psql = ["-X", "-q", "-h", "127.0.0.1", "-p", str(PORT), "-U", "abp_owner", "-d", "postgres", "-v", "ON_ERROR_STOP=1"]
    env = {**os.environ, "PGPASSWORD": owner}
    return run("psql", *psql, input=sql, text=True, env=env) or run(
        "psql", *psql, "-c", "CREATE DATABASE abp", env=env
    )


def stop() -> int:
    return run("pg_ctl", "-D", str(DATA), "-m", "fast", "-w", "stop")


def status() -> int:
    return run("pg_ctl", "-D", str(DATA), "status")


if __name__ == "__main__":
    commands = {"init": init, "start": start, "stop": stop, "status": status}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    sys.exit(commands[sys.argv[1]]())
