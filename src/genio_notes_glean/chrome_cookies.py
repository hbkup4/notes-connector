"""Read Genio session cookies from a logged-in Chrome profile.

Genio has no public API. The watcher reuses the same cookies the web app
already set. Values are never printed.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import subprocess
import tempfile
from pathlib import Path

COOKIE_NAMES = (
    "sessionId",
    "userId",
    "primaryToken",
    "secondaryToken",
    "organisationId",
)

ENV_MAP = {
    "sessionId": "GENIO_SESSION_ID",
    "userId": "GENIO_USER_ID",
    "primaryToken": "GENIO_PRIMARY_TOKEN",
    "secondaryToken": "GENIO_SECONDARY_TOKEN",
    "organisationId": "GENIO_ORGANISATION_ID",
}

_CHROME_ROOT = Path.home() / "Library" / "Application Support" / "Google" / "Chrome"


def decrypt_v10(blob: bytes, password: bytes, host_key: str | None = None) -> str:
    if not blob.startswith(b"v10"):
        raise ValueError("unsupported Chrome cookie prefix")
    key = hashlib.pbkdf2_hmac("sha1", password, b"saltysalt", 1003, dklen=16)
    proc = subprocess.run(
        [
            "openssl",
            "enc",
            "-aes-128-cbc",
            "-d",
            "-nopad",
            "-K",
            key.hex(),
            "-iv",
            "20" * 16,
        ],
        input=blob[3:],
        capture_output=True,
        check=True,
    )
    raw = proc.stdout
    if not raw:
        raise ValueError("empty Chrome cookie")
    pad = raw[-1]
    plain = raw[:-pad] if 1 <= pad <= 16 else raw
    if host_key:
        digest = hashlib.sha256(host_key.encode("utf-8")).digest()
        if plain.startswith(digest):
            plain = plain[len(digest) :]
    try:
        return plain.decode("utf-8")
    except UnicodeDecodeError:
        if len(plain) > 32:
            return plain[32:].decode("utf-8")
        raise


def cookies_from_sqlite(db_path: Path, password: bytes) -> dict[str, str]:
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT host_key, name, encrypted_value FROM cookies "
            "WHERE host_key LIKE '%genio%' AND name IN ({})".format(
                ",".join("?" for _ in COOKIE_NAMES)
            ),
            COOKIE_NAMES,
        ).fetchall()
    finally:
        con.close()
    cookies: dict[str, str] = {}
    for host_key, name, encrypted in rows:
        if not encrypted:
            continue
        cookies[str(name)] = decrypt_v10(bytes(encrypted), password, host_key=str(host_key))
    return cookies


def chrome_safe_storage_password() -> bytes:
    proc = subprocess.run(
        [
            "security",
            "find-generic-password",
            "-w",
            "-s",
            "Chrome Safe Storage",
            "-a",
            "Chrome",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    return proc.stdout.strip().encode("utf-8")


def _cookie_dbs() -> list[Path]:
    preferred = os.environ.get("GENIO_CHROME_PROFILE", "").strip()
    names: list[str] = []
    if preferred:
        names.append(preferred)
    if _CHROME_ROOT.exists():
        for child in sorted(_CHROME_ROOT.iterdir()):
            if child.name not in names and (
                (child / "Cookies").exists() or (child / "Network" / "Cookies").exists()
            ):
                names.append(child.name)
    dbs: list[Path] = []
    for name in names:
        for rel in ("Cookies", "Network/Cookies"):
            path = _CHROME_ROOT / name / rel
            if path.exists():
                dbs.append(path)
    return dbs


def load_chrome_genio_cookies() -> dict[str, str]:
    try:
        password = chrome_safe_storage_password()
        dbs = _cookie_dbs()
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return {}
    for db in dbs:
        tmp = Path(tempfile.mkstemp(suffix=".cookies")[1])
        try:
            tmp.write_bytes(db.read_bytes())
            cookies = cookies_from_sqlite(tmp, password)
        except (sqlite3.Error, ValueError, subprocess.CalledProcessError, OSError):
            continue
        finally:
            tmp.unlink(missing_ok=True)
        if cookies.get("sessionId") and cookies.get("userId") and cookies.get("primaryToken"):
            return cookies
    return {}


def persist_cookies(env_path: Path, cookies: dict[str, str]) -> None:
    existing: dict[str, str] = {}
    order: list[tuple[str, str]] = []
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.lstrip().startswith("#") or "=" not in line:
                order.append(("raw", line))
                continue
            key, value = line.split("=", 1)
            existing[key] = value
            order.append(("kv", key))
    for cookie_name, env_name in ENV_MAP.items():
        if cookie_name in cookies and cookies[cookie_name]:
            existing[env_name] = cookies[cookie_name]
    seen: set[str] = set()
    lines: list[str] = []
    for kind, payload in order:
        if kind == "raw":
            lines.append(payload)
            continue
        if payload in seen:
            continue
        seen.add(payload)
        lines.append(f"{payload}={existing[payload]}")
    for env_name in ENV_MAP.values():
        if env_name in existing and env_name not in seen:
            lines.append(f"{env_name}={existing[env_name]}")
            seen.add(env_name)
    env_path.parent.mkdir(parents=True, exist_ok=True)
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def default_env_path() -> Path:
    return Path(__file__).resolve().parents[2] / ".env"


def refresh_session_cookies() -> dict[str, str]:
    cookies = load_chrome_genio_cookies()
    if cookies:
        persist_cookies(default_env_path(), cookies)
        for cookie_name, env_name in ENV_MAP.items():
            if cookies.get(cookie_name):
                os.environ[env_name] = cookies[cookie_name]
    return cookies
