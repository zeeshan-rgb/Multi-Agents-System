"""Creates the file with the master key that protects customers' credentials.

Usage: python scripts/make_key_file.py [path]     (default: D:/AI-Startup/abp-encryption-keys.txt)

Never overwrites a file. Anyone with this file and a copy of the database can read the stored credentials.
If the file is lost, the stored credentials are lost too and must be entered again.
"""

import base64
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parents[1] / "apps" / "api" / ".env"
SETTING = "ABP_SECRET_KEYS_FILE"


def main() -> int:
    default = Path(os.environ.get("ABP_PG_HOME", "D:/AI-Startup")) / "abp-encryption-keys.txt"
    path = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else default
    try:
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print(f"Kept the existing key file {path}")
    else:
        with os.fdopen(handle, "w", encoding="ascii") as f:
            f.write(f"k{date.today():%Y%m%d}:{base64.b64encode(os.urandom(32)).decode()}\n")
        if os.name == "nt":  # the mode above does nothing on Windows: allow only the current user
            user = f"{os.environ['USERDOMAIN']}\\{os.environ['USERNAME']}"
            args = ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"]
            if subprocess.run(args, capture_output=True).returncode:
                print("Warning: could not limit who may read the file. Do that by hand.")
        print(f"Created {path}")
    if ENV_FILE.exists() and SETTING not in (env := ENV_FILE.read_text()):
        ENV_FILE.write_text(f"{env.rstrip()}\n{SETTING}={path.as_posix()}\n")
        print(f"Added {SETTING} to {ENV_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
