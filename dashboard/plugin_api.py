"""Hermes Dashboard & Desktop backend API routes for en-ja-relay (/api/plugins/en-ja-relay/)."""

from __future__ import annotations

import json
import sqlite3
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Body

router = APIRouter()

_PLUGIN_ID = "en-ja-relay"
_DB_FILENAME = "history_map.sqlite3"
_PRIMARY_API_KEY_ENV = "EN_JA_RELAY_TRANSLATOR_API_KEY"
_LEGACY_API_KEY_ENV = "EN_JA_TRANSLATOR_API_KEY"
_ALLOWED_URL_SCHEMES = frozenset({"http", "https"})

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


def _profile_dir() -> Path:
    try:
        from hermes_constants import get_hermes_home

        return Path(get_hermes_home())
    except ImportError:
        return Path(__file__).resolve().parents[3]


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
    try:
        from agent.secret_scope import get_secret

        return get_secret(name)
    except Exception:
        return None


def _resolve_api_key() -> str:
    return (
        (_get_secret(_PRIMARY_API_KEY_ENV) or "").strip()
        or (_get_secret(_LEGACY_API_KEY_ENV) or "").strip()
    )


def _read_config() -> dict[str, Any]:
    try:
        from hermes_cli.config import load_config_readonly

        data = load_config_readonly()
        return dict(data) if isinstance(data, dict) else {}
    except ImportError:
        cfg_file = _profile_dir() / "config.yaml"
        if not cfg_file.is_file():
            return {}
        from hermes_yaml import safe_load

        data = safe_load(cfg_file.read_text(encoding="utf-8", errors="replace")) or {}
        return data if isinstance(data, dict) else {}


def _save_plugin_settings(settings: dict[str, Any]) -> None:
    from hermes_cli.config import save_config

    partial = {
        "plugins": {
            "entries": {
                _PLUGIN_ID: {
                    "settings": settings,
                }
            }
        }
    }
    preserve = {("plugins", "entries", _PLUGIN_ID, "settings", k) for k in settings}
    save_config(partial, preserve_keys=preserve, merge_existing=True)


def _save_api_key(value: str) -> None:
    from hermes_cli.config import require_env_writable, save_env_value

    require_env_writable(_PRIMARY_API_KEY_ENV, "set")
    save_env_value(_PRIMARY_API_KEY_ENV, value)


def _clear_api_key() -> None:
    from hermes_cli.config import remove_env_value, require_env_writable

    for env_name in (_PRIMARY_API_KEY_ENV, _LEGACY_API_KEY_ENV):
        require_env_writable(env_name, "remove")
        remove_env_value(env_name)


def _validate_endpoint_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme.lower() not in _ALLOWED_URL_SCHEMES or not parsed.netloc:
        raise ValueError("translator_url must be a valid http:// or https:// URL.")
    return cleaned


def _open_url(req: urllib.request.Request, timeout: float):
    try:
        from hermes_cli.urllib_security import open_credentialed_url

        return open_credentialed_url(req, timeout=timeout)
    except ImportError:
        return urllib.request.urlopen(req, timeout=timeout)


def _open_db() -> sqlite3.Connection:
    try:
        from plugins.plugin_storage import plugin_db

        return plugin_db(_PLUGIN_ID, _DB_FILENAME)
    except ImportError:
        return sqlite3.connect(str(_db_path()), timeout=5.0)


def _current_settings() -> dict[str, Any]:
    cfg = _read_config()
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
                val = _get_secret("EN_JA_TRANSLATOR_URL") or default
            elif k == "translator_model":
                val = _get_secret("EN_JA_TRANSLATOR_MODEL") or default
            else:
                val = default
        if isinstance(default, bool):
            out[k] = (
                bool(val)
                if isinstance(val, bool)
                else str(val).strip().lower() in ("1", "true", "yes", "on")
            )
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

    prof = _profile_dir()
    cfg_file = prof / "config.yaml"
    cfg_mtime = cfg_file.stat().st_mtime if cfg_file.is_file() else 0.0
    data_dir = _data_dir(create=False)
    for pkey, fname in (("main_prompt", "main_prompt.md"), ("translator_prompt", "translator_prompt.md")):
        fp = data_dir / fname
        if fp.is_file():
            try:
                ftxt = fp.read_text(encoding="utf-8", errors="replace").strip()
                if ftxt and (not out[pkey].strip() or fp.stat().st_mtime > cfg_mtime + 0.5):
                    out[pkey] = ftxt
            except Exception:
                pass

    api_key = _resolve_api_key()
    rows = 0
    if _db_path().is_file():
        try:
            conn = _open_db()
            try:
                rows = int(conn.execute("SELECT COUNT(*) FROM translations").fetchone()[0])
            finally:
                conn.close()
        except Exception:
            rows = 0

    return {
        "settings": out,
        "api_key_configured": bool(api_key),
        "history_map_rows": rows,
        "profile_dir": str(prof),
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
        cur = _current_settings()["settings"]
        incoming = payload.get("settings") if isinstance(payload.get("settings"), dict) else payload
        updated = dict(cur)
        for k, default in _DEFAULTS.items():
            if k not in incoming:
                continue
            val = incoming[k]
            if isinstance(default, bool):
                updated[k] = bool(val)
            elif isinstance(default, int):
                updated[k] = max(64, int(val))
            elif isinstance(default, float):
                updated[k] = max(0.0, float(val))
            else:
                updated[k] = str(val) if val is not None else ""

        _save_plugin_settings(updated)
        data_dir = _data_dir(create=True)
        for pkey, fname in (("main_prompt", "main_prompt.md"), ("translator_prompt", "translator_prompt.md")):
            if pkey in incoming:
                fp = data_dir / fname
                fp.write_text(str(updated.get(pkey) or ""), encoding="utf-8")

        new_key = payload.get("translator_api_key")
        if isinstance(new_key, str) and new_key.strip():
            _save_api_key(new_key.strip())
        elif payload.get("clear_api_key") is True:
            _clear_api_key()

        return {"ok": True, **_current_settings()}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@router.post("/test-translator")
async def test_translator(payload: dict[str, Any] = Body(default={})):
    try:
        cur = _current_settings()["settings"]
        raw_url = str(payload.get("translator_url") or cur["translator_url"]).strip()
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
        api_key = str(payload.get("translator_api_key") or "").strip() or _resolve_api_key()
        if not raw_url or not model:
            return {"ok": False, "error": "Please set both translator_url and translator_model."}
        url = _validate_endpoint_url(raw_url)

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
        with _open_url(req, timeout=30.0) as resp:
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
    log_file = _log_path()
    if log_file.is_file():
        try:
            lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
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
        if _db_path().is_file():
            conn = _open_db()
            try:
                conn.execute("DELETE FROM translations")
                conn.commit()
            finally:
                conn.close()
        return {"ok": True, "history_map_rows": 0}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
