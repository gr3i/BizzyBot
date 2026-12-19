import secrets
import string
import hmac
import hashlib
import os


def generate_verification_code():
    return ''.join(
        secrets.choice(string.ascii_uppercase + string.digits)
        for _ in range(6)
    )


def hash_verification_code(code, user_id):
    key = bytes.fromhex(os.environ["VERIFICATION_HMAC_KEY"])

    if len(key) != 32:
        raise ValueError("Invalid verification HMAC key")

    message = f"{user_id}:{code}".encode("utf-8")

    return "hmac:v1:" + hmac.new(
        key,
        message,
        hashlib.sha256
    ).hexdigest()