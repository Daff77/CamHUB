"""
Regression tests for Phase 1:
- core.env_config (.env parsing, caching, same-dir fallback, explicit env precedence, isolation)
- core.camera_config (canonical-ID precedence, Windows/POSIX argv parsing, --rtsp extraction)
- core.credential_redaction (multi-@ passwords, array commands, query secrets, cross-module parity)
"""

import json
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from core.camera_config import get_rtsp_argument, parse_camera_command, resolve_camera
from core.credential_redaction import redact_text, sanitize_value
from core.env_config import load_dotenv_file, load_json_config_with_env


class TestConfigPrimitives(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="camhub_cfg_prim_")

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_dotenv_quoted_comments_literal_hash_and_same_dir_fallback(self):
        env_path = os.path.join(self.tmp_dir, ".env")
        cfg_path = os.path.join(self.tmp_dir, "services_config.json")
        with open(env_path, "w", encoding="utf-8") as f:
            f.write(
                "# Whole line comment\n"
                "export QUOTED_PASS=\"abc\\\"def #inside\" # trailing comment\n"
                "SINGLE_PASS='single #val' # trailing note\n"
                "UNQUOTED_HASH=rawPass #notacomment\n"
                "OVERRIDE_ME=from_dotenv\n"
            )
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "q": "${QUOTED_PASS}",
                    "s": "${SINGLE_PASS}",
                    "u": "${UNQUOTED_HASH}",
                    "o": "${OVERRIDE_ME}",
                },
                f,
            )

        with patch.dict(os.environ, {"OVERRIDE_ME": "from_process"}, clear=False):
            os.environ.pop("QUOTED_PASS", None)
            os.environ.pop("SINGLE_PASS", None)
            os.environ.pop("UNQUOTED_HASH", None)
            # Omit base_dir -> must find .env beside cfg_path
            loaded = load_json_config_with_env(cfg_path)

        self.assertEqual(loaded["q"], 'abc"def #inside')
        self.assertEqual(loaded["s"], "single #val")
        self.assertEqual(loaded["u"], "rawPass #notacomment")
        self.assertEqual(loaded["o"], "from_process")

    def test_cache_hits_invalidation_and_returned_config_isolation(self):
        env_path = os.path.join(self.tmp_dir, ".env")
        cfg_path = os.path.join(self.tmp_dir, "services_config.json")
        with open(env_path, "w", encoding="utf-8") as f:
            f.write("CAM_PASS=firstSecret\n")
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump({"cameras": [{"id": "c1", "pass": "${CAM_PASS}"}], "nested": {"k": "v"}}, f)

        # First load populates cache
        c1 = load_json_config_with_env(cfg_path, base_dir=self.tmp_dir)
        self.assertEqual(c1["cameras"][0]["pass"], "firstSecret")
        # Mutating returned config must not pollute subsequent calls
        c1["cameras"][0]["pass"] = "mutated"
        c1["nested"]["k"] = "mutated"

        # Second load with unchanged files uses cache without re-opening files
        with patch("builtins.open", side_effect=AssertionError("Unexpected disk reread on cache hit")):
            c2 = load_json_config_with_env(cfg_path, base_dir=self.tmp_dir)
        self.assertEqual(c2["cameras"][0]["pass"], "firstSecret")
        self.assertEqual(c2["nested"]["k"], "v")

        # Editing .env invalidates dotenv cache
        with open(env_path, "w", encoding="utf-8") as f:
            f.write("CAM_PASS=secondSecretUpdated\n")
        os.utime(env_path, ns=(os.stat(env_path).st_mtime_ns + 10_000_000, os.stat(env_path).st_mtime_ns + 10_000_000))
        c3 = load_json_config_with_env(cfg_path, base_dir=self.tmp_dir)
        self.assertEqual(c3["cameras"][0]["pass"], "secondSecretUpdated")

        # Deleting .env invalidates dotenv cache
        os.remove(env_path)
        c4 = load_json_config_with_env(cfg_path, base_dir=self.tmp_dir)
        self.assertEqual(c4["cameras"][0]["pass"], "${CAM_PASS}")

        # Explicit load_dotenv_file override behavior still works
        with open(env_path, "w", encoding="utf-8") as f:
            f.write("CAMHUB_TEST_EXPLICIT_VAR=val_from_file\n")
        with patch.dict(os.environ, {"CAMHUB_TEST_EXPLICIT_VAR": "val_initial"}, clear=False):
            load_dotenv_file(env_path, override=False)
            self.assertEqual(os.environ["CAMHUB_TEST_EXPLICIT_VAR"], "val_initial")
            load_dotenv_file(env_path, override=True)
            self.assertEqual(os.environ["CAMHUB_TEST_EXPLICIT_VAR"], "val_from_file")

    def test_camera_resolution_and_command_parsing(self):
        cfg = {
            "cameras": [
                {"id": "okam_1", "aliases": ["okam-3", "cam_target"], "name": "Alias Holder"},
                {"id": "cam_target", "aliases": [], "name": "Canonical Target"},
            ]
        }
        # Exact canonical ID must beat an earlier camera's alias
        resolved = resolve_camera(cfg, "cam_target")
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved["name"], "Canonical Target")
        self.assertEqual(resolve_camera(cfg, "okam-3")["id"], "okam_1")
        self.assertIsNone(resolve_camera(cfg, "missing"))

        # Quoted --rtsp followed by extra CLI flags
        cmd_str = 'python -u core/okam_adapter.py --rtsp "rtsp://admin:TestPass space@10.0.0.5:554/live" --port 8082'
        self.assertEqual(get_rtsp_argument(cmd_str), "rtsp://admin:TestPass space@10.0.0.5:554/live")
        self.assertEqual(
            get_rtsp_argument("python adapter.py --rtsp=rtsp://10.0.0.5/ch0 --host 127.0.0.1"),
            "rtsp://10.0.0.5/ch0",
        )

        # Structured array preserves multiword argument as a single slot
        arr = ["dotnet", "run", "--password", "my secret & | ^ pass", "--ip", "192.168.1.10"]
        self.assertEqual(parse_camera_command(arr), arr)
        self.assertEqual(
            get_rtsp_argument(["python", "--rtsp", "rtsp://u:TestPass@host/av0", "--port", "8082"]),
            "rtsp://u:TestPass@host/av0",
        )

    def test_credential_redaction_multi_at_and_arrays(self):
        raw = "rtsp://admin:TestP@ss@word!123@192.168.100.6:10554/tcp/av0_0?token=tok_secret_99"
        red = redact_text(raw)
        self.assertNotIn("TestP@ss", red)
        self.assertNotIn("word!123", red)
        self.assertNotIn("tok_secret_99", red)
        self.assertIn("rtsp://admin:***@192.168.100.6:10554/tcp/av0_0", red)

        san = sanitize_value({"cmd": ["dotnet", "run", "--password", "two words & secret", "--ip", "1.2.3.4"]})
        self.assertEqual(san["cmd"], ["dotnet", "run", "--password", "[REDACTED]", "--ip", "1.2.3.4"])

        from core.env_config import parse_dotenv_cached

        # Quoted Windows backslash preservation in .env, empty structured argument preservation, and sensitive container redaction
        win_env = os.path.join(self.tmp_dir, "win.env")
        with open(win_env, "w", encoding="utf-8") as f:
            f.write('WIN_PATH="C:\\Users\\daffa\\CamHUB" # trailing comment\n')
        parsed_win = parse_dotenv_cached(win_env)
        self.assertEqual(parsed_win["WIN_PATH"], "C:\\Users\\daffa\\CamHUB")

        self.assertEqual(parse_camera_command(["python", "a.py", "--empty", ""]), ["python", "a.py", "--empty", ""])

        san_list = sanitize_value({"tokens": ["tok_a", "tok_b"], "nested": {"secrets": ["s1"]}})
        self.assertEqual(san_list["tokens"], ["[REDACTED]", "[REDACTED]"])
        self.assertEqual(san_list["nested"]["secrets"], ["[REDACTED]"])


if __name__ == "__main__":
    unittest.main()
