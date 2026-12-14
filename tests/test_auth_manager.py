"""
Regression tests for Phase 2:
AuthManager session consistency, atomic initial setup, bounded rate limiting,
trusted proxy validation, IPv6 authority parsing, and resilient cookie parsing.
"""

import json
import os
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch

from core.auth_manager import (
    MAX_RATE_LIMIT_KEYS,
    SESSION_COOKIE_NAME,
    AuthManager,
)


class TestAuthManager(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="camhub_auth_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_password_change_and_demotion_revoke_only_target_user_across_reload(self):
        am = AuthManager(base_dir=self.tmp_dir)
        am.set_user("alice", "AlicePass!123", role="admin")
        am.set_user("bob", "BobPass!1234", role="admin")

        ok_a, _, sess_a = am.authenticate_credentials("alice", "AlicePass!123", client_key="1.1.1.1")
        ok_b, _, sess_b = am.authenticate_credentials("bob", "BobPass!1234", client_key="1.1.1.2")
        self.assertTrue(ok_a and ok_b)

        # Password rotation revokes alice's session, leaves bob's intact
        am.set_user("alice", "AliceNewPass!99", role="admin")
        self.assertIsNone(am.verify_token(sess_a["token"]))
        self.assertIsNotNone(am.verify_token(sess_b["token"]))

        # Reload manager from disk: bob remains admin, alice old session stays invalid
        am_reloaded = AuthManager(base_dir=self.tmp_dir)
        self.assertIsNone(am_reloaded.verify_token(sess_a["token"]))
        bob_p = am_reloaded.verify_token(sess_b["token"])
        self.assertIsNotNone(bob_p)
        self.assertEqual(bob_p["role"], "admin")

        # Role demotion (admin -> viewer) revokes bob's admin session immediately and on disk
        am_reloaded.set_user("bob", "BobNewPass!99", role="viewer")
        self.assertIsNone(am_reloaded.verify_token(sess_b["token"]))

        am_reloaded2 = AuthManager(base_dir=self.tmp_dir)
        self.assertIsNone(am_reloaded2.verify_token(sess_b["token"]))
        ok_b2, _, sess_b2 = am_reloaded2.authenticate_credentials("bob", "BobNewPass!99", client_key="1.1.1.2")
        self.assertTrue(ok_b2)
        self.assertEqual(am_reloaded2.verify_token(sess_b2["token"])["role"], "viewer")

    def test_initial_setup_atomic_validation_collision_and_save_failure_retry(self):
        am = AuthManager(base_dir=self.tmp_dir)
        self.assertTrue(am.is_setup_required())
        with open(am.bootstrap_token_file, "r", encoding="utf-8") as f:
            boot_tok = f.read().strip()

        # 1. Invalid viewer_password must leave setup incomplete & retryable
        ok, status, _ = am.complete_initial_setup(
            bootstrap_token=boot_tok,
            admin_password="ValidAdminPass!1",
            admin_username="admin",
            viewer_password="short",
            client_key="127.0.0.1",
        )
        self.assertFalse(ok)
        self.assertEqual(status, 400)
        self.assertTrue(am.is_setup_required())
        self.assertTrue(os.path.exists(am.bootstrap_token_file))

        # 2. Collision when admin_username == "viewer" and viewer_password provided
        ok2, status2, _ = am.complete_initial_setup(
            bootstrap_token=boot_tok,
            admin_password="ValidAdminPass!1",
            admin_username="viewer",
            viewer_password="ValidViewerPass!1",
            client_key="127.0.0.1",
        )
        self.assertFalse(ok2)
        self.assertEqual(status2, 400)
        self.assertTrue(am.is_setup_required())

        # 3. Failed atomic save leaves memory and bootstrap token untouched
        with patch("core.auth_manager._atomic_write_json", side_effect=OSError("disk full")):
            ok3, status3, _ = am.complete_initial_setup(
                bootstrap_token=boot_tok,
                admin_password="ValidAdminPass!1",
                admin_username="admin",
                viewer_password="ValidViewerPass!1",
                client_key="127.0.0.1",
            )
        self.assertFalse(ok3)
        self.assertEqual(status3, 500)
        self.assertTrue(am.is_setup_required())
        self.assertTrue(os.path.exists(am.bootstrap_token_file))

        # 4. Subsequent valid setup succeeds atomically
        ok4, status4, payload = am.complete_initial_setup(
            bootstrap_token=boot_tok,
            admin_password="ValidAdminPass!1",
            admin_username="admin",
            viewer_password="ValidViewerPass!1",
            client_key="127.0.0.1",
        )
        self.assertTrue(ok4)
        self.assertEqual(status4, 200)
        self.assertEqual(payload["role"], "admin")
        self.assertFalse(am.is_setup_required())
        self.assertFalse(os.path.exists(am.bootstrap_token_file))

    def test_expired_session_verification_performs_zero_disk_writes(self):
        am = AuthManager(base_dir=self.tmp_dir, session_ttl_seconds=1)
        am.set_user("admin", "AdminPass!123", role="admin")
        ok, _, sess = am.authenticate_credentials("admin", "AdminPass!123", client_key="127.0.0.1")
        self.assertTrue(ok)

        # Force session expiry
        with am._lock:
            for s in am._sessions.values():
                s["expiresAt"] = int(time.time()) - 10

        with patch("core.auth_manager._atomic_write_json", side_effect=AssertionError("Must not write on verify_token")):
            self.assertIsNone(am.verify_token(sess["token"]))

    def test_proxy_trust_ipv6_origin_and_resilient_cookie_parsing(self):
        am = AuthManager(base_dir=self.tmp_dir)
        am.set_user("admin", "AdminPass!123", role="admin")
        _, _, sess = am.authenticate_credentials("admin", "AdminPass!123", client_key="127.0.0.1")
        tok = sess["token"]

        # Missing peer fails closed
        self.assertFalse(am.is_trusted_proxy_peer(None))
        self.assertFalse(am.is_trusted_proxy_peer(""))
        self.assertFalse(
            am.is_origin_allowed(
                "https://spoofed.example",
                {"Host": "localhost:3000", "X-Forwarded-Host": "spoofed.example"},
                client_ip=None,
            )
        )

        # Bracketed IPv6 loopback with and without port
        self.assertTrue(am.is_origin_allowed("http://[::1]:3000", {"Host": "127.0.0.1:3000"}, client_ip="::1"))
        self.assertTrue(am.is_origin_allowed("http://[::1]", {"Host": "localhost"}, client_ip="::1"))
        self.assertFalse(am.is_origin_allowed("http://[::1]:3000", {"Host": "localhost:9999"}, client_ip="::1"))

        # Unrelated malformed cookie alongside a valid session cookie must still authenticate
        p_ok = am.extract_request_principal({"Cookie": f"bad_cookie=[invalid value]; {SESSION_COOKIE_NAME}={tok}"})
        self.assertIsNotNone(p_ok)
        self.assertEqual(p_ok["username"], "admin")

        # Duplicate session cookies must be rejected
        p_dup = am.extract_request_principal({"Cookie": f"{SESSION_COOKIE_NAME}={tok}; {SESSION_COOKIE_NAME}=other"})
        self.assertIsNone(p_dup)

    def test_rate_limiter_memory_is_bounded_and_expires(self):
        am = AuthManager(base_dir=self.tmp_dir)
        base_t = 1_000_000.0
        with patch("core.auth_manager.time.time", return_value=base_t):
            for i in range(MAX_RATE_LIMIT_KEYS + 100):
                am._record_failed_attempt(f"10.0.{i // 256}.{i % 256}")
            self.assertLessEqual(len(am._login_attempts), MAX_RATE_LIMIT_KEYS + 1)

        # After window expires, old keys are pruned
        with patch("core.auth_manager.time.time", return_value=base_t + 120.0):
            self.assertTrue(am._check_rate_limit("10.0.0.1"))
            self.assertEqual(len(am._login_attempts), 0)


if __name__ == "__main__":
    unittest.main()
