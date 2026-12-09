"""Students: registry, PIN check, signed cookie, and per-student data folders.

Everything is local: one JSON registry, one folder per student, no email, no cloud.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import shutil
import time
import uuid
from pathlib import Path

from . import config

USERS_FILE = config.DATA_DIR / "users.json"
SECRET_FILE = config.DATA_DIR / "secret.key"
COOKIE = "oral_uid"

# The first account created on this machine, and its initial password.
DEFAULT_NAME = "boris"
DEFAULT_PIN = "oral2026"


def _secret() -> bytes:
    if not SECRET_FILE.exists():
        SECRET_FILE.write_bytes(secrets.token_bytes(32))
    return SECRET_FILE.read_bytes()


def sign(uid: str) -> str:
    mac = hmac.new(_secret(), uid.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
    return f"{uid}.{mac}"


def unsign(value: str) -> str:
    if not value or "." not in value:
        return ""
    uid, mac = value.rsplit(".", 1)
    expect = hmac.new(_secret(), uid.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
    return uid if hmac.compare_digest(mac, expect) else ""


def load_users() -> list[dict]:
    if not USERS_FILE.exists():
        return []
    try:
        data = json.loads(USERS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:  # noqa: BLE001
        return []


def save_users(items: list[dict]) -> None:
    USERS_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def _hash(pin: str, uid: str) -> str:
    return hashlib.sha256((pin + "|" + uid).encode("utf-8")).hexdigest() if pin else ""


def get(uid: str) -> dict | None:
    return next((u for u in load_users() if u["id"] == uid), None)


def by_name(name: str) -> dict | None:
    key = (name or "").strip().lower()
    return next((u for u in load_users() if u["name"].strip().lower() == key), None)


def public_user(u: dict) -> dict:
    return {"id": u["id"], "name": u["name"], "has_pin": bool(u.get("pin_hash")),
            "created": u.get("created", 0)}


def create(name: str, pin: str = "") -> dict:
    name = (name or "").strip()[:24]
    if not name:
        raise ValueError("名字不能为空")
    if by_name(name):
        raise ValueError("这个名字已经有人用了")
    uid = "u_" + uuid.uuid4().hex[:8]
    user = {"id": uid, "name": name, "pin_hash": "", "created": time.time()}
    user["pin_hash"] = _hash(pin, uid)
    items = load_users()
    items.append(user)
    save_users(items)
    user_dir(uid).mkdir(parents=True, exist_ok=True)
    return user


def verify(name: str, pin: str) -> dict | None:
    user = by_name(name)
    if not user:
        return None
    if not user.get("pin_hash"):
        return user
    return user if hmac.compare_digest(_hash(pin, user["id"]), user["pin_hash"]) else None


def user_dir(uid: str) -> Path:
    return config.USERS_DIR / uid


def ensure_bootstrapped() -> None:
    """First run: adopt any pre-account data into the default student."""
    if USERS_FILE.exists():
        _migrate_legacy_default()
        return
    uid = "u_default"
    target = user_dir(uid)
    target.mkdir(parents=True, exist_ok=True)
    moved = []
    # legacy files live directly under data/
    for src, dst in (
        (config.DATA_DIR / "trainer.sqlite3", target / "trainer.sqlite3"),
        (config.DATA_DIR / "vocab.json", target / "vocab.json"),
        (config.DATA_DIR / "pitches.json", target / "pitches.json"),
    ):
        if src.exists() and not dst.exists():
            shutil.move(str(src), str(dst))
            moved.append(src.name)
    legacy_rec = config.DATA_DIR / "recordings"
    if legacy_rec.exists():
        for f in legacy_rec.iterdir():
            if f.is_file():
                (target / "recordings").mkdir(parents=True, exist_ok=True)
                shutil.move(str(f), str(target / "recordings" / f.name))
                moved.append(f.name)
        try:
            legacy_rec.rmdir()
        except OSError:
            pass
    save_users([{"id": uid, "name": DEFAULT_NAME, "pin_hash": _hash(DEFAULT_PIN, uid),
                 "created": time.time()}])
    if moved:
        print(f"[users] adopted {len(moved)} legacy files into {uid}")


def _migrate_legacy_default() -> None:
    """Rename the placeholder account to the default student and give it a PIN."""
    items = load_users()
    changed = False
    for u in items:
        if u.get("name") == "默认学员":
            u["name"] = DEFAULT_NAME
            if not u.get("pin_hash"):
                u["pin_hash"] = _hash(DEFAULT_PIN, u["id"])
            changed = True
    if changed:
        save_users(items)
        print(f"[users] migrated placeholder account to {DEFAULT_NAME}")


def change_pin(uid: str, old_pin: str, new_pin: str) -> None:
    items = load_users()
    user = next((u for u in items if u["id"] == uid), None)
    if not user:
        raise ValueError("账户不存在")
    if user.get("pin_hash") and not hmac.compare_digest(_hash(old_pin, uid), user["pin_hash"]):
        raise ValueError("原密码不对")
    new_pin = (new_pin or "").strip()
    if len(new_pin) < 4:
        raise ValueError("新密码至少 4 位")
    user["pin_hash"] = _hash(new_pin, uid)
    save_users(items)


def clean_name(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip())[:24]
