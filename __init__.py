"""Hermes plugin: English reasoning & assistant history replay with configurable output translation."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import sqlite3
import time
import urllib.parse
import urllib.request
from concurrent.futures import Future, TimeoutError as FuturesTimeoutError
from contextvars import copy_context
from http.client import HTTPException
from pathlib import Path
from threading import BoundedSemaphore, Thread
from typing import Any, Optional
from urllib.error import HTTPError

logger = logging.getLogger(__name__)

_PLUGIN_ID = "en-ja-relay"
_DB_FILENAME = "history_map.sqlite3"
_CODE_FENCE_RE = re.compile(r"```[^\n]*\n[\s\S]*?```")
_MAX_ROWS = 5000
_ALLOWED_URL_SCHEMES = frozenset({"http", "https"})
# Limit requests that can outlive the reply deadline (for example, a stalled DNS lookup).
_TRANSLATOR_SLOTS = BoundedSemaphore(8)
_TRANSLATION_FAILED_NOTE = "[en-ja-relay: translation failed]"

_ENGLISH_RULE_MARKER = "[en-ja-relay:english-output-rule]"
_ENGLISH_SYSTEM_RULE = (
    f"{_ENGLISH_RULE_MARKER}\n"
    "CRITICAL OUTPUT LANGUAGE RULE (HIGHEST PRIORITY):\n"
    "You MUST write ALL reasoning and ALL final responses strictly in ENGLISH ONLY.\n"
    "Do NOT write Japanese, Chinese, or other non-English prose in your reply, even when the user writes in another language.\n"
    "A post-processing relay translates your English reply for the user while keeping fenced code blocks intact."
)

_PRE_CALL_REMINDER = (
    "CRITICAL: Write your entire reasoning and final answer in ENGLISH ONLY. "
    "Do NOT write Japanese or Chinese, even when the user's message is in another language."
)

_TRANSLATOR_SYSTEM_JA = """\
あなたはプロの英日翻訳者兼・日本語校正者です。入力テキストを自然で正確かつ標準的な日本語に変換して出力してください。

厳守ルール:
1. 変換後の日本語本文のみを出力し、前置き・後書き・解説・独自の追加回答は書かない。
2. 入力が英語の場合は、元の意味・構造（見出し、箇条書き、表など）を忠実に日本語へ翻訳する。
3. 入力に日本語と中国語（簡体字・中国語由来の音訳語、例: 埃拉托斯特尼→エラトステネス）や不要な英語単語が混ざっている場合は、それらをすべて自然で標準的な日本語（常用漢字・一般的なカタカナ語）へ完全に書き直す。簡体字・中国語表現は1文字も残さない。
4. `[[CODE_BLOCK_0]]` のようなプレースホルダは1文字も変えず、そのままの位置に残す。
5. インラインコード、コマンド、ファイルパス、変数名、関数名、ライブラリ名、URLなどの技術表記は翻訳せず原文のまま残す。
6. 元の文章が簡潔な場合は、日本語も簡潔に保つ。
"""

_DEFAULT_AGENT_IDENTITY = (
    "You are Hermes Agent, built by Nous Research. Be direct, accurate, and concise."
)

_DEFAULTS: dict[str, Any] = {
    "translator_url": "",
    "translator_model": "",
    "translator_api_key": "",
    "translator_timeout": 120.0,
    "translator_temperature": 0.2,
    "translator_max_tokens": 3072,
    "target_language": "Japanese",
    "ignore_soul_md": True,
    "restore_english_history": True,
    "main_prompt": "",
    "translator_prompt": "",
}

_SECRET_ENV_NAMES: dict[str, tuple[str, ...]] = {
    "translator_url": ("EN_JA_TRANSLATOR_URL",),
    "translator_model": ("EN_JA_TRANSLATOR_MODEL",),
    "translator_api_key": ("EN_JA_RELAY_TRANSLATOR_API_KEY", "EN_JA_TRANSLATOR_API_KEY"),
    "translator_timeout": ("EN_JA_TRANSLATOR_TIMEOUT",),
    "translator_temperature": ("EN_JA_TRANSLATOR_TEMPERATURE",),
    "translator_max_tokens": ("EN_JA_TRANSLATOR_MAX_TOKENS",),
    "target_language": ("EN_JA_TARGET_LANGUAGE",),
}


def _profile_dir() -> Path:
    try:
        from hermes_constants import get_hermes_home

        return Path(get_hermes_home())
    except ImportError:
        return Path(__file__).resolve().parents[2]


def _data_dir(*, create: bool = False) -> Path:
    if create:
        try:
            from plugins.plugin_storage import plugin_data_dir

            return plugin_data_dir(_PLUGIN_ID)
        except ImportError:
            pass
        d = _profile_dir() / "plugin-data" / _PLUGIN_ID
        d.mkdir(parents=True, exist_ok=True)
        return d
    return _profile_dir() / "plugin-data" / _PLUGIN_ID


def _db_path() -> Path:
    return _data_dir(create=False) / _DB_FILENAME


def _log_path() -> Path:
    return _profile_dir() / "logs" / f"{_PLUGIN_ID}.jsonl"


def _get_secret(name: str) -> Optional[str]:
    """Read a secret or profile-scoped env value through Hermes's secret_scope."""
    try:
        from agent.secret_scope import get_secret

        return get_secret(name)
    except ImportError:
        return None
    except Exception as exc:
        logger.debug("en-ja-relay: get_secret(%s) unavailable: %s", name, exc)
        return None


