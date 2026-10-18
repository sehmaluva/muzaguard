import hashlib


def hash_phone(phone: str) -> str:
    digits = "".join(character for character in phone if character.isdigit())
    return hashlib.sha256(digits.encode()).hexdigest()
