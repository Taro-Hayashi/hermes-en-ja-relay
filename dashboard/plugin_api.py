"""Hermes Dashboard API routes for en-ja-relay (mounted at /api/plugins/en-ja-relay/)."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body

router = APIRouter()

_PLUGIN_ID = "en-ja-relay"
_PLUGIN_DIR = Path(__file__).resolve().parents[1]
_PROFILE_DIR = Path(__file__).resolve().parents[3]
_DATA_DIR = _PROFILE_DIR / "plugin-data" / _PLUGIN_ID
_DB_PATH = _DATA_DIR / "history_map.sqlite3"
_LOG_PATH = _PROFILE_DIR / "logs" / "en-ja-relay.jsonl"

_DEFAULTS: dict[str, Any] = {
    "translator_url": "",
    "translator_model": "",
    "translator_timeout": 120.0,
    "translator_temperature": 0.2,
    "translator_max_tokens": 3072,
    "target_language": "Japanese",
    "ignore_soul_md": True,
    "restore_english_history": True,
    "main_prompt": "",
    "translator_prompt": "",
}


def _yaml_mod():
    try:
        import hermes_yaml as mod
        return mod
    except ImportError:
        import yaml as mod  # type: ignore[no-redef]
        return mod


def _read_env() -> dict[str, str]:
    env: dict[str, str] = {}
    env_file = _PROFILE_DIR / ".env"
    if env_file.is_file():
        for raw in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def _write_env_key(key: str, value: str) -> None:
    env_file = _PROFILE_DIR / ".env"
    lines: list[str] = []
    found = False
    if env_file.is_file():
        for raw in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
            stripped = raw.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                k = stripped.split("=", 1)[0].strip()
                if k == key:
                    if value:
                        lines.append(f"{key}={value}")
                    found = True
                    continue
            lines.append(raw)
    if not found and value:
        lines.append(f"{key}={value}")
    tmp_fd, tmp_path = tempfile.mkstemp(dir=str(_PROFILE_DIR), prefix=".env.tmp.")
    try:
        os.chmod(tmp_path, 0o600)
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            f.write("\n".join(lines).rstrip("\n") + "\n")
        os.replace(tmp_path, str(env_file))
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _read_config() -> dict[str, Any]:
    cfg_file = _PROFILE_DIR / "config.yaml"
    if not cfg_file.is_file():
        return {}
    ymod = _yaml_mod()
    data = ymod.safe_load(cfg_file.read_text(encoding="utf-8", errors="replace")) or {}
    return data if isinstance(data, dict) else {}


def _write_config(data: dict[str, Any]) -> None:
    cfg_file = _PROFILE_DIR / "config.yaml"
    ymod = _yaml_mod()
    dumped = ymod.safe_dump(data, allow_unicode=True, sort_keys=False)
    tmp_fd, tmp_path = tempfile.mkstemp(dir=str(_PROFILE_DIR), prefix=".config.yaml.tmp.")
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            f.write(dumped)
        os.replace(tmp_path, str(cfg_file))
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _current_settings() -> dict[str, Any]:
    cfg = _read_config()
    env = _read_env()
    entries = ((cfg.get("plugins") or {}).get("entries") or {})
    entry = entries.get(_PLUGIN_ID) if isinstance(entries, dict) else {}
    raw = entry.get("settings") if isinstance(entry, dict) else {}
    if not isinstance(raw, dict):
        raw = {}

    out = dict(_DEFAULTS)
    for k, default in _DEFAULTS.items():
        val = raw.get(k)
        if val is None or (isinstance(val, str) and not val.strip()):
            if k == "translator_url":
                val = env.get("EN_JA_TRANSLATOR_URL") or default
            elif k == "translator_model":
                val = env.get("EN_JA_TRANSLATOR_MODEL") or default
            else:
                val = default
        if isinstance(default, bool):
            out[k] = bool(val) if isinstance(val, bool) else str(val).strip().lower() in ("1", "true", "yes", "on")
        elif isinstance(default, int):
            try:
                out[k] = int(val)
            except (TypeError, ValueError):
                out[k] = default
        elif isinstance(default, float):
            try:
                out[k] = float(val)
            except (TypeError, ValueError):
                out[k] = default
        else:
            out[k] = str(val) if val is not None else ""

    cfg_file = _PROFILE_DIR / "config.yaml"
    cfg_mtime = cfg_file.stat().st_mtime if cfg_file.is_file() else 0.0
    for pkey, fname in (("main_prompt", "main_prompt.md"), ("translator_prompt", "translator_prompt.md")):
        fp = _DATA_DIR / fname
        if fp.is_file():
            try:
                ftxt = fp.read_text(encoding="utf-8", errors="replace").strip()
                if ftxt and (not out[pkey].strip() or fp.stat().st_mtime > cfg_mtime + 0.5):
                    out[pkey] = ftxt
            except Exception:
                pass

    api_key = env.get("EN_JA_RELAY_TRANSLATOR_API_KEY") or env.get("EN_JA_TRANSLATOR_API_KEY") or ""
    rows = 0
    if _DB_PATH.is_file():
        try:
            conn = sqlite3.connect(str(_DB_PATH), timeout=2.0)
            try:
                rows = int(conn.execute("SELECT COUNT(*) FROM translations").fetchone()[0])
            finally:
                conn.close()
        except Exception:
            rows = 0

    return {
        "settings": out,
        "api_key_configured": bool(api_key.strip()),
        "history_map_rows": rows,
        "profile_dir": str(_PROFILE_DIR),
    }


@router.get("/settings")
async def get_settings():
    try:
        return {"ok": True, **_current_settings()}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@router.post("/settings")
async def save_settings(payload: dict[str, Any] = Body(...)):
    try:
        cfg = _read_config()
        plugins = cfg.setdefault("plugins", {})
        if not isinstance(plugins, dict):
            plugins = {}
            cfg["plugins"] = plugins
        entries = plugins.setdefault("entries", {})
        if not isinstance(entries, dict):
            entries = {}
            plugins["entries"] = entries
        entry = entries.setdefault(_PLUGIN_ID, {})
        if not isinstance(entry, dict):
            entry = {}
            entries[_PLUGIN_ID] = entry
        settings = entry.setdefault("settings", {})
        if not isinstance(settings, dict):
            settings = {}
            entry["settings"] = settings

        incoming = payload.get("settings") if isinstance(payload.get("settings"), dict) else payload
        for k, default in _DEFAULTS.items():
            if k not in incoming:
                continue
            val = incoming[k]
            if isinstance(default, bool):
                settings[k] = bool(val)
            elif isinstance(default, int):
                settings[k] = max(64, int(val))
            elif isinstance(default, float):
                settings[k] = max(0.0, float(val))
            else:
                settings[k] = str(val) if val is not None else ""

        _write_config(cfg)
        _DATA_DIR.mkdir(parents=True, exist_ok=True)
        for pkey, fname in (("main_prompt", "main_prompt.md"), ("translator_prompt", "translator_prompt.md")):
            if pkey in incoming:
                fp = _DATA_DIR / fname
                fp.write_text(str(settings.get(pkey) or ""), encoding="utf-8")

        new_key = payload.get("translator_api_key")
        if isinstance(new_key, str) and new_key.strip():
            _write_env_key("EN_JA_RELAY_TRANSLATOR_API_KEY", new_key.strip())
        elif payload.get("clear_api_key") is True:
            _write_env_key("EN_JA_RELAY_TRANSLATOR_API_KEY", "")
            _write_env_key("EN_JA_TRANSLATOR_API_KEY", "")

        return {"ok": True, **_current_settings()}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@router.post("/test-translator")
async def test_translator(payload: dict[str, Any] = Body(default={})):
    try:
        cur = _current_settings()["settings"]
        env = _read_env()
        url = str(payload.get("translator_url") or cur["translator_url"]).rstrip("/")
        model = str(payload.get("translator_model") or cur["translator_model"]).strip()
        target_lang = str(payload.get("target_language") or cur["target_language"] or "Japanese").strip()
        style = str(
            payload.get("translator_prompt")
            if "translator_prompt" in payload
            else cur["translator_prompt"]
        ).strip()
        sample = str(
            payload.get("sample_text")
            or "The configuration check succeeded. All systems are running normally."
        ).strip()
        api_key = (
            str(payload.get("translator_api_key") or "").strip()
            or env.get("EN_JA_RELAY_TRANSLATOR_API_KEY")
            or env.get("EN_JA_TRANSLATOR_API_KEY")
            or ""
        )
        if not url or not model:
            return {"ok": False, "error": "翻訳エンドポイント URL とモデル名を設定してください。"}

        if target_lang.lower() in ("japanese", "ja", "ja-jp", "日本語"):
            sys_prompt = "入力の英語を自然で正確な日本語へ翻訳し、翻訳本文のみを出力してください。"
            if style:
                sys_prompt += "\n\n追加の口調・性格・文体指定:\n" + style
        else:
            sys_prompt = f"Translate the input English into natural {target_lang}. Output only the translation."
            if style:
                sys_prompt += "\n\nAdditional tone and style instructions:\n" + style

        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": sample},
            ],
            "temperature": float(cur["translator_temperature"]),
            "max_tokens": 256,
        }
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        t0 = time.perf_counter()
        req = urllib.request.Request(
            f"{url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers=headers,
        )
        with urllib.request.urlopen(req, timeout=30.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        dt = round(time.perf_counter() - t0, 3)
        translated = (data["choices"][0]["message"].get("content") or "").strip()
        return {"ok": True, "latency_s": dt, "sample": sample, "translated": translated}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@router.get("/logs")
async def get_logs(limit: int = 20):
    limit = max(1, min(int(limit), 100))
    items: list[dict[str, Any]] = []
    if _LOG_PATH.is_file():
        try:
            lines = _LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
            for raw in reversed(lines[-limit:]):
                try:
                    items.append(json.loads(raw))
                except Exception:
                    continue
        except Exception as exc:
            return {"ok": False, "error": str(exc), "logs": []}
    return {"ok": True, "logs": items}


@router.post("/clear-history-map")
async def clear_history_map():
    try:
        if _DB_PATH.is_file():
            conn = sqlite3.connect(str(_DB_PATH), timeout=5.0)
            try:
                conn.execute("DELETE FROM translations")
                conn.commit()
            finally:
                conn.close()
        return {"ok": True, "history_map_rows": 0}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
