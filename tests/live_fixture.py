"""Synthetic provider fixture for CI only; never connects to a real mailbox."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def create_fixture(data_dir, origin):
    from cryptography.fernet import Fernet
    from mailhub import providers
    from mailhub.config import Settings
    from mailhub.store import Store
    from mailhub.app import create_app

    password = "ci-only-fixture-password"
    salt = b"ci-fixture-salt-1"
    admin_hash = salt.hex() + ":" + hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=64).hex()
    settings = Settings(key=Fernet.generate_key().decode(), admin_hash=admin_hash,
                        public_url=origin, data_dir=str(data_dir), sync_interval_seconds=86400)
    store = Store(data_dir, settings.key)
    credentials = {"email": "fixture@example.test", "username": "fixture@example.test", "password": "synthetic",
                   "host": "imap.example.test", "port": 993, "folder": "INBOX",
                   "smtp_host": "smtp.example.test", "smtp_port": 465}
    identity = {"email": "fixture@example.test", "provider_uid": "fixture@example.test"}
    account = store.save_account("custom", identity, credentials, "CI fixture mailbox")

    def fetch(supplied, limit, days):
        if supplied["email"] != identity["email"]:
            return []
        now = datetime.now(timezone.utc)
        first = {"remote_id": "ci-fixture-mail", "subject": "CI fixture <script>window.__mailXss=1</script>",
                 "sender": "Fixture <sender@example.test>", "recipients": "fixture@example.test",
                 "reply_recipients": ["replies@example.test"], "reply_message_id": "<fixture@example.test>",
                 "received_at": now.isoformat(), "snippet": "Synthetic test message",
                 "body": '<img src=x onerror="window.__mailXss=1">\nCI fixture body. This is synthetic test data.',
                 "unread": True, "attachments": []}
        # The only unread attachment is on page two of the unfiltered inbox.
        messages = [first]
        for index in range(1, 32):
            messages.append({
                **first, "remote_id": f"sample-{index}", "subject": f"Sample {index}",
                "received_at": (now - timedelta(minutes=index)).isoformat(), "body": f"Sample body {index}",
                "unread": index == 31, "attachments": [{"filename": "report.txt"}] if index in (2, 31) else [],
            })
        return messages[:limit]

    providers._imap_open = Mock()
    providers._fetch_imap = fetch
    accepted_bodies = set()

    def accept_fixture_reply(provider, supplied, _settings, message, body, **_kwargs):
        assert provider == "custom" and supplied["email"] == identity["email"]
        assert message["reply_recipients"] == ["replies@example.test"]
        assert body in ("CI reply\nSecond line", "CI bridge reply") and body not in accepted_bodies
        accepted_bodies.add(body)

    providers.send_reply = accept_fixture_reply
    store.replace_snapshot(account["id"], fetch(credentials, settings.sync_limit, settings.sync_days), credentials)
    token = store.create_token("CI stdio bridge")
    reply_key = store.create_token("CI stdio reply", allow_reply=True)
    return create_app(settings, store), {"password": password, "token": token["token"],
                                        "reply_token": reply_key["token"], "origin": origin}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--data-dir", type=Path, required=True)
    args = parser.parse_args()
    args.data_dir.mkdir(parents=True, exist_ok=True)
    fixture_app, information = create_fixture(args.data_dir, f"http://127.0.0.1:{args.port}")
    fd = os.open(args.data_dir / "fixture.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as output:
        json.dump(information, output)
    import uvicorn
    uvicorn.run(fixture_app, host="127.0.0.1", port=args.port, access_log=False, log_level="error")
