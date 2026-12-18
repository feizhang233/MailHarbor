"""Synchronization regressions using a synthetic mailbox and mocked provider HTTP."""
import asyncio
import sqlite3
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, call, patch

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from mailhub.app import create_app
from mailhub.config import Settings
from mailhub.store import Store
from mailhub.sync import MailboxSync


class PollingRegressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_database_error_does_not_stop_future_sync_intervals(self):
        affected, healthy = ("owner", "affected"), ("member", "healthy")
        for operation in ("all_account_ids", "set_status"):
            with self.subTest(operation=operation):
                store = Mock(spec=Store)
                failure = sqlite3.OperationalError("locked /private/fixture.sqlite3")
                if operation == "all_account_ids":
                    store.all_account_ids.side_effect = [failure, [affected]]
                    expected = [call(*affected)]
                else:
                    store.all_account_ids.side_effect = [[affected, healthy], [affected]]
                    store.set_status.side_effect = [failure, None, None]
                    expected = [call(*healthy), call(*affected)]
                sync = MailboxSync(store, lambda: Settings(key="test", admin_hash="test"), None)
                # Advance one normal polling interval, then model service shutdown.
                ticks = [asyncio.TimeoutError(), asyncio.CancelledError()]
                with patch.object(sync._wakeup, "wait", side_effect=ticks) as wait, \
                     patch.object(sync, "_fetch_snapshot") as fetch, self.assertLogs("mailhub.sync") as logs:
                    with self.assertRaises(asyncio.CancelledError):
                        await sync._poll()
                    await asyncio.gather(*sync._tasks.values())
                self.assertEqual(wait.await_count, 2)
                self.assertCountEqual(fetch.call_args_list, expected)
                if operation == "set_status":
                    self.assertEqual([c.args[0] for c in store.set_status.call_args_list],
                                     ["affected", "healthy", "affected"])
                self.assertNotIn("/private/fixture", "".join(logs.output))


class SyncRegressionTests(unittest.TestCase):
    def test_reply_waiting_for_sync_rechecks_the_original_before_sending(self):
        from mailhub.replies import MailboxReplies, ReplyError
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory, Fernet.generate_key().decode())
            credentials = {"email": "fixture@example.test", "smtp_host": "smtp.example.test"}
            account = store.save_account("custom", {**credentials, "provider_uid": "fixture"}, credentials)
            store.replace_snapshot(account["id"], [{"remote_id": "message", "reply_recipients": ["sender@example.test"]}], credentials)
            message_id = store.search()["messages"][0]["id"]
            replies = MailboxReplies(store)
            lock = replies.account_lock(account["id"])
            waiting = threading.Event()

            def get_lock(account_id):
                waiting.set()
                return lock

            with patch.object(replies, "account_lock", side_effect=get_lock), patch("mailhub.providers.send_reply") as send, \
                 ThreadPoolExecutor(max_workers=1) as pool:
                with lock:
                    future = pool.submit(replies.submit, None, "owner", message_id, "fixture", "hello")
                    self.assertTrue(waiting.wait(3))
                    store.replace_snapshot(account["id"], [], credentials)
                with self.assertRaises(ReplyError) as problem:
                    future.result()
                self.assertEqual(problem.exception.status, 404)
                send.assert_not_called()

    def test_graph_pagination_failure_preserves_previous_snapshot_and_freshness(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(key=Fernet.generate_key().decode(), admin_hash="synthetic-test-hash",
                                data_dir=directory, microsoft_client_id="synthetic-client",
                                microsoft_client_secret="synthetic-secret")
            store = Store(directory, settings.key)
            credentials = {"access_token": "synthetic-access", "refresh_token": "synthetic-refresh",
                           "expires_at": time.time() + 3600}
            account = store.save_account("microsoft", {"email": "synthetic@example.com", "provider_uid": "synthetic"},
                                         credentials)
            store.replace_snapshot(account["id"], [{"remote_id": "previous", "received_at": "2026-10-01T00:00:00+00:00",
                                                     "subject": "Previous successful snapshot", "body": "Synthetic cached text"}],
                                   credentials, sync_days=7, sync_limit=50)
            previous = store.account(account["id"])
            next_url = "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages?$skiptoken=repeat"
            response = {"value": [], "@odata.nextLink": next_url}
            failed = threading.Event()
            set_status = store.set_status

            def record_status(account_id, status, error=None, generation=None, *, user_id):
                set_status(account_id, status, error, generation, user_id=user_id)
                if status == "error":
                    failed.set()

            app = create_app(settings, store)
            with patch("mailhub.providers._request_json", return_value=response) as request, \
                 patch.object(store, "set_status", side_effect=record_status), \
                 TestClient(app, base_url="http://localhost:8080"):
                self.assertTrue(failed.wait(3), "An incomplete provider response must mark sync as failed")
            current = store.account(account["id"])
            self.assertEqual(current["status"], "error")
            self.assertEqual(current["last_sync"], previous["last_sync"])
            self.assertEqual((current["snapshot_days"], current["snapshot_limit"]), (7, 50))
            self.assertEqual([m["remote_id"] for m in store.search()["messages"]], ["previous"])
            self.assertEqual(request.call_count, 2)


if __name__ == "__main__":
    unittest.main()
