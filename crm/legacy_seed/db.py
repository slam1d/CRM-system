"""Helpers for generating an offline migration-compatible demo snapshot."""
import hashlib
import secrets
from pathlib import Path
BASE = Path(__file__).resolve().parent


def encode_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 600_000)
    return f'{salt}:{digest.hex()}'
