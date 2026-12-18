"""Core invariants. Standard-library tests run even before runtime dependencies exist."""
import hashlib
import importlib.util
import sqlite3
import tempfile
import threading
import unittest
from contextlib import contextmanager
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from mailhub.config import Settings, verify_password, normalize_origin


PASSWORD = "unit-test-password-only"
SALT = b"testing-salt-1234"
ADMIN_HASH = SALT.hex() + ":" + hashlib.scrypt(PASSWORD.encode(), salt=SALT, n=2**14, r=8, p=1, dklen=64).hex()


class ConfigTests(unittest.TestCase):
    def test_password_hash_and_invalid_hash(self):
        self.assertTrue(verify_password(PASSWORD, ADMIN_HASH))
        self.assertFalse(verify_password("wrong", ADMIN_HASH))
        self.assertFalse(verify_password(PASSWORD, "broken"))

    def test_https_required_remotely(self):
        for url in ("http://mail.example.com", "https://name:password@mail.example.com", "https://@mail.example.com",
                    "https://mail.example.com/path", "https://mail.example.com?", "https://mail.example.com/#",
                    "https://*", "https://*.example.com"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                Settings(key="test", admin_hash=ADMIN_HASH, public_url=url)
        self.assertTrue(Settings(key="test", admin_hash=ADMIN_HASH, public_url="https://mail.example.com").secure)
        self.assertFalse(Settings(key="test", admin_hash=ADMIN_HASH).secure)

    def test_sync_limits(self):
        for overrides in ({"sync_interval_seconds": 0}, {"sync_days": 0}, {"sync_limit": 100000}):
            with self.assertRaises(ValueError):
                Settings(key="test", admin_hash=ADMIN_HASH, **overrides)

    def test_origin_canonicalization_matches_browser_origin(self):
        for url in ("HTTPS://MAIL.example.com", "https://mail.example.com:443", "https://mail.example.com/"):
            self.assertEqual(normalize_origin(url), "https://mail.example.com")
            self.assertTrue(Settings(key="test", admin_hash=ADMIN_HASH, public_url=url).secure)
        self.assertEqual(normalize_origin("http://LOCALHOST:80"), "http://localhost")
        self.assertEqual(normalize_origin("http://[::1]:8080"), "http://[::1]:8080")
        self.assertEqual(normalize_origin("http://[0:0:0:0:0:0:0:1]:8080"), "http://[::1]:8080")
        self.assertEqual(normalize_origin("https://[2001:0DB8:0:0:0:0:0:1]/"), "https://[2001:db8::1]")


HAS_CRYPTO = importlib.util.find_spec("cryptography") is not None
HAS_APP = all(importlib.util.find_spec(x) is not None for x in ("cryptography", "fastapi", "httpx", "mcp"))


@unittest.skipUnless(HAS_CRYPTO, "cryptography runtime dependency is not installed")
class StoreTests(unittest.TestCase):
    def setUp(self):
        from cryptography.fernet import Fernet
        from mailhub.store import Store
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name, Fernet.generate_key().decode())

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, email="first@example.com"):
        return self.store.save_account("custom", {"email": email, "provider_uid": email},
                                       {"password": "SECRET_PASSWORD", "folder": "INBOX"})

    def mail(self, subject="測試工程文件", body="confidential body 中文搜尋"):
        return {"remote_id": "identical-provider-id", "subject": subject, "body": body,
                "sender": "Test <sender@example.com>", "recipients": "first@example.com",
                "received_at": "2026-10-29T10:00:00+00:00", "snippet": body[:10], "attachments": [], "unread": True}

    def test_encryption_account_isolation_search_and_delete(self):
        a, b = self.add(), self.add("second@example.com")
        self.store.replace_snapshot(a["id"], [self.mail()], {"password": "SECRET_PASSWORD"})
        self.store.replace_snapshot(b["id"], [self.mail("other")], {"password": "other"})
        data = self.store.path.read_bytes()
        self.assertNotIn(b"SECRET_PASSWORD", data)
        self.assertNotIn(b"confidential body", data)
        result = self.store.search("中文搜尋", account_id=a["id"])
        self.assertEqual(result["total"], 1)
        self.assertNotIn("body", result["messages"][0])
        self.assertEqual(len({m["id"] for m in self.store.search()["messages"]}), 2)
        self.assertEqual(self.store.search("' OR 1=1 --")["total"], 0)
        self.store.delete_account(a["id"])
        self.assertEqual(self.store.search()["total"], 1)
        self.assertIsNone(self.store.message(result["messages"][0]["id"]))

    def test_snapshot_replacement_prunes_old_cache(self):
        a = self.add()
        self.store.replace_snapshot(a["id"], [self.mail()], {})
        self.store.replace_snapshot(a["id"], [], {})
        self.assertEqual(self.store.search()["total"], 0)

    def test_reauthorization_blocks_old_sync_and_refresh(self):
        a = self.add()
        old = self.store.account(a["id"])
        self.store.save_account("custom", {"email": a["email"], "provider_uid": a["email"]},
                                {"password": "NEW_SECRET", "folder": "INBOX"})
        self.store.replace_snapshot(a["id"], [self.mail()], {"password": "OLD"}, old["generation"])
        self.store.update_credentials(a["id"], {"password": "OLD"}, old["generation"])
        self.assertEqual(self.store.account(a["id"])["credentials"]["password"], "NEW_SECRET")
        self.assertEqual(self.store.search()["total"], 0)

    def test_oauth_refresh_token_reuse_requires_same_identity_provider_and_client(self):
        identity = {"email": "shared@example.test", "provider_uid": "first"}
        old = {"client_id": "app-a", "refresh_token": "first-only", "access_token": "old"}
        account = self.store.save_account("gmail", identity, old)
        for provider, uid, client_id in (("gmail", "second", "app-a"), ("microsoft", "first", "app-a"),
                                         ("gmail", "first", "app-b")):
            with self.subTest(provider=provider, uid=uid, client_id=client_id), self.assertRaises(ValueError):
                self.store.save_account(provider, {**identity, "provider_uid": uid},
                                        {"client_id": client_id, "access_token": "fresh"})
        self.assertEqual(self.store.account(account["id"])["credentials"], old)
        self.assertEqual(len(self.store.accounts()), 1)

    def test_save_returns_its_committed_result_during_disconnect(self):
        # Disconnect immediately after the save transaction commits.
        database = self.store.db
        disconnected = []

        @contextmanager
        def disconnect_after_commit():
            with database() as db:
                yield db
            if not disconnected:
                with database() as db:
                    account_id = db.execute("SELECT id FROM accounts").fetchone()[0]
                    db.execute("DELETE FROM accounts WHERE id=?", (account_id,))
                    disconnected.append(account_id)

        with patch.object(self.store, "db", disconnect_after_commit):
            account = self.add()
        self.assertEqual(disconnected, [account["id"]])
        self.assertEqual(account["message_count"], 0)
        self.assertEqual(self.store.accounts(), [])

    def test_deleted_account_cannot_be_resurrected(self):
        a = self.add()
        self.store.delete_account(a["id"])
        self.store.replace_snapshot(a["id"], [self.mail()], {})
        self.assertEqual(self.store.accounts(), [])

    def test_tokens_hashed_revocable_and_never_relisted(self):
        token = self.store.create_token("Laptop")
        self.assertTrue(self.store.token_valid(token["token"]))
        self.assertFalse(self.store.token_valid("wrong"))
        self.assertNotIn(token["token"].encode(), self.store.path.read_bytes())
        self.assertNotIn("token", self.store.tokens()[0])
        self.store.delete_token(token["id"])
        self.assertFalse(self.store.token_valid(token["token"]))

    def test_empty_search_decrypts_only_requested_page(self):
        a = self.add()
        mails = [dict(self.mail(), remote_id=str(i)) for i in range(20)]
        self.store.replace_snapshot(a["id"], mails, {}, sync_days=30, sync_limit=200)
        with patch.object(self.store, "decrypt", wraps=self.store.decrypt) as decrypt:
            result = self.store.search(limit=3, offset=4)
            self.assertEqual(result["total"], 20)
            self.assertEqual(len(result["messages"]), 3)
            self.assertEqual(decrypt.call_count, 3)
            self.assertEqual(result["messages"][0]["sync"]["days"], 30)

    def test_settings_encrypted_and_snapshot_range_not_relabelled(self):
        a = self.add()
        self.store.replace_snapshot(a["id"], [self.mail()], {}, sync_days=30, sync_limit=200)
        self.store.save_settings({"google_client_secret": "secret-DO-NOT-LEAK", "sync_days": 7})
        self.assertNotIn(b"secret-DO-NOT-LEAK", self.store.path.read_bytes())
        self.assertEqual(self.store.settings()["sync_days"], 7)
        self.assertEqual(self.store.accounts()[0]["snapshot_days"], 30)


