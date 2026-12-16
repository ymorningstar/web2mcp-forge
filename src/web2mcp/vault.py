"""AES-256-GCM key vault backed by SQLite and a passphrase-derived key."""

from __future__ import annotations

import base64
import json
import os
import sqlite3
import threading
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt


class VaultError(RuntimeError):
    pass


class Vault:
    """Encrypted provider secrets. Values are never written in plaintext.

    The master key is derived with scrypt from a passphrase; a random salt and a
    verifier blob live in SQLite. Every secret is encrypted with AES-256-GCM and
    the provider id as associated data, so a ciphertext cannot be moved between
    provider rows without failing authentication.
    """

    def __init__(self, path: str | Path, passphrase: str, *, create: bool = True):
        if len(passphrase) < 8:
            raise VaultError("vault passphrase must be at least 8 characters")
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS vault_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS secrets (
                provider_id TEXT PRIMARY KEY,
                nonce BLOB NOT NULL,
                ciphertext BLOB NOT NULL,
                updated_at REAL NOT NULL DEFAULT (unixepoch())
            );
            """
        )
        row = self._conn.execute("SELECT value FROM vault_meta WHERE key='salt'").fetchone()
        if row is None:
            if not create:
                raise VaultError("vault does not exist")
            salt = os.urandom(16)
            self._conn.execute(
                "INSERT INTO vault_meta(key, value) VALUES('salt', ?)", (salt.hex(),)
            )
            self._conn.commit()
        else:
            salt = bytes.fromhex(row[0])
        self._salt = salt
        self._key = self._derive(passphrase, salt)
        self._aes = AESGCM(self._key)
        verifier = self._conn.execute(
            "SELECT value FROM vault_meta WHERE key='verifier'"
        ).fetchone()
        if verifier is None:
            blob = self._encrypt("verifier", b"omninote-vault-v1")
            self._conn.execute(
                "INSERT INTO vault_meta(key, value) VALUES('verifier', ?)",
                (base64.b64encode(blob).decode(),),
            )
            self._conn.commit()
        else:
            try:
                plain = self._decrypt("verifier", base64.b64decode(verifier[0]))
            except InvalidTag as error:
                raise VaultError("vault passphrase is incorrect") from error
            if plain != b"omninote-vault-v1":
                raise VaultError("vault verifier is corrupt")

    @staticmethod
    def _derive(passphrase: str, salt: bytes) -> bytes:
        return Scrypt(salt=salt, length=32, n=2**14, r=8, p=1).derive(passphrase.encode())

    def _encrypt(self, provider_id: str, value: bytes) -> bytes:
        nonce = os.urandom(12)
        ciphertext = self._aes.encrypt(nonce, value, provider_id.encode())
        return nonce + ciphertext

    def _decrypt(self, provider_id: str, blob: bytes) -> bytes:
        return self._aes.decrypt(blob[:12], blob[12:], provider_id.encode())

    def set_key(self, provider_id: str, api_key: str) -> None:
        if not provider_id.strip() or not api_key.strip():
            raise VaultError("provider id and key are required")
        blob = self._encrypt(provider_id, api_key.strip().encode())
        with self._lock:
            self._conn.execute(
                "INSERT INTO secrets(provider_id, nonce, ciphertext) VALUES(?,?,?)"
                " ON CONFLICT(provider_id) DO UPDATE SET nonce=excluded.nonce,"
                " ciphertext=excluded.ciphertext, updated_at=unixepoch()",
                (provider_id, blob[:12], blob[12:]),
            )
            self._conn.commit()

    def get_key(self, provider_id: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT nonce, ciphertext FROM secrets WHERE provider_id=?", (provider_id,)
            ).fetchone()
        if row is None:
            return None
        try:
            return self._decrypt(provider_id, bytes(row[0]) + bytes(row[1])).decode()
        except InvalidTag as error:
            raise VaultError("stored secret failed authentication") from error

    def delete_key(self, provider_id: str) -> bool:
        with self._lock:
            cursor = self._conn.execute("DELETE FROM secrets WHERE provider_id=?", (provider_id,))
            self._conn.commit()
            return cursor.rowcount > 0

    def provider_ids(self) -> list[str]:
        with self._lock:
            rows = self._conn.execute("SELECT provider_id FROM secrets ORDER BY provider_id").fetchall()
        return [row[0] for row in rows]

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @staticmethod
    def redact(value: str) -> str:
        if len(value) <= 6:
            return "***"
        return f"{value[:3]}...{value[-2:]}"

    def export_meta(self) -> dict:
        return {"providers_with_keys": len(self.provider_ids()), "cipher": "AES-256-GCM", "kdf": "scrypt"}