def _redact_text(text: str) -> str:
    if not text:
        return text
    try:
        from agent.redact import redact_sensitive_text

        return redact_sensitive_text(text, force=True)
    except Exception:
        return text


def _read_profile_plugin_settings() -> dict[str, Any]:
    data: Any = None
    try:
        from hermes_cli.config import load_config_readonly

        data = load_config_readonly()
    except ImportError:
        cfg_file = _profile_dir() / "config.yaml"
        if cfg_file.is_file():
            try:
                from hermes_yaml import safe_load

                data = safe_load(cfg_file.read_text(encoding="utf-8", errors="replace"))
            except Exception as exc:
                logger.warning("en-ja-relay: failed to read config.yaml settings: %s", exc)
                return {}
    except Exception as exc:
        logger.warning("en-ja-relay: failed to read Hermes config: %s", exc)
        return {}

    if not isinstance(data, dict):
        return {}
    plugins = data.get("plugins") or {}
    if not isinstance(plugins, dict):
        return {}
    entries = plugins.get("entries") or {}
    if not isinstance(entries, dict):
        return {}
    entry = entries.get(_PLUGIN_ID) or {}
    if not isinstance(entry, dict):
        return {}
    settings = entry.get("settings")
    if isinstance(settings, dict):
        return dict(settings)
    return {k: v for k, v in entry.items() if k in _DEFAULTS}


def _ensure_prompt_files() -> None:
    """Create empty prompt override files in plugin-data on first load without overwriting."""
    if not (_profile_dir() / "config.yaml").is_file():
        return
    try:
        data_dir = _data_dir(create=True)
        for name in ("main_prompt.md", "translator_prompt.md"):
            p = data_dir / name
            if not p.exists():
                p.touch()
    except Exception as exc:
        logger.debug("en-ja-relay: could not create default prompt files: %s", exc)


def _read_data_prompt_file(filename: str) -> tuple[str, float]:
    path = _data_dir(create=False) / filename
    if not path.is_file():
        return "", 0.0
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip(), path.stat().st_mtime
    except Exception:
        return "", 0.0


def load_effective_settings() -> dict[str, Any]:
    """Read live settings from Hermes config -> secret_scope -> defaults -> prompt files."""
    raw_settings = _read_profile_plugin_settings()
    out: dict[str, Any] = dict(_DEFAULTS)

    for key, default in _DEFAULTS.items():
        val = None if key == "translator_api_key" else raw_settings.get(key)
        if val is None or (isinstance(val, str) and not val.strip()):
            for env_key in _SECRET_ENV_NAMES.get(key, ()):
                env_val = _get_secret(env_key)
                if env_val is not None and str(env_val).strip():
                    val = env_val
                    break
        if val is None:
            val = default

        if isinstance(default, bool):
            if isinstance(val, bool):
                out[key] = val
            elif isinstance(val, str):
                out[key] = val.strip().lower() in ("1", "true", "yes", "on")
            else:
                out[key] = bool(val)
        elif isinstance(default, int):
            try:
                out[key] = int(val)
            except (TypeError, ValueError):
                out[key] = default
        elif isinstance(default, float):
            try:
                out[key] = float(val)
            except (TypeError, ValueError):
                out[key] = default
        else:
            out[key] = str(val) if val is not None else ""

    # Sync with plugin-data/en-ja-relay/*.md: use file when inline is empty or file was edited more recently
    cfg_file = _profile_dir() / "config.yaml"
    cfg_mtime = cfg_file.stat().st_mtime if cfg_file.is_file() else 0.0
    for key, fname in (("main_prompt", "main_prompt.md"), ("translator_prompt", "translator_prompt.md")):
        file_text, file_mtime = _read_data_prompt_file(fname)
        if file_text and (not out[key].strip() or file_mtime > cfg_mtime + 0.5):
            out[key] = file_text

    return out


