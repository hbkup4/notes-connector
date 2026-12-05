import hashlib
import sqlite3
import subprocess
from pathlib import Path

import pytest

from genio_notes_glean.chrome_cookies import (
    cookies_from_sqlite,
    decrypt_v10,
    persist_cookies,
)
from genio_notes_glean.genio_client import session_from_env


def _encrypt_v10(plain: str, password: bytes) -> bytes:
    key = hashlib.pbkdf2_hmac("sha1", password, b"saltysalt", 1003, dklen=16)
    proc = subprocess.run(
        [
            "openssl",
            "enc",
            "-aes-128-cbc",
            "-e",
            "-K",
            key.hex(),
            "-iv",
            "20" * 16,
        ],
        input=plain.encode("utf-8"),
        capture_output=True,
        check=True,
    )
    return b"v10" + proc.stdout


def test_decrypt_v10_roundtrip():
    password = b"test-password"
    blob = _encrypt_v10("cookie-value-1", password)
    assert decrypt_v10(blob, password) == "cookie-value-1"


def test_decrypt_v10_strips_chrome_domain_hash():
    password = b"test-password"
    host = "app.genio.co"
    inner = hashlib.sha256(host.encode("utf-8")).digest() + b"cookie-value-1"
    key = hashlib.pbkdf2_hmac("sha1", password, b"saltysalt", 1003, dklen=16)
    proc = subprocess.run(
        [
            "openssl",
            "enc",
            "-aes-128-cbc",
            "-e",
            "-K",
            key.hex(),
            "-iv",
            "20" * 16,
        ],
        input=inner,
        capture_output=True,
        check=True,
    )
    blob = b"v10" + proc.stdout
    assert decrypt_v10(blob, password, host_key=host) == "cookie-value-1"


def test_cookies_from_sqlite_reads_genio_session(tmp_path: Path):
    password = b"test-password"
    db = tmp_path / "Cookies"
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE cookies (host_key TEXT, name TEXT, encrypted_value BLOB)"
    )
    rows = {
        "sessionId": "sess-1",
        "userId": "user-1",
        "primaryToken": "tok-1",
        "secondaryToken": "tok-2",
        "organisationId": "org-1",
    }
    for name, value in rows.items():
        con.execute(
            "INSERT INTO cookies VALUES (?, ?, ?)",
            ("app.genio.co", name, _encrypt_v10(value, password)),
        )
    con.execute(
        "INSERT INTO cookies VALUES (?, ?, ?)",
        ("app.genio.co", "_ga", _encrypt_v10("ignore-me", password)),
    )
    con.commit()
    con.close()
    cookies = cookies_from_sqlite(db, password)
    assert cookies == rows


def test_persist_cookies_writes_env_keys_without_dropping_existing(tmp_path: Path):
    env_path = tmp_path / ".env"
    env_path.write_text("CONTEXT_DEV_API_KEY=keep-me\nGENIO_SESSION_ID=old\n", encoding="utf-8")
    persist_cookies(
        env_path,
        {
            "sessionId": "new-session",
            "userId": "new-user",
            "primaryToken": "new-primary",
        },
    )
    text = env_path.read_text(encoding="utf-8")
    assert "CONTEXT_DEV_API_KEY=keep-me" in text
    assert "GENIO_SESSION_ID=new-session" in text
    assert "GENIO_USER_ID=new-user" in text
    assert "GENIO_PRIMARY_TOKEN=new-primary" in text
    assert "GENIO_SESSION_ID=old" not in text


def test_session_from_env_uses_chrome_when_env_empty(monkeypatch):
    for key in (
        "GENIO_COOKIE",
        "GENIO_SESSION_ID",
        "GENIO_USER_ID",
        "GENIO_PRIMARY_TOKEN",
    ):
        monkeypatch.delenv(key, raising=False)
    cookies = session_from_env(
        chrome_loader=lambda: {
            "sessionId": "from-chrome",
            "userId": "u",
            "primaryToken": "p",
        }
    )
    assert cookies["sessionId"] == "from-chrome"


def test_load_chrome_genio_cookies_returns_empty_when_chrome_is_unreadable(monkeypatch):
    from genio_notes_glean.chrome_cookies import load_chrome_genio_cookies

    monkeypatch.setattr(
        "genio_notes_glean.chrome_cookies.chrome_safe_storage_password",
        lambda: b"pw",
    )

    def boom():
        raise PermissionError("Operation not permitted")

    monkeypatch.setattr("genio_notes_glean.chrome_cookies._cookie_dbs", boom)
    assert load_chrome_genio_cookies() == {}


def test_session_from_env_still_errors_when_chrome_has_nothing(monkeypatch):
    for key in (
        "GENIO_COOKIE",
        "GENIO_SESSION_ID",
        "GENIO_USER_ID",
        "GENIO_PRIMARY_TOKEN",
    ):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(Exception):
        session_from_env(chrome_loader=lambda: {})
