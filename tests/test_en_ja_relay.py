"""Unit tests for hermes-en-ja-relay plugin logic."""

from __future__ import annotations

import importlib.util
import os
import tempfile
import time
import unittest
from pathlib import Path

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
        self.mod._PROFILE_DIR = self.prof
        self.mod._DATA_DIR = self.prof / "plugin-data" / "en-ja-relay"
        self.mod._DB_PATH = self.mod._DATA_DIR / "history_map.sqlite3"
        (self.prof / "config.yaml").write_text("model:\n  default: test\n", encoding="utf-8")

    def tearDown(self) -> None:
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
        mp = self.mod._DATA_DIR / "main_prompt.md"
        tp = self.mod._DATA_DIR / "translator_prompt.md"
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
            "model": "qwen4",
            "messages": [
                {"role": "system", "content": "Base system prompt."},
                {"role": "user", "content": "質問です"},
                {"role": "assistant", "content": "テストの回答です。"},
                {"role": "user", "content": "続きを教えて"},
            ],
        }
        res = self.mod.on_llm_request(request=req, session_id="sess-1", api_call_count=1)
        self.assertIsNotNone(res)
        msgs = res["request"]["messages"]
        self.assertEqual(msgs[1]["content"], "質問です")
        self.assertEqual(msgs[2]["content"], "This is a test answer.")
        self.assertEqual(msgs[3]["content"], "続きを教えて")
        self.assertIn(self.mod._ENGLISH_RULE_MARKER, msgs[0]["content"])

    def test_translator_prompt_neutral_vs_custom(self) -> None:
        neutral = self.mod._build_translator_system_prompt({"target_language": "Japanese", "translator_prompt": ""})
        self.assertNotIn("追加の口調", neutral)
        custom = self.mod._build_translator_system_prompt(
            {"target_language": "Japanese", "translator_prompt": "丁寧な敬語で答えてください。"}
        )
        self.assertIn("追加の口調", custom)
        self.assertIn("丁寧な敬語で答えてください。", custom)

    def test_mtime_sync_prefers_newer_md_file(self) -> None:
        cfg_path = self.prof / "config.yaml"
        cfg_path.write_text(
            "plugins:\n  entries:\n    en-ja-relay:\n      settings:\n        translator_prompt: old-inline\n",
            encoding="utf-8",
        )
        self.mod._ensure_prompt_files()
        tp = self.mod._DATA_DIR / "translator_prompt.md"
        tp.write_text("newer-file-style", encoding="utf-8")
        now = time.time() + 5.0
        os.utime(tp, (now, now))
        eff = self.mod.load_effective_settings()
        self.assertEqual(eff["translator_prompt"], "newer-file-style")


if __name__ == "__main__":
    unittest.main()
