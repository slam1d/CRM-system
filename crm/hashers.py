"""Read old PBKDF2 hashes; Django upgrades them after successful login."""

import hashlib
from django.contrib.auth.hashers import BasePasswordHasher, mask_hash
from django.utils.crypto import constant_time_compare


class LegacyPasswordHasher(BasePasswordHasher):
    algorithm = "legacy_pbkdf2_sha256"

    def encode(self, password, salt):
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000)
        return f"{self.algorithm}${salt}${digest.hex()}"

    def verify(self, password, encoded):
        try:
            _, salt, _ = encoded.split("$")
            return constant_time_compare(self.encode(password, salt), encoded)
        except (ValueError, TypeError):
            return False

    def safe_summary(self, encoded):
        algorithm, salt, digest = encoded.split("$")
        return {"algorithm": algorithm, "salt": mask_hash(salt), "hash": mask_hash(digest)}
