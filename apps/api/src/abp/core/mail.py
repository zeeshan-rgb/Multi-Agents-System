from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from abp.core.config import Settings


class Mailer(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class FileMailer:
    """Development only: writes each message to a file instead of sending it."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def send(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["To"], message["Subject"] = to, subject
        message.set_content(body)
        self.folder.mkdir(parents=True, exist_ok=True)
        name = f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{uuid4().hex[:8]}.eml"
        (self.folder / name).write_bytes(bytes(message))


def make_mailer(settings: Settings) -> Mailer:
    if settings.environment == "production":
        raise RuntimeError("No production mail provider is configured yet.")
    return FileMailer(settings.mail_dir)
