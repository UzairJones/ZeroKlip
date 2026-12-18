"""Field-level encryption for special personal information (POPIA s19).

South African ID numbers, tax numbers and bank account numbers are encrypted
with AES-256-GCM before they reach the database. The key comes from
ZEROKLIP_DATA_KEY (base64, 32 bytes) or from <data dir>/data.key, which `zeroklip
init` creates. Ciphertext format: "<key id>:<base64(nonce + ciphertext)>", so a
new key can be added later without re-encrypting old rows at once.
"""
from __future__ import annotations

import base64
import hashlib
import os
import secrets
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_AAD = b"zeroklip-field-v1"


class FieldCipher:
    def __init__(self, keys: dict[str, bytes], current: str):
        if current not in keys:
            raise ValueError("current key id is not among the keys")
        for kid, key in keys.items():
            if len(key) != 32:
                raise ValueError(f"key {kid} must be 32 bytes")
        self._keys = keys
        self._current = current

    @classmethod
    def from_key(cls, key: bytes) -> "FieldCipher":
        kid = "k" + hashlib.sha256(key).hexdigest()[:8]
        return cls({kid: key}, kid)

    def encrypt(self, plaintext: str) -> str:
        nonce = os.urandom(12)
        sealed = AESGCM(self._keys[self._current]).encrypt(nonce, plaintext.encode("utf-8"), _AAD)
        return f"{self._current}:{base64.b64encode(nonce + sealed).decode('ascii')}"

    def decrypt(self, token: str) -> str:
        kid, _, body = token.partition(":")
        key = self._keys.get(kid)
        if key is None:
            raise ValueError("value was encrypted with an unknown key")
        raw = base64.b64decode(body)
        return AESGCM(key).decrypt(raw[:12], raw[12:], _AAD).decode("utf-8")


_cipher: FieldCipher | None = None


def decode_key(text: str) -> bytes:
    key = base64.b64decode(text.strip())
    if len(key) != 32:
        raise ValueError("ZEROKLIP_DATA_KEY must be base64 for exactly 32 bytes")
    return key


def generate_key_text() -> str:
    return base64.b64encode(secrets.token_bytes(32)).decode("ascii")


def load_or_create_key(key_text: str | None, key_file: Path, create: bool) -> bytes:
    if key_text:
        return decode_key(key_text)
    if key_file.exists():
        return decode_key(key_file.read_text(encoding="ascii"))
    if not create:
        raise RuntimeError(
            f"No data key: set ZEROKLIP_DATA_KEY or run `zeroklip init` to create {key_file}"
        )
    key_file.parent.mkdir(parents=True, exist_ok=True)
    text = generate_key_text()
    # O_EXCL: never overwrite a key that appeared meanwhile (it would orphan data).
    fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as fh:
        fh.write(text + "\n")
    return decode_key(text)


def configure(key: bytes) -> None:
    global _cipher
    _cipher = FieldCipher.from_key(key)


def get_cipher() -> FieldCipher:
    if _cipher is None:
        raise RuntimeError("field encryption is not configured")
    return _cipher


def mask(value: str | None, keep: int = 4) -> str | None:
    if not value:
        return value
    visible = value[-keep:] if len(value) > keep else ""
    return "•" * max(len(value) - len(visible), 4) + visible
