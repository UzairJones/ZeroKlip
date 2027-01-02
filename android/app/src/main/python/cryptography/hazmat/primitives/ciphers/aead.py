"""AES-256-GCM with Android's own, in the shape of the cryptography package, which the engine uses on a computer.

That package isn't made for Android. This is the only part of it that ZeroKlip needs (see zeroklip/security/crypto.py), and what is
encrypted with one can be read with the other, so a backup can go from a computer to a phone and back.
"""
from __future__ import annotations

from java import jarray, jbyte
from javax.crypto import AEADBadTagException, Cipher
from javax.crypto.spec import GCMParameterSpec, SecretKeySpec

from cryptography.exceptions import InvalidTag

_TAG = 128      # bits


class AESGCM:
    def __init__(self, key: bytes):
        if len(key) not in (16, 24, 32):
            raise ValueError("AESGCM key must be 128, 192, or 256 bits.")
        self._key = SecretKeySpec(_java(key), "AES")

    def encrypt(self, nonce: bytes, data: bytes, associated_data: bytes | None) -> bytes:
        return self._run(Cipher.ENCRYPT_MODE, nonce, data, associated_data)

    def decrypt(self, nonce: bytes, data: bytes, associated_data: bytes | None) -> bytes:
        try:
            return self._run(Cipher.DECRYPT_MODE, nonce, data, associated_data)
        except AEADBadTagException:
            raise InvalidTag() from None

    def _run(self, mode: int, nonce: bytes, data: bytes, associated_data: bytes | None) -> bytes:
        if not 8 <= len(nonce) <= 128:
            raise ValueError("Nonce must be between 8 and 128 bytes")
        cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(mode, self._key, GCMParameterSpec(_TAG, _java(nonce)))
        if associated_data:
            cipher.updateAAD(_java(associated_data))
        return bytes(cipher.doFinal(_java(data)))


def _java(data: bytes):
    return jarray(jbyte)(data)