@unittest.skipUnless(HAS_APP, "FastAPI/MCP/httpx/cryptography runtime dependencies are not installed")
class ApplicationTests(unittest.TestCase):
    def setUp(self):
        from cryptography.fernet import Fernet
        from fastapi.testclient import TestClient
        from mailhub.app import create_app
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = Settings(key=Fernet.generate_key().decode(), admin_hash=ADMIN_HASH, data_dir=self.tmp.name,
                                 google_client_id="test-client", google_client_secret="test-secret")
        self.app = create_app(self.settings)
        self.sync_patch = patch("mailhub.providers.fetch_messages", side_effect=lambda provider, credentials, settings, **kwargs: ([], credentials))
        self.sync_patch.start()
        self.client = TestClient(self.app, base_url="http://localhost:8080")
        self.client.__enter__()
        self.headers = {"Origin": "http://localhost:8080"}

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.sync_patch.stop()
        self.tmp.cleanup()

    def login(self):
        response = self.client.post("/api/login", json={"password": PASSWORD}, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.headers["X-CSRF-Token"] = response.json()["csrf_token"]

    def test_admin_auth_csrf_session_and_token_separation(self):
        self.assertEqual(self.client.get("/api/accounts").status_code, 401)
        self.assertEqual(self.client.post("/api/login", json={"password": PASSWORD}).status_code, 403)
        self.login()
        self.assertEqual(self.client.get("/api/accounts").status_code, 200)
        self.assertEqual(self.client.post("/api/tokens", json={"name": "Test"}, headers={"Origin": "http://localhost:8080"}).status_code, 403)
        token = self.client.post("/api/tokens", json={"name": "Test"}, headers=self.headers).json()
        self.assertEqual(self.client.post("/api/logout", headers=self.headers).status_code, 200)
        self.assertEqual(self.client.get("/api/accounts", headers={"Authorization": "Bearer " + token["token"]}).status_code, 401)

    def test_browser_message_filters_combine_with_search_and_mailbox_before_pagination(self):
        self.login()
        store = self.app.state.store
        attachment = {"filename": "report.pdf", "content_type": "application/pdf"}
        for name in ("first", "second"):
            account = store.save_account("custom", {"email": name + "@example.test", "provider_uid": name}, {})
            messages = [
                {"remote_id": subject, "subject": subject, "body": "private",
                 "received_at": f"2026-01-{day:02d}T00:00:00+00:00",
                 "unread": unread, "attachments": [attachment] if attached else []}
                for day, subject, unread, attached in (
                    (1, "invoice A", True, True), (2, "invoice B", True, True), (3, "invoice C", True, False),
                    (4, "invoice D", False, True), (5, "other", True, True), (6, "read", False, False))
            ]
            store.replace_snapshot(account["id"], messages, {})

        for params, total in (({}, 12), ({"unread_only": True}, 8), ({"has_attachments": True}, 8),
                              ({"unread_only": True, "has_attachments": True}, 6),
                              ({"unread_only": False, "has_attachments": False}, 12)):
            with self.subTest(params=params):
                self.assertEqual(self.client.get("/api/messages", params=params).json()["total"], total)
        response = self.client.get("/api/messages", params={
            "q": "invoice", "account_id": account["id"], "unread_only": True, "has_attachments": True,
            "limit": 1, "offset": 1})
        response.raise_for_status()
        page = response.json()
        self.assertEqual((page["total"], page["limit"], page["offset"]), (2, 1, 1))
        self.assertEqual([m["subject"] for m in page["messages"]], ["invoice A"])
        self.assertEqual(page["messages"][0]["account_id"], account["id"])
        self.assertNotIn("body", page["messages"][0])
        self.assertTrue(page["coverage"]["cached"])
        self.assertEqual(self.client.get("/api/messages?unread_only=maybe").status_code, 422)

    def test_mcp_auth_tool_list_and_revocation(self):
        self.assertEqual(self.client.post("/mcp", json={}).status_code, 401)
        challenge = self.client.post("/mcp/", json={}, follow_redirects=False)
        self.assertEqual(challenge.status_code, 401)
        self.assertIn(self.app.state.oauth_server.metadata_url, challenge.headers["www-authenticate"])
        self.login()
        token = self.client.post("/api/tokens", json={"name": "Codex"}, headers=self.headers).json()
        headers = {"Authorization": "Bearer " + token["token"], "Accept": "application/json, text/event-stream"}
        redirect = self.client.post("/mcp/", json={}, headers=headers, follow_redirects=False)
        self.assertEqual(redirect.status_code, 307)
        self.assertEqual(redirect.headers["location"], self.settings.public_url + "/mcp")
        response = self.client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
           "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}})
        self.assertEqual(response.status_code, 200)
        response = self.client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tools = response.json()["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, {"list_accounts", "get_sync_status", "search_emails", "read_email"})
        self.assertTrue(all(t["annotations"]["readOnlyHint"] for t in tools))
        self.client.delete("/api/tokens/" + token["id"], headers=self.headers)
        self.assertEqual(self.client.post("/mcp", headers=headers, json={}).status_code, 401)

    def test_host_origin_body_and_unconfigured_oauth(self):
        self.assertEqual(self.client.get("/health", headers={"Host": "attacker.example"}).status_code, 400)
        self.login()
        self.assertEqual(self.client.post("/api/tokens", json={"name": "No"}, headers={**self.headers, "Origin": "https://attacker.example"}).status_code, 403)
        self.assertEqual(self.client.post("/api/tokens", content=b"x" * 70000, headers=self.headers).status_code, 413)
        self.assertEqual(self.client.post("/api/oauth/microsoft/start", headers=self.headers).status_code, 503)

    def test_browser_api_routing_errors_return_json_details(self):
        self.login()
        unknown = self.client.get("/api/unknown")
        self.assertEqual(unknown.status_code, 404)
        self.assertIsInstance(unknown.json()["detail"], str)
        wrong_method = self.client.get("/api/accounts/imap")
        self.assertEqual(wrong_method.status_code, 405)
        self.assertIn("POST", wrong_method.headers["allow"])
        self.assertIsInstance(wrong_method.json()["detail"], str)

    def test_loopback_ipv6_origin_matches_only_its_configured_host(self):
        from dataclasses import replace
        from fastapi.testclient import TestClient
        from mailhub.app import create_app

        origin = "http://[::1]:8080"
        with TestClient(create_app(replace(self.settings, public_url=origin)), base_url=origin) as client:
            self.assertEqual(client.get("/health").status_code, 200)
            self.assertEqual(client.get("/health", headers={"Host": "[::2]:8080"}).status_code, 400)

    def test_oauth_state_is_session_bound_and_single_use(self):
        self.login()
        def start():
            result = self.client.post("/api/oauth/gmail/start", headers=self.headers).json()
            return parse_qs(urlsplit(result["url"]).query)["state"][0]
        old_state = start()
        self.client.post("/api/logout", headers=self.headers)
        self.login()
        with patch("mailhub.providers.oauth_exchange", return_value={"refresh_token": "test-token"}) as exchange, \
             patch("mailhub.providers.identify_oauth", return_value={"email": "test@example.com", "provider_uid": "test"}):
            response = self.client.get("/api/oauth/gmail/callback", params={"state": old_state, "code": "code"}, follow_redirects=False)
            self.assertEqual(response.headers["location"], "/?connection_error=1")
            exchange.assert_not_called()
            current = start()
            response = self.client.get("/api/oauth/gmail/callback", params={"state": current, "code": "code"}, follow_redirects=False)
            self.assertEqual(response.headers["location"], "/?connected=1")
            response = self.client.get("/api/oauth/gmail/callback", params={"state": current, "code": "code"}, follow_redirects=False)
            self.assertEqual(response.headers["location"], "/?connection_error=1")
            self.assertEqual(exchange.call_count, 1)

    def test_mailbox_oauth_callback_without_session_returns_to_login_without_code(self):
        self.login()
        start = self.client.post("/api/oauth/gmail/start", headers=self.headers).json()
        state = parse_qs(urlsplit(start["url"]).query)["state"][0]
        self.client.post("/api/logout", headers=self.headers).raise_for_status()
        with patch("mailhub.providers.oauth_exchange") as exchange:
            callback = self.client.get("/api/oauth/gmail/callback", params={"state": state, "code": "test-only"},
                                       follow_redirects=False)
            self.assertEqual(callback.status_code, 303)
            self.assertEqual(callback.headers["location"], "/?connection_error=1")
            exchange.assert_not_called()
        self.assertEqual(self.client.get("/api/accounts").status_code, 401)

    def test_mailbox_oauth_pending_grant_tracks_its_own_provider_settings(self):
        self.login()

        def start():
            response = self.client.post("/api/oauth/gmail/start", headers=self.headers)
            return parse_qs(urlsplit(response.json()["url"]).query)["state"][0]

        def finish(state):
            return self.client.get("/api/oauth/gmail/callback", params={"state": state, "code": "test-only"},
                                   follow_redirects=False).headers["location"]

        settings = {"sync_interval_seconds": 120, "sync_days": 7, "sync_limit": 50}
        with patch("mailhub.providers.oauth_exchange", return_value={"refresh_token": "fixture"}) as exchange, \
             patch("mailhub.providers.identify_oauth", return_value={"email": "a@example.test", "provider_uid": "a"}):
            stale = start()
            self.client.post("/api/settings", headers=self.headers, json={
                **settings, "google_client_id": "new-app", "google_client_secret": "new-secret"}).raise_for_status()
            self.assertEqual(finish(stale), "/?connection_error=1")
            exchange.assert_not_called()
            self.assertEqual(self.app.state.store.accounts(), [])
            current = start()
            self.client.post("/api/settings", headers=self.headers, json={
                **settings, "sync_days": 10, "microsoft_client_id": "ms-app"}).raise_for_status()
            self.assertEqual(finish(current), "/?connected=1")
            exchange.assert_called_once()

    def test_logout_during_provider_verification_prevents_saving_mailbox_credentials(self):
        def logout_and_return_identity(*_args):
            self.client.post("/api/logout", headers=self.headers).raise_for_status()
            return {"email": "fixture@example.test", "provider_uid": "fixture"}

        self.login()
        start = self.client.post("/api/oauth/gmail/start", headers=self.headers).json()
        state = parse_qs(urlsplit(start["url"]).query)["state"][0]
        with patch("mailhub.providers.oauth_exchange", return_value={"refresh_token": "fixture"}), \
             patch("mailhub.providers.identify_oauth", side_effect=logout_and_return_identity):
            callback = self.client.get("/api/oauth/gmail/callback", params={"state": state, "code": "fixture"},
                                       follow_redirects=False)
            self.assertEqual(callback.headers["location"], "/?connection_error=1")
        self.assertFalse(self.client.get("/api/session").json()["authenticated"])
        self.assertEqual(self.app.state.store.accounts(), [])

        self.login()
        with patch("mailhub.providers.probe_imap", side_effect=logout_and_return_identity):
            response = self.client.post("/api/accounts/imap", headers=self.headers, json={
                "host": "imap.example.test", "email": "fixture@example.test", "password": "fixture"})
            self.assertEqual(response.status_code, 401)
        self.assertEqual(self.app.state.store.accounts(), [])

    def test_foreign_or_wrong_provider_callback_cannot_consume_pending_login(self):
        self.login()
        owner = self.client.cookies.get("mailharbor_session")
        result = self.client.post("/api/oauth/gmail/start", headers=self.headers).json()
        state = parse_qs(urlsplit(result["url"]).query)["state"][0]

        def callback(provider):
            response = self.client.get(f"/api/oauth/{provider}/callback", params={"state": state, "code": "code"},
                                       follow_redirects=False)
            return response.headers["location"]

        self.client.cookies.clear()
        self.login()
        with patch("mailhub.providers.oauth_exchange", return_value={"refresh_token": "test-token"}) as exchange, \
             patch("mailhub.providers.identify_oauth", return_value={"email": "test@example.com", "provider_uid": "test"}):
            self.assertEqual(callback("gmail"), "/?connection_error=1")
            self.client.cookies.clear()
            self.client.cookies.set("mailharbor_session", owner)
            self.assertEqual(callback("microsoft"), "/?connection_error=1")
            exchange.assert_not_called()
            self.assertEqual(callback("gmail"), "/?connected=1")
            self.assertEqual(callback("gmail"), "/?connection_error=1")
            exchange.assert_called_once()

    def test_mailbox_reply_permission_is_bound_to_each_oauth_request(self):
        self.login()
        endpoint = "/api/oauth/gmail"
        pending = {}
        for allow in (False, True):
            start = self.client.post(endpoint + "/start", headers=self.headers, json={"allow_reply": allow})
            params = parse_qs(urlsplit(start.json()["url"]).query)
            self.assertEqual("https://www.googleapis.com/auth/gmail.send" in params["scope"][0].split(), allow)
            pending[allow] = params["state"][0]
        with patch("mailhub.providers.oauth_exchange", return_value={"refresh_token": "fixture"}) as exchange, \
             patch("mailhub.providers.identify_oauth", return_value={"email": "a@example.test", "provider_uid": "a"}):
            for allow in (True, False):
                callback = self.client.get(endpoint + "/callback", follow_redirects=False,
                                           params={"state": pending[allow], "code": "fixture", "allow_reply": not allow})
                self.assertEqual(callback.headers["location"], "/?connected=1")
                self.assertIs(exchange.call_args.kwargs["allow_reply"], allow)

    def test_multiple_mailboxes_per_oauth_provider_and_repeat_login(self):
        self.login()
        setup = {"sync_interval_seconds": 300, "sync_days": 30, "sync_limit": 200,
                 "microsoft_client_id": "ms-client", "microsoft_client_secret": "ms-secret"}
        self.assertEqual(self.client.post("/api/settings", json=setup, headers=self.headers).status_code, 200)
        store = self.app.state.store

        def start(provider):
            response = self.client.post(f"/api/oauth/{provider}/start", headers=self.headers)
            params = parse_qs(urlsplit(response.json()["url"]).query)
            self.assertIn("select_account", params["prompt"][0].split())
            return params["state"][0]

        def finish(provider, state, uid, renew=False):
            email = f"{uid}@example.test"
            profile = {"email": email, "sub": uid} if provider == "gmail" else {"mail": email, "id": uid}
            token = {"access_token": f"{provider}-{uid}-{'new' if renew else 'old'}"}
            if not renew:
                token["refresh_token"] = f"{provider}-{uid}-refresh"
            with patch("mailhub.providers._request_json", side_effect=[token, profile]):
                result = self.client.get(f"/api/oauth/{provider}/callback",
                                         params={"state": state, "code": "test-code"}, follow_redirects=False)
            self.assertEqual(result.headers["location"], "/?connected=1")

        for provider in ("gmail", "microsoft"):
            with self.subTest(provider=provider):
                first, second = start(provider), start(provider)
                self.assertNotEqual(first, second)
                finish(provider, second, "second")
                finish(provider, first, "first")
                ids = {a["email"]: a["id"] for a in store.accounts() if a["provider"] == provider}
                self.assertEqual(set(ids), {"first@example.test", "second@example.test"})
                finish(provider, start(provider), "first", renew=True)
                for uid, suffix in (("first", "new"), ("second", "old")):
                    credentials = store.account(ids[f"{uid}@example.test"])["credentials"]
                    self.assertEqual(credentials["access_token"], f"{provider}-{uid}-{suffix}")
                    self.assertEqual(credentials["refresh_token"], f"{provider}-{uid}-refresh")
        self.assertEqual(len(self.client.get("/api/accounts").json()["accounts"]), 4)

    def test_preset_host_cannot_diverge_from_sync_host(self):
        self.login()
        with patch("mailhub.providers.probe_imap") as probe:
            response = self.client.post("/api/accounts/imap", headers=self.headers,
                json={"provider": "icloud", "email": "a@example.com", "password": "app-password", "host": "attacker.example"})
            self.assertEqual(response.status_code, 400)
            probe.assert_not_called()

    def test_invalid_custom_imap_address_is_rejected_before_connecting(self):
        self.login()
        with patch("mailhub.providers._imap_open") as connect:
            for email in ("@example.test", "two@@example.test", "missing.domain@", "space here@example.test"):
                with self.subTest(email=email):
                    response = self.client.post("/api/accounts/imap", headers=self.headers, json={
                        "host": "imap.example.test", "email": email, "username": "fixture", "password": "fixture"})
                    self.assertEqual(response.status_code, 400)
            connect.assert_not_called()

    def test_netease_address_defaults_and_custom_override(self):
        self.login()
        catalog = {p["id"]: p for p in self.client.get("/api/providers").json()["providers"]}
        with patch("mailhub.providers._imap_open") as connect:
            for provider, domain in (("163", "163.com"), ("126", "126.com"), ("yeah", "yeah.net"),
                                     ("vip163", "vip.163.com"), ("vip126", "vip.126.com"), ("188", "188.com")):
                with self.subTest(domain=domain):
                    email = f"person@{domain.upper()}"
                    response = self.client.post("/api/accounts/imap", headers=self.headers,
                                                json={"email": email, "password": "fixture-code"})
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json()["account"]["provider"], provider)
                    self.assertEqual(catalog[provider]["email_domain"], domain)
                    self.assertEqual(connect.call_args.args[0], {"email": email, "username": email, "password": "fixture-code",
                                                                "host": f"imap.{domain}", "port": 993, "folder": "INBOX"})
            response = self.client.post("/api/accounts/imap", headers=self.headers,
                                        json={"provider": "custom", "email": "person@163.com", "host": "mail.example.test", "password": "fixture"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["account"]["provider"], "custom")
            self.assertEqual(connect.call_args.args[0]["host"], "mail.example.test")
        with patch("mailhub.providers.socket.getaddrinfo") as resolve:
            for email in ("person@163.com.example.test", "person@example.test@163.com", "@163.com"):
                response = self.client.post("/api/accounts/imap", headers=self.headers, json={"email": email, "password": "fixture"})
                self.assertEqual(response.status_code, 400, email)
            resolve.assert_not_called()

    def test_adding_another_imap_mailbox_uses_its_own_server_and_credentials(self):
        self.login()
        mailboxes = [
            ("qq", "legacy@qq.com", "", "imap.qq.com"),
            ("163", "second@163.com", "", "imap.163.com"),
            ("custom", "staff@example.test", "mail.example.test", "mail.example.test"),
        ]
        with patch("mailhub.providers._imap_open") as connect:
            for provider, email, host, expected_host in mailboxes:
                with self.subTest(provider=provider):
                    password = f"test-only-{provider}"
                    response = self.client.post("/api/accounts/imap", headers=self.headers,
                        json={"provider": provider, "email": email, "password": password, "host": host})
                    self.assertEqual(response.status_code, 200)
                    account = response.json()["account"]
                    self.assertEqual(account["provider"], provider)
                    verified = connect.call_args.args[0]
                    self.assertEqual((verified["host"], verified["username"], verified["password"]),
                                     (expected_host, email, password))
                    self.assertEqual(self.app.state.store.account(account["id"])["credentials"], verified)
        accounts = self.client.get("/api/accounts").json()["accounts"]
        self.assertEqual({(a["provider"], a["email"]) for a in accounts},
                         {(provider, email) for provider, email, _, _ in mailboxes})

    def test_settings_secret_retention_clearing_persistence_and_csrf(self):
        self.assertEqual(self.client.get("/api/settings").status_code, 401)
        self.login()
        payload = {"sync_interval_seconds": 120, "sync_days": 7, "sync_limit": 50,
                   "google_client_id": "new-client", "google_client_secret": "new-secret-keep-private"}
        self.assertEqual(self.client.post("/api/settings", json=payload).status_code, 403)
        response = self.client.post("/api/settings", headers=self.headers, json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("new-secret-keep-private", response.text)
        self.assertTrue(response.json()["google"]["secret_configured"])
        payload["google_client_secret"] = ""
        self.assertEqual(self.client.post("/api/settings", headers=self.headers, json=payload).status_code, 200)
        self.assertEqual(self.app.state.store.settings()["google_client_secret"], "new-secret-keep-private")
        from mailhub.app import create_app
        restarted = create_app(self.settings)
        self.assertEqual(restarted.state.settings.sync_days, 7)
        self.assertEqual(restarted.state.settings.google_client_secret, "new-secret-keep-private")
        payload["clear_google_secret"] = True
        response = self.client.post("/api/settings", headers=self.headers, json=payload)
        self.assertFalse(response.json()["google"]["secret_configured"])

    def test_settings_require_explicit_secret_decision_when_removing_client_id(self):
        self.login()
        settings = {"sync_interval_seconds": 120, "sync_days": 7, "sync_limit": 50}
        for update, expected in (({"google_client_id": " "}, 400), ({"clear_google_secret": "yes"}, 422),
                                 ({"clear_microsoft_secret": 1}, 422)):
            with self.subTest(update=update):
                response = self.client.post("/api/settings", headers=self.headers, json={**settings, **update})
                self.assertEqual(response.status_code, expected)
                self.assertEqual(self.app.state.settings, self.settings)
                self.assertEqual(self.app.state.store.settings(), {})
        response = self.client.post("/api/settings", headers=self.headers, json={
            **settings, "google_client_id": "", "clear_google_secret": True})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["google"]["secret_configured"])
        self.assertEqual(response.json()["google"]["client_id"], "")

    def test_settings_update_resyncs_a_busy_mailbox_once(self):
        self.login()
        store = self.app.state.store
        account = store.save_account("custom", {"provider_uid": "fixture", "email": "fixture@example.test"}, {})
        started, release, refreshed = threading.Event(), threading.Event(), threading.Event()
        ranges = []

        def fetch(provider, credentials, settings, *, limit, days, **kwargs):
            ranges.append((days, limit))
            if len(ranges) == 1:
                started.set()
                if not release.wait(5):
                    raise RuntimeError("Timed out waiting for settings update")
            else:
                refreshed.set()
            return [], credentials

        with patch("mailhub.providers.fetch_messages", side_effect=fetch), \
             patch.object(store, "all_account_ids", wraps=store.all_account_ids) as scan:
            response = self.client.post(f"/api/accounts/{account['id']}/sync", headers=self.headers)
            self.assertEqual(response.status_code, 202)
            try:
                self.assertTrue(started.wait(3))
                updated = {"sync_interval_seconds": 120, "sync_days": 7, "sync_limit": 50}
                self.client.post("/api/settings", headers=self.headers, json=updated).raise_for_status()
            finally:
                release.set()
            self.assertTrue(refreshed.wait(3))
            self.assertEqual(ranges, [(30, 200), (7, 50)])
            self.assertEqual(scan.call_count, 1)

    def test_rest_bearer_only_and_openapi_excludes_management(self):
        self.login()
        self.assertEqual(self.client.get("/v1/accounts").status_code, 401)
        token = self.client.post("/api/tokens", headers=self.headers, json={"name": "API"}).json()["token"]
        response = self.client.get("/v1/accounts", headers={"Authorization": "Bearer " + token})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["accounts"], [])
        self.assertEqual(self.client.get("/v1/status", headers={"Authorization": "bearer  " + token}).status_code, 200)
        self.assertEqual(self.client.get("/v1/status", headers={"Authorization": "Basic " + token}).status_code, 401)
        schema = self.client.get("/openapi.json").json()
        self.assertEqual(set(schema["paths"]), {"/v1/accounts", "/v1/status", "/v1/messages", "/v1/messages/{message_id}"})
        self.assertIn("MailHarborKey", schema["components"]["securitySchemes"])
        self.assertEqual(self.client.get("/api/settings", headers={"Authorization": "Bearer " + token}).status_code, 200)
        self.client.post("/api/logout", headers=self.headers)
        self.assertEqual(self.client.get("/api/settings", headers={"Authorization": "Bearer " + token}).status_code, 401)

    def test_setup_and_diagnostics_do_not_claim_external_connection(self):
        self.login()
        setup = self.client.get("/api/setup").json()
        self.assertFalse(setup["ready"])
        self.assertTrue(setup["ai"]["oauth_supported"])
        self.assertEqual(setup["counts"]["accounts"], 0)
        diagnostics = self.client.post("/api/diagnostics", headers=self.headers).json()
        self.assertTrue(any(c["id"] == "database" and c["status"] == "pass" for c in diagnostics["checks"]))
        self.assertIn("未驗證", next(c["detail"] for c in diagnostics["checks"] if c["id"] == "origin"))

    def test_unavailable_storage_preserves_settings_and_diagnostics_reports_failure(self):
        self.login()
        store = self.app.state.store
        payload = {"sync_interval_seconds": 120, "sync_days": 7, "sync_limit": 50}
        with patch.object(store, "save_settings", side_effect=sqlite3.OperationalError("private-path")):
            result = self.client.post("/api/settings", json=payload, headers=self.headers)
            self.assertEqual(result.status_code, 503)
            self.assertIsInstance(result.json()["detail"], str)
            self.assertNotIn("private-path", result.text)
            self.assertEqual(self.app.state.settings, self.settings)
        with patch.object(store, "db", side_effect=sqlite3.OperationalError("private-path")):
            result = self.client.post("/oauth/register", json={"redirect_uris": ["https://example.test/callback"]})
            self.assertEqual(result.status_code, 503)
            self.assertEqual(result.json(), {"error": "temporarily_unavailable"})
        with patch.object(store, "check_database", side_effect=sqlite3.DatabaseError("private-path")), \
             patch.object(store, "accounts") as accounts:
            result = self.client.post("/api/diagnostics", headers=self.headers)
            self.assertEqual(result.status_code, 200)
            self.assertNotIn("private-path", result.text)
            checks = {c["id"]: c["status"] for c in result.json()["checks"]}
            self.assertEqual(checks["database"], "fail")
            self.assertEqual(checks["google"], "pass")
            accounts.assert_not_called()

    def test_bearer_lookup_storage_outage_is_not_an_invalid_credential(self):
        headers = {"Authorization": "Bearer synthetic-token"}
        store = self.app.state.store
        oauth = self.app.state.oauth_server
        for method, path, source, lookup in (("GET", "/v1/accounts", store, "token_access"),
                                             ("POST", "/mcp", store, "token_access"),
                                             ("POST", "/mcp", oauth, "access_token_access")):
            with self.subTest(path=path, lookup=lookup), \
                 patch.object(source, lookup, side_effect=sqlite3.OperationalError("private-path")) as failed:
                result = self.client.request(method, path, headers=headers)
                failed.assert_called_once()
                self.assertEqual(result.status_code, 503)
                self.assertIsInstance(result.json()["detail"], str)
                self.assertNotIn("private-path", result.text)
                self.assertNotIn("www-authenticate", result.headers)
                self.assertEqual(result.headers["cache-control"], "no-store")
            self.assertEqual(self.client.request(method, path, headers=headers).status_code, 401)


if __name__ == "__main__":
    unittest.main()
