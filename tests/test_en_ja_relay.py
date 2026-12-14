"""Unit tests for hermes-en-ja-relay plugin logic."""

from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import time
import unittest
from http.client import IncompleteRead
from pathlib import Path
from threading import Event
from unittest import mock
from urllib.error import HTTPError, URLError

_REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_plugin_module():
    spec = importlib.util.spec_from_file_location("en_ja_relay_plugin", str(_REPO_ROOT / "__init__.py"))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestEnJaRelay(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = _load_plugin_module()
        self.tmp = tempfile.TemporaryDirectory()
        self.prof = Path(self.tmp.name)
        (self.prof / "config.yaml").write_text("model:\n  default: test\n", encoding="utf-8")

        self._patches = [
            mock.patch.object(self.mod, "_profile_dir", return_value=self.prof),
            mock.patch.object(self.mod, "_get_secret", return_value=None),
            mock.patch.object(
                self.mod,
                "_data_dir",
                side_effect=self._fake_data_dir,
            ),
            mock.patch.object(
                self.mod,
                "_open_db",
                side_effect=self._fake_open_db,
            ),
        ]
        for p in self._patches:
            p.start()

    def _fake_data_dir(self, *, create: bool = False) -> Path:
        d = self.prof / "plugin-data" / "en-ja-relay"
        if create:
            d.mkdir(parents=True, exist_ok=True)
        return d

    def _fake_open_db(self):
        import sqlite3

        db_file = self._fake_data_dir(create=True) / "history_map.sqlite3"
        conn = sqlite3.connect(str(db_file), timeout=5.0)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS translations (
                session_id TEXT NOT NULL,
                ja_hash TEXT NOT NULL,
                en_text TEXT NOT NULL,
                created_at REAL NOT NULL,
                PRIMARY KEY (session_id, ja_hash)
            )
            """
        )
        return conn

    def tearDown(self) -> None:
        for p in reversed(self._patches):
            p.stop()
        self.tmp.cleanup()

    def test_code_block_mask_and_restore(self) -> None:
        src = "Here is code:\n\n```python\ndef add(a, b):\n    return a + b\n```\n\nDone."
        masked, blocks = self.mod._extract_code_blocks(src)
        self.assertEqual(len(blocks), 1)
        self.assertIn("[[CODE_BLOCK_0]]", masked)
        self.assertNotIn("def add", masked)
        restored, ok = self.mod._restore_code_blocks("コードはこちらです:\n\n[[CODE_BLOCK_0]]\n\n完了。", blocks)
        self.assertTrue(ok)
        self.assertIn("def add(a, b):", restored)
        self.assertNotIn("[[CODE_BLOCK_0]]", restored)

    def test_ensure_prompt_files_creates_empty_without_overwrite(self) -> None:
        self.mod._ensure_prompt_files()
        data_dir = self.prof / "plugin-data" / "en-ja-relay"
        mp = data_dir / "main_prompt.md"
        tp = data_dir / "translator_prompt.md"
        self.assertTrue(mp.is_file())
        self.assertTrue(tp.is_file())
        self.assertEqual(mp.read_text(encoding="utf-8"), "")
        self.assertEqual(tp.read_text(encoding="utf-8"), "")

        tp.write_text("丁寧な日本語で答えてください。", encoding="utf-8")
        self.mod._ensure_prompt_files()
        self.assertEqual(tp.read_text(encoding="utf-8"), "丁寧な日本語で答えてください。")

    def test_soul_override_and_english_rule(self) -> None:
        soul = "常に日本語で話してください。"
        (self.prof / "SOUL.md").write_text(soul, encoding="utf-8")
        sys_prompt = f"{soul}\n\n# Tools\nYou have terminal access."
        rewritten, meta = self.mod._rewrite_system_prompt(sys_prompt, {"ignore_soul_md": True, "main_prompt": ""})
        self.assertTrue(meta["soul_replaced"])
        self.assertEqual(meta["identity_mode"], "hermes_default")
        self.assertTrue(meta["rule_added"])
        self.assertNotIn(soul, rewritten)
        self.assertIn("# Tools", rewritten)
        self.assertIn(self.mod._ENGLISH_RULE_MARKER, rewritten)

    def test_history_store_and_llm_request_restore(self) -> None:
        self.mod._store_mapping("sess-1", "テストの回答です。", "This is a test answer.")
        req = {
            "model": "test-model",
            "messages": [
                {"role": "system", "content": "Base system prompt."},
                {"role": "user", "content": "質問です"},
                {"role": "assistant", "content": "テストの回答です。"},
                {"role": "user", "content": "続きを教えて"},
            ],
        }
        with mock.patch.object(self.mod, "_read_profile_plugin_settings", return_value={}):
            res = self.mod.on_llm_request(request=req, session_id="sess-1", api_call_count=1)
        self.assertIsNotNone(res)
        msgs = res["request"]["messages"]
        self.assertEqual(msgs[1]["content"], "質問です")
        self.assertEqual(msgs[2]["content"], "This is a test answer.")
        self.assertEqual(msgs[3]["content"], "続きを教えて")
        self.assertIn(self.mod._ENGLISH_RULE_MARKER, msgs[0]["content"])

    def test_history_lookup_is_scoped_to_session(self) -> None:
        translated = "了解しました。"
        self.mod._store_mapping("session-a", translated, "Understood.")
        self.mod._store_mapping("session-b", translated, "Got it.")
        self.mod._store_mapping("", translated, "OK.")

        self.assertEqual(self.mod._lookup_english("session-a", translated), "Understood.")
        self.assertEqual(self.mod._lookup_english("session-b", translated), "Got it.")
        self.assertIsNone(self.mod._lookup_english("session-c", translated))
        self.assertIsNone(self.mod._lookup_english("", translated))

    def test_transform_passes_through_when_translator_is_unconfigured(self) -> None:
        for url, model in (("", ""), (" ", "translator"), ("http://localhost/v1", " ")):
            with (
                self.subTest(url=url, model=model),
                mock.patch.object(
                    self.mod,
                    "_read_profile_plugin_settings",
                    return_value={"translator_url": url, "translator_model": model},
                ),
                mock.patch.object(self.mod, "_call_translator") as translate,
            ):
                self.assertIsNone(self.mod.on_transform_llm_output(response_text="Original reply."))
                translate.assert_not_called()

    def test_transform_returns_original_on_translator_errors(self) -> None:
        original = "Original reply.\n\n```python\nprint('hi')\n```\n"
        expected = f"{original.rstrip()}\n\n{self.mod._TRANSLATION_FAILED_NOTE}"
        settings = {"translator_url": "http://localhost/v1", "translator_model": "translator"}
        invalid_responses = (
            b"<html>Error</html>",
            b'{"error": {"message": "failed"}}',
            b'{"choices": []}',
            b'{"choices": [{"message": null}]}',
            b'{"choices": [{"message": {"content": 42}}]}',
            b'{"choices": [{"message": {"content": " "}}]}',
        )
        for payload in invalid_responses:
            with self.subTest(payload=payload):
                with (
                    mock.patch.object(self.mod, "_read_profile_plugin_settings", return_value=settings),
                    mock.patch.object(self.mod, "_open_url") as open_url,
                    mock.patch.object(self.mod, "_store_mapping") as store_mapping,
                ):
                    open_url.return_value.__enter__.return_value.read.return_value = payload
                    self.assertEqual(self.mod.on_transform_llm_output(response_text=original), expected)
                    store_mapping.assert_not_called()

        network_errors = (
            URLError("offline"),
            HTTPError("http://localhost/v1", 503, "Unavailable", {}, None),
            TimeoutError(),
            IncompleteRead(b""),
        )
        for error in network_errors:
            with (
                self.subTest(error=error),
                mock.patch.object(self.mod, "_read_profile_plugin_settings", return_value=settings),
                mock.patch.object(self.mod, "_open_url", side_effect=error),
            ):
                self.assertEqual(self.mod.on_transform_llm_output(response_text=original), expected)

        class LegacyFuturesTimeout(Exception):
            pass

        with (
            mock.patch.object(self.mod, "_read_profile_plugin_settings", return_value=settings),
            mock.patch.object(self.mod, "FuturesTimeoutError", LegacyFuturesTimeout),
            mock.patch.object(self.mod, "_translate_before_deadline", side_effect=LegacyFuturesTimeout()),
        ):
            self.assertEqual(self.mod.on_transform_llm_output(response_text=original), expected)

    def test_transform_returns_original_on_retry_error(self) -> None:
        original = "Example:\n\n```python\nprint('hi')\n```"
        expected = f"{original.rstrip()}\n\n{self.mod._TRANSLATION_FAILED_NOTE}"
        settings = {"translator_url": "http://localhost/v1", "translator_model": "translator"}
        with (
            mock.patch.object(self.mod, "_read_profile_plugin_settings", return_value=settings),
            mock.patch.object(
                self.mod, "_call_translator", side_effect=["例です。", URLError("offline")],
            ) as translate,
            mock.patch.object(self.mod, "_store_mapping") as store_mapping,
        ):
            self.assertEqual(self.mod.on_transform_llm_output(response_text=original), expected)
            self.assertEqual(translate.call_count, 2)
            store_mapping.assert_not_called()

    def test_transform_returns_original_before_stalled_request_finishes(self) -> None:
        release = Event()
        finished = Event()
        original = "Original reply."
        expected = f"{original.rstrip()}\n\n{self.mod._TRANSLATION_FAILED_NOTE}"
        settings = {"translator_url": "http://localhost/v1", "translator_model": "translator"}

        def stalled_request(*args, **kwargs):
            try:
                release.wait(5)
                return "翻訳結果。"
            finally:
                finished.set()

        with (
            mock.patch.object(self.mod, "_read_profile_plugin_settings", return_value=settings),
            mock.patch.object(self.mod, "_translation_budget", return_value=0.25),
            mock.patch.object(self.mod, "_call_translator", side_effect=stalled_request),
            mock.patch.object(self.mod, "_store_mapping") as store_mapping,
        ):
            try:
                self.assertEqual(self.mod.on_transform_llm_output(response_text=original), expected)
                self.assertFalse(finished.is_set())
                store_mapping.assert_not_called()
            finally:
                release.set()
                self.assertTrue(finished.wait(2))

    def test_transform_preserves_code_and_stores_translation_on_success(self) -> None:
        code = "```python\nprint('hi')\n```"
        original = f"Example:\n\n{code}"
        settings = {"translator_url": "http://localhost/v1", "translator_model": "translator"}
        with (
            mock.patch.object(self.mod, "_read_profile_plugin_settings", return_value=settings),
            mock.patch.object(self.mod, "_open_url") as open_url,
        ):
            response = {"choices": [{"message": {"content": "例です。\n\n[[CODE_BLOCK_0]]"}}]}
            open_url.return_value.__enter__.return_value.read.return_value = json.dumps(response).encode("utf-8")
            translated = self.mod.on_transform_llm_output(response_text=original, session_id="session-a")
        self.assertEqual(translated, f"例です。\n\n{code}")
        self.assertEqual(self.mod._lookup_english("session-a", translated), original)

    def test_translator_prompt_neutral_vs_custom(self) -> None:
        neutral = self.mod._build_translator_system_prompt({"target_language": "Japanese", "translator_prompt": ""})
        self.assertNotIn("追加の口調", neutral)
        custom = self.mod._build_translator_system_prompt(
            {"target_language": "Japanese", "translator_prompt": "丁寧な敬語で答えてください。"}
        )
        self.assertIn("追加の口調", custom)
        self.assertIn("丁寧な敬語で答えてください。", custom)

    def test_mtime_sync_prefers_newer_md_file(self) -> None:
        self.mod._ensure_prompt_files()
        tp = self.prof / "plugin-data" / "en-ja-relay" / "translator_prompt.md"
        tp.write_text("newer-file-style", encoding="utf-8")
        now = time.time() + 5.0
        os.utime(tp, (now, now))
        with mock.patch.object(
            self.mod,
            "_read_profile_plugin_settings",
            return_value={"translator_prompt": "old-inline"},
        ):
            eff = self.mod.load_effective_settings()
        self.assertEqual(eff["translator_prompt"], "newer-file-style")

    def test_secret_comes_only_from_secret_scope_not_dotenv_file(self) -> None:
        (self.prof / ".env").write_text("EN_JA_RELAY_TRANSLATOR_API_KEY=leaked-from-file\n", encoding="utf-8")
        with mock.patch.object(self.mod, "_read_profile_plugin_settings", return_value={}):
            eff = self.mod.load_effective_settings()
        self.assertEqual(eff["translator_api_key"], "")

        with (
            mock.patch.object(self.mod, "_read_profile_plugin_settings", return_value={}),
            mock.patch.object(
                self.mod,
                "_get_secret",
                side_effect=lambda name: "scoped-key" if name == "EN_JA_RELAY_TRANSLATOR_API_KEY" else None,
            ),
        ):
            eff2 = self.mod.load_effective_settings()
        self.assertEqual(eff2["translator_api_key"], "scoped-key")

    def test_validate_endpoint_url_rejects_non_http_schemes(self) -> None:
        self.assertEqual(
            self.mod._validate_endpoint_url("http://127.0.0.1:8002/v1/"),
            "http://127.0.0.1:8002/v1",
        )
        self.assertEqual(
            self.mod._validate_endpoint_url("https://api.example.com/v1"),
            "https://api.example.com/v1",
        )
        with self.assertRaises(ValueError):
            self.mod._validate_endpoint_url("file:///etc/passwd")
        with self.assertRaises(ValueError):
            self.mod._validate_endpoint_url("ftp://example.com/v1")
        with self.assertRaises(ValueError):
            self.mod._validate_endpoint_url("not-a-url")


if __name__ == "__main__":
    unittest.main()