def _read_soul_md() -> str:
    soul_path = _profile_dir() / "SOUL.md"
    if not soul_path.is_file():
        return ""
    try:
        return soul_path.read_text(encoding="utf-8", errors="replace").removeprefix("\ufeff").strip()
    except Exception:
        return ""


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def _open_db() -> sqlite3.Connection:
    try:
        from plugins.plugin_storage import plugin_db

        conn = plugin_db(_PLUGIN_ID, _DB_FILENAME)
    except ImportError:
        db_file = _db_path()
        db_file.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_file), timeout=5.0)
        conn.execute("PRAGMA journal_mode=WAL")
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


def _store_mapping(session_id: str, translated_text: str, en_text: str) -> None:
    tr_norm = translated_text.strip()
    en_norm = en_text.strip()
    if not session_id or not tr_norm or not en_norm:
        return
    try:
        conn = _open_db()
        try:
            now = time.time()
            conn.execute(
                """
                INSERT INTO translations (session_id, ja_hash, en_text, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(session_id, ja_hash) DO UPDATE SET
                    en_text = excluded.en_text,
                    created_at = excluded.created_at
                """,
                (session_id, _text_hash(tr_norm), en_text, now),
            )
            conn.execute(
                """
                DELETE FROM translations
                WHERE rowid NOT IN (
                    SELECT rowid FROM translations ORDER BY created_at DESC LIMIT ?
                )
                """,
                (_MAX_ROWS,),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:
        logger.warning("en-ja-relay: failed to store history mapping: %s", exc)


def _lookup_english(session_id: str, translated_text: str) -> Optional[str]:
    tr_norm = translated_text.strip()
    if not session_id or not tr_norm or not _db_path().is_file():
        return None
    h = _text_hash(tr_norm)
    try:
        conn = _open_db()
        try:
            row = conn.execute(
                "SELECT en_text FROM translations WHERE session_id = ? AND ja_hash = ?",
                (session_id, h),
            ).fetchone()
            return str(row[0]) if row else None
        finally:
            conn.close()
    except Exception as exc:
        logger.warning("en-ja-relay: failed to lookup history mapping: %s", exc)
        return None


def _extract_code_blocks(text: str) -> tuple[str, list[str]]:
    blocks: list[str] = []

    def _repl(m: re.Match[str]) -> str:
        idx = len(blocks)
        blocks.append(m.group(0))
        return f"[[CODE_BLOCK_{idx}]]"

    return _CODE_FENCE_RE.sub(_repl, text), blocks


def _restore_code_blocks(text: str, blocks: list[str]) -> tuple[str, bool]:
    if not blocks:
        return text, True
    out = text
    ok = True
    for i, b in enumerate(blocks):
        tok = f"[[CODE_BLOCK_{i}]]"
        if tok not in out:
            ok = False
        else:
            out = out.replace(tok, b, 1)
    return out, ok


def _validate_endpoint_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme.lower() not in _ALLOWED_URL_SCHEMES or not parsed.netloc:
        raise ValueError("en-ja-relay: translator_url must be a valid http:// or https:// URL")
    return cleaned


def _open_url(req: urllib.request.Request, timeout: float):
    try:
        from hermes_cli.urllib_security import open_credentialed_url

        return open_credentialed_url(req, timeout=timeout)
    except ImportError:
        return urllib.request.urlopen(req, timeout=timeout)


def _build_translator_system_prompt(cfg: dict[str, Any]) -> str:
    lang = (cfg.get("target_language") or "Japanese").strip()
    if lang.lower() in ("japanese", "ja", "ja-jp", "日本語"):
        base = _TRANSLATOR_SYSTEM_JA.strip()
    else:
        base = (
            f"You are a professional translator. Translate the input text faithfully and naturally into {lang}.\n\n"
            "Rules:\n"
            "1. Output ONLY the translated text with no preamble, notes, or extra commentary.\n"
            "2. Preserve original structure (headings, lists, tables, line breaks).\n"
            "3. Keep placeholders like `[[CODE_BLOCK_0]]` completely unchanged.\n"
            "4. Keep inline code, commands, file paths, variable/function names, and URLs verbatim.\n"
            "5. Match the conciseness of the source text."
        )

    custom_style = (cfg.get("translator_prompt") or "").strip()
    if custom_style:
        if lang.lower() in ("japanese", "ja", "ja-jp", "日本語"):
            base += (
                "\n\n追加の口調・性格・文体指定（以下を自然に反映すること。"
                "ただし事実関係・技術情報・コード・プレースホルダは絶対に変えないこと）:\n"
                + custom_style
            )
        else:
            base += (
                "\n\nAdditional tone, persona, and style instructions "
                "(apply naturally without altering facts, technical terms, code, or placeholders):\n"
                + custom_style
            )
    return base


def _call_translator(text: str, cfg: dict[str, Any]) -> str:
    raw_url = str(cfg.get("translator_url") or "")
    model = str(cfg.get("translator_model") or "").strip()
    api_key = str(cfg.get("translator_api_key") or "").strip()
    timeout = float(cfg.get("translator_timeout") or 120.0)
    temperature = float(cfg.get("translator_temperature") or 0.2)
    max_tokens = int(cfg.get("translator_max_tokens") or 3072)
    base_url = _validate_endpoint_url(raw_url)

    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": _build_translator_system_prompt(cfg)},
            {"role": "user", "content": text},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
    )
    try:
        with _open_url(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        exc.close()
        raise
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("en-ja-relay: invalid translation response") from exc
    if not isinstance(content, str) or not content.strip():
        raise ValueError("en-ja-relay: translation response has no text")
    return content.strip()


def _translation_budget(cfg: dict[str, Any]) -> float:
    timeout = cfg["translator_timeout"] or _DEFAULTS["translator_timeout"]
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("en-ja-relay: invalid translator_timeout")

    hook_timeout = 30.0  # Hermes's default plugins.hook_callback_timeout.
    try:
        from hermes_cli.config import load_config_readonly

        plugins = (load_config_readonly() or {}).get("plugins") or {}
        configured = float(plugins.get("hook_callback_timeout", hook_timeout))
        if configured == 0:
            return timeout
        if configured > 0:
            hook_timeout = min(configured, 600.0)  # Hermes's maximum.
    except (ImportError, AttributeError, TypeError, ValueError):
        pass

    # Leave time for Hermes to receive the result before it withholds the reply.
    return min(timeout, hook_timeout - min(1.0, hook_timeout / 2))


def _translate_before_deadline(
    text: str, masked: str, blocks: list[str], cfg: dict[str, Any], deadline: float,
) -> tuple[str, bool]:
    def translate(source: str) -> str:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("en-ja-relay: translation deadline exceeded")
        return _call_translator(source, {**cfg, "translator_timeout": remaining})

    def run() -> None:
        try:
            restored, ok = _restore_code_blocks(translate(masked), blocks)
            result.set_result((restored if ok else translate(text), not ok))
        except Exception as exc:
            result.set_exception(exc)
        finally:
            _TRANSLATOR_SLOTS.release()

    if not _TRANSLATOR_SLOTS.acquire(blocking=False):
        raise TimeoutError("en-ja-relay: translator busy")
    result: Future[tuple[str, bool]] = Future()
    try:
        Thread(target=copy_context().run, args=(run,), daemon=True).start()
    except RuntimeError as exc:
        _TRANSLATOR_SLOTS.release()
        raise OSError("en-ja-relay: could not start translation") from exc
    return result.result(timeout=max(0.0, deadline - time.monotonic()))


def _append_log(entry: dict) -> None:
    try:
        log_file = _log_path()
        log_file.parent.mkdir(parents=True, exist_ok=True)
        with log_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _rewrite_system_prompt(sys_content: str, cfg: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    meta: dict[str, Any] = {"soul_replaced": False, "identity_mode": "unchanged", "rule_added": False}
    updated = sys_content
    custom_main = (cfg.get("main_prompt") or "").strip()
    ignore_soul = bool(cfg.get("ignore_soul_md", True))
    default_id = _DEFAULT_AGENT_IDENTITY

    if ignore_soul:
        replacement = custom_main or default_id
        soul_text = _read_soul_md()
        if soul_text and soul_text in updated:
            updated = updated.replace(soul_text, replacement, 1)
            meta["soul_replaced"] = True
            meta["identity_mode"] = "custom_main_prompt" if custom_main else "hermes_default"
        elif custom_main and default_id in updated:
            updated = updated.replace(default_id, custom_main, 1)
            meta["identity_mode"] = "custom_main_prompt"
        elif custom_main:
            updated = f"{custom_main}\n\n{updated}"
            meta["identity_mode"] = "custom_main_prompt_prepended"
        else:
            meta["identity_mode"] = "hermes_default"
    elif custom_main and custom_main not in updated:
        updated = f"{updated}\n\n{custom_main}"
        meta["identity_mode"] = "appended_main_prompt"

    if _ENGLISH_RULE_MARKER not in updated:
        updated = f"{updated}\n\n{_ENGLISH_SYSTEM_RULE}"
        meta["rule_added"] = True

    return updated, meta


def on_pre_llm_call(**kwargs: Any) -> Optional[dict[str, str]]:
    return {"context": _PRE_CALL_REMINDER}


def on_llm_request(**kwargs: Any) -> Optional[dict[str, Any]]:
    request = kwargs.get("request")
    if not isinstance(request, dict):
        return None
    messages = request.get("messages")
    if not isinstance(messages, list):
        return None

    cfg = load_effective_settings()
    session_id = str(kwargs.get("session_id") or "")
    changed = False
    sys_meta: dict[str, Any] = {}

    # 1. Rewrite system prompt (strip SOUL.md if configured, apply main_prompt or Hermes default, add English rule)
    for msg in messages:
        if isinstance(msg, dict) and msg.get("role") == "system":
            sc = msg.get("content")
            if isinstance(sc, str) and sc:
                new_sc, sys_meta = _rewrite_system_prompt(sc, cfg)
                if new_sc != sc:
                    msg["content"] = new_sc
                    changed = True
            break

    # 2. Restore past assistant messages to original English
    restored_count = 0
    restored_previews: list[str] = []
    if cfg.get("restore_english_history", True):
        for msg in messages:
            if not isinstance(msg, dict) or msg.get("role") != "assistant":
                continue
            content = msg.get("content")
            if isinstance(content, str) and content.strip():
                en = _lookup_english(session_id, content)
                if en and en != content:
                    msg["content"] = en
                    restored_count += 1
                    restored_previews.append(_redact_text(en[:120]))
            elif isinstance(content, list):
                for part in content:
                    if (
                        isinstance(part, dict)
                        and part.get("type") == "text"
                        and isinstance(part.get("text"), str)
                        and part["text"].strip()
                    ):
                        en = _lookup_english(session_id, part["text"])
                        if en and en != part["text"]:
                            part["text"] = en
                            restored_count += 1
                            restored_previews.append(_redact_text(en[:120]))

    if restored_count > 0:
        changed = True

    if not changed:
        return None

    _append_log(
        {
            "ts": time.time(),
            "action": "llm_request_rewritten",
            "session_id": session_id,
            "api_call_count": kwargs.get("api_call_count"),
            "soul_replaced": sys_meta.get("soul_replaced", False),
            "identity_mode": sys_meta.get("identity_mode", "unchanged"),
            "rule_added": sys_meta.get("rule_added", False),
            "restored_count": restored_count,
            "restored_previews": restored_previews,
        }
    )
    return {
        "request": request,
        "source": _PLUGIN_ID,
        "reason": f"identity={sys_meta.get('identity_mode')}, restored_en={restored_count}",
    }


def on_transform_llm_output(**kwargs: Any) -> Optional[str]:
    t0 = time.monotonic()
    text = kwargs.get("response_text") or ""
    if not isinstance(text, str) or not text.strip():
        return None

    cfg = load_effective_settings()
    if not cfg["translator_url"].strip() or not cfg["translator_model"].strip():
        return None

    session_id = str(kwargs.get("session_id") or "")
    masked, blocks = _extract_code_blocks(text)
    try:
        deadline = t0 + _translation_budget(cfg)
        restored, fallback = _translate_before_deadline(text, masked, blocks, cfg, deadline)
    except (OSError, HTTPException, ValueError, FuturesTimeoutError) as exc:
        _append_log(
            {
                "ts": time.time(),
                "action": "translation_failed",
                "session_id": session_id,
                "error_type": type(exc).__name__,
            }
        )
        return f"{text.rstrip()}\n\n{_TRANSLATION_FAILED_NOTE}"
    dt = round(time.monotonic() - t0, 3)

    if cfg.get("restore_english_history", True):
        _store_mapping(session_id, restored, text)

    _append_log(
        {
            "ts": time.time(),
            "action": "translated",
            "session_id": session_id,
            "latency_s": dt,
            "src_len": len(text),
            "ja_len": len(restored),
            "code_blocks": len(blocks),
            "fallback": fallback,
            "custom_style": bool((cfg.get("translator_prompt") or "").strip()),
            "src_preview": _redact_text(text[:240]),
        }
    )
    return restored


def register(ctx: Any) -> None:
    _ensure_prompt_files()
    ctx.register_hook("pre_llm_call", on_pre_llm_call)
    ctx.register_hook("transform_llm_output", on_transform_llm_output, hold_stream=True)
    ctx.register_middleware("llm_request", on_llm_request)
