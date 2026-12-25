"""The allowlist: who may talk to the agent. Loaded from USERS_FILE at startup."""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

ROLES = {"admin", "editor"}


class UsersFileError(Exception):
    pass


@dataclass(frozen=True)
class User:
    phone: str  # WhatsApp wa_id: digits only, with country code, no '+'
    name: str
    role: str


def load_users(path: str | Path) -> dict[str, User]:
    p = Path(path)
    if not p.is_file():
        raise UsersFileError(f"users file not found: {p} (copy config/users.example.yaml)")
    data = yaml.safe_load(p.read_text()) or {}
    entries = data.get("users") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not entries:
        raise UsersFileError(f"{p}: expected a non-empty 'users:' list")
    users: dict[str, User] = {}
    for i, e in enumerate(entries, 1):
        if not isinstance(e, dict):
            raise UsersFileError(f"{p}: entry {i} is not a mapping")
        phone = str(e.get("phone", "")).strip()  # YAML may parse an unquoted number as int
        name = str(e.get("name", "")).strip()
        role = str(e.get("role", "")).strip()
        if not re.fullmatch(r"\d{7,15}", phone):
            raise UsersFileError(f"{p}: entry {i} has an invalid phone (digits only, no '+')")
        if not name:
            raise UsersFileError(f"{p}: entry {i} has no name")
        if role not in ROLES:
            raise UsersFileError(f"{p}: entry {i} role must be one of {sorted(ROLES)}")
        if phone in users:
            raise UsersFileError(f"{p}: entry {i} duplicates another phone")
        users[phone] = User(phone, name, role)
    return users
