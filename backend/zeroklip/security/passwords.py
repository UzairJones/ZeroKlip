"""Password hashing and policy.

bcrypt with a SHA-256 pre-hash: bcrypt only reads 72 bytes (and bcrypt 5
refuses longer input), so long passphrases are hashed down first.
"""
from __future__ import annotations

import base64
import hashlib

import bcrypt

from zeroklip.config import get_settings

COMMON = {
    "password", "password123", "123456789012", "qwertyuiopas", "letmein12345", "welcome12345",
    "changeme1234", "administrator", "p@ssw0rd1234", "zeroklip", "capetown1234",
}
# Words at the heart of most breached passwords. A password whose core (see _core) is one of these, or a
# keyboard run, is refused however it is decorated: "P@ssw0rd2026!" and "Welcome@12345" both fail.
COMMON_WORDS = {
    "password", "passwort", "passw", "pass", "welcome", "qwerty", "qwertyuiop", "asdf", "asdfgh", "zxcvbn",
    "abc", "abcd", "abcdef", "admin", "administrator", "letmein", "changeme", "default", "login", "secret",
    "master", "monkey", "dragon", "shadow", "sunshine", "princess", "iloveyou", "trustno", "whatever",
    "freedom", "football", "soccer", "rugby", "cricket", "baseball", "superman", "batman", "starwars",
    "hello", "test", "user", "guest", "root", "company", "finance", "account", "accounts", "money",
    "summer", "winter", "spring", "autumn", "january", "february", "march", "april", "may", "june", "july",
    "august", "september", "october", "november", "december", "monday", "friday", "computer", "internet",
    "google", "samsung", "springbok", "springboks", "capetown", "johannesburg", "pretoria", "durban",
    "southafrica", "mzansi", "zeroklip", "accounting", "payroll", "invoice",
}
_LEET = str.maketrans({"@": "a", "4": "a", "$": "s", "5": "s", "0": "o", "3": "e", "1": "i", "!": "i",
                       "7": "t", "+": "t", "8": "b", "9": "g"})
MIN_LENGTH = 12
MAX_LENGTH = 128


def _prehash(password: str) -> bytes:
    return base64.b64encode(hashlib.sha256(password.encode("utf-8")).digest())


def hash_password(password: str) -> str:
    rounds = get_settings().bcrypt_rounds
    return bcrypt.hashpw(_prehash(password), bcrypt.gensalt(rounds=rounds)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(_prehash(password), password_hash.encode("ascii"))
    except ValueError:
        return False


# A real hash to compare against when the account doesn't exist, so a failed
# sign-in takes the same time either way (no user enumeration by timing).
_DUMMY_HASH: str | None = None


def dummy_verify(password: str) -> None:
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password("dummy-password-for-timing")
    verify_password(password, _DUMMY_HASH)


def _core(password: str) -> str:
    """The word inside the decoration: trailing/leading digits and symbols dropped, look-alike characters
    read as letters, then everything but letters removed."""
    import re

    middle = re.sub(r"^[^a-zA-Z]+|[^a-zA-Z]+$", "", password)
    return re.sub(r"[^a-z]", "", middle.lower().translate(_LEET))


def password_problem(password: str, email: str | None = None, name: str | None = None) -> str | None:
    if len(password) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters"
    if len(password) > MAX_LENGTH:
        return f"Use at most {MAX_LENGTH} characters"
    lowered = password.lower()
    if lowered in COMMON or _core(password) in COMMON_WORDS:
        return "That password is too common (a well-known word with numbers or symbols added); choose another"
    if len(set(password)) < 5:
        return "Use more different characters"
    classes = sum([
        any(c.islower() for c in password),
        any(c.isupper() for c in password),
        any(c.isdigit() for c in password),
        any(not c.isalnum() for c in password),
    ])
    if classes < 3 and len(password) < 20:
        return "Mix at least three of: lower case, upper case, digits, symbols (or use 20+ characters)"
    if email:
        local = email.split("@")[0].lower()
        if len(local) >= 4 and local in lowered:
            return "The password must not contain your email name"
    if name:
        for part in name.lower().split():
            if len(part) >= 4 and part in lowered:
                return "The password must not contain your name"
    return None
