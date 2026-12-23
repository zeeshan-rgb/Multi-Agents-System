"""Envelope encryption for customer credentials.

Each secret has its own random data key. The data key is encrypted ("wrapped") with a master key that
lives in a file outside the database and the repository, so a copy of the database alone reveals nothing.
"""

import base64
import os
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import Connection, text

NONCE = 12


class VaultError(Exception):
    """A secret could not be decrypted, or the key file is unusable. Never contains key material."""


@dataclass(frozen=True)
class Vault:
    """Lines of `id:base64 key`. The first encrypts new secrets; the others still decrypt older ones."""

    current: str
    _keys: dict[str, bytes] = field(repr=False)

    @classmethod
    def load(cls, path: Path) -> "Vault":
        try:
            lines = [line.strip() for line in path.read_text(encoding="ascii").splitlines()]
            pairs = [line.split(":", 1) for line in lines if line and not line.startswith("#")]
            keys = {key_id: base64.b64decode(value, validate=True) for key_id, value in pairs}
        except (OSError, ValueError):
            raise VaultError(
                f"Cannot read the encryption key file {path}. Create one with scripts/make_key_file.py"
            ) from None
        if not keys or any(len(k) != 32 for k in keys.values()) or len(keys) != len(pairs):
            raise VaultError(f"The encryption key file {path} is not valid.")
        return cls(pairs[0][0], keys)

    def store(self, conn: Connection, org_id: UUID, value: str) -> UUID:
        secret_id, data_key = uuid4(), AESGCM.generate_key(256)
        # Binding both layers to the row means a stored secret cannot be moved to another organization.
        owner = f"{org_id}:{secret_id}".encode()
        conn.execute(
            text(
                "INSERT INTO secrets (id, org_id, ciphertext, wrapped_key, key_id, display_hint) "
                "VALUES (:id, :org, :ciphertext, :wrapped, :key_id, :hint)"
            ),
            {
                "id": secret_id,
                "org": org_id,
                "ciphertext": _seal(data_key, value.encode(), owner),
                "wrapped": _seal(self._keys[self.current], data_key, owner),
                "key_id": self.current,
                "hint": value[-4:],
            },
        )
        return secret_id

    def reveal(self, conn: Connection, org_id: UUID, secret_id: UUID) -> str:
        row = conn.execute(
            text("SELECT ciphertext, wrapped_key, key_id FROM secrets WHERE org_id = :org AND id = :id"),
            {"org": org_id, "id": secret_id},
        ).one()
        master = self._keys.get(row.key_id)
        if master is None:
            raise VaultError(f"Encryption key {row.key_id!r} is missing from the key file.")
        owner = f"{org_id}:{secret_id}".encode()
        return _open(_open(master, row.wrapped_key, owner), row.ciphertext, owner).decode()


def _seal(key: bytes, plain: bytes, owner: bytes) -> bytes:
    nonce = os.urandom(NONCE)
    return nonce + AESGCM(key).encrypt(nonce, plain, owner)


def _open(key: bytes, sealed: bytes, owner: bytes) -> bytes:
    try:
        return AESGCM(key).decrypt(sealed[:NONCE], sealed[NONCE:], owner)
    except InvalidTag:
        raise VaultError("A stored secret could not be decrypted.") from None
