# hermes-en-ja-relay

A Hermes Agent plugin that keeps the main model's reasoning, tool calling, and assistant conversation history in English, then translates only the final response into Japanese (or another configured target language) using a separate OpenAI-compatible model endpoint.

This is useful when a strong reasoning model (such as local Qwen models) degrades or mixes Chinese/English characters when asked to reply directly in Japanese, while a smaller model (such as Gemma 4) produces clean Japanese translations.

### Output Comparison (Qwen4-35B-A3B)

Left: without plugin. Right: with `en-ja-relay` enabled.

![Output comparison before and after en-ja-relay](img/before-after.png)

## Features

- **Final-reply-only translation**: Uses `transform_llm_output` with `hold_stream=True` so intermediate tool calls stay untouched and only the finished response is sent to the translation model.
- **English assistant history replay**: Uses `llm_request` middleware to replace prior translated assistant messages with their saved English originals from the current session, keeping user messages untouched.
- **Code block preservation**: Masks fenced code blocks (```` ``` ````) with placeholders before translation and restores them verbatim afterward (falls back to full translation if any placeholder is dropped).
- **Split prompts & `SOUL.md` separation**:
  - **Main model prompt** (`main_prompt`): Behavior and execution rules in English. When `ignore_soul_md` is enabled (default), the active profile's `SOUL.md` is replaced in the outgoing prompt without modifying `SOUL.md` on disk.
  - **Translator prompt** (`translator_prompt`): Optional tone, politeness, and persona instructions applied during translation.
- **Live configuration reload**: Changes saved via Desktop/Dashboard UI, `hermes plugins config en-ja-relay`, or `plugin-data/en-ja-relay/*.md` apply on the next turn without restarting Hermes.

## Installation

Available on [Hermes Marketplace](https://hermesagent.com/marketplace/en-ja-relay).

### CLI

```bash
hermes plugins install en-ja-relay
hermes plugins enable en-ja-relay
hermes plugins config en-ja-relay
```

To install into a specific profile (for example `my-profile`):

```bash
hermes -p my-profile plugins install en-ja-relay
hermes -p my-profile plugins enable en-ja-relay
hermes -p my-profile plugins config en-ja-relay
```

At minimum, configure `translator_url` (an OpenAI-compatible `/v1` base URL) and `translator_model` (model ID served by that endpoint). If the endpoint requires authentication, set `translator_api_key` (stored in the profile's `.env` as `EN_JA_RELAY_TRANSLATOR_API_KEY` via Hermes).

### Desktop / Web UI

1. Install `en-ja-relay` from [Hermes Marketplace](https://hermesagent.com/marketplace/en-ja-relay) (via **Install in Hermes** or the in-app **Hermes Market**), or use CLI / **Install from Git** (`https://github.com/Taro-Hayashi/hermes-en-ja-relay.git`).
2. Open **Agents** in the left sidebar, select the target agent, and open **Plugins**.

![Open Plugins under Agents](img/ui-agent-plugins.jpg)

3. Turn **en-ja-relay** **On**, then click the settings icon next to the toggle to configure the plugin.

![Enable en-ja-relay and open plugin settings](img/ui-plugin-settings-entry.jpg)

4. To use the dedicated settings page with multi-line split prompt editors, a translation test button, and activity logs, open **Settings → Advanced → Plugins → EN-JA Relay** (or **Settings → Plugins → EN-JA Relay** in Classic UI) while the target profile is active.

![EN-JA Relay settings page](img/settings-ui.png)

## Configuration

| Key | Type | Default | Description |
|---|---|---|---|
| `translator_url` | `str` | `""` | OpenAI-compatible `/v1` API base URL (e.g. `http://127.0.0.1:8002/v1`) |
| `translator_model` | `str` | `""` | Model ID on the translation endpoint (e.g. `gemma4-12b-qat-q4`) |
| `translator_api_key` | `secret` | `""` | Optional Bearer API key (`EN_JA_RELAY_TRANSLATOR_API_KEY`, managed by Hermes) |
| `translator_timeout` | `float` | `120.0` | Translation timeout in seconds, also limited by Hermes's hook timeout for chat replies |
| `translator_temperature` | `float` | `0.2` | Sampling temperature for translation |
| `translator_max_tokens` | `int` | `3072` | Maximum output tokens per translation call |
| `target_language` | `str` | `"Japanese"` | Target output language |
| `ignore_soul_md` | `bool` | `true` | Replace the profile's `SOUL.md` in outgoing main-model prompts with `main_prompt` (or default Hermes identity) |
| `restore_english_history` | `bool` | `true` | Restore prior assistant turns to saved English originals before calling the main model |
| `main_prompt` | `str` | `""` | Behavior and execution instructions for the main model (empty = default Hermes identity) |
| `translator_prompt` | `str` | `""` | Tone and persona instructions for the translator (empty = neutral translation) |

### Editing Prompts via Markdown Files

When enabled, the plugin creates empty override files (without overwriting existing files) under the active profile's plugin data directory:

- `<HERMES_HOME>/plugin-data/en-ja-relay/main_prompt.md`
- `<HERMES_HOME>/plugin-data/en-ja-relay/translator_prompt.md`

Whichever was updated more recently between `config.yaml` and the `.md` file is applied automatically.

### Non-Interactive Configuration Example

```yaml
plugins:
  enabled:
    - en-ja-relay
  entries:
    en-ja-relay:
      settings:
        translator_url: "http://127.0.0.1:8002/v1"
        translator_model: "gemma4-12b-qat-q4"
        target_language: "Japanese"
        ignore_soul_md: true
        restore_english_history: true
```

## Diagnostics & Maintenance

```bash
hermes plugins doctor en-ja-relay
hermes plugins validate ~/.hermes/plugins/en-ja-relay
hermes plugins update en-ja-relay
hermes plugins remove en-ja-relay
```

Logs are written to `<HERMES_HOME>/logs/en-ja-relay.jsonl`.

## Behavior & Security Disclosures

- **Network requests**: Sends each finished assistant reply (with fenced code blocks replaced by placeholders, or the full reply on placeholder-restore fallback) to the user-configured `http://` or `https://` `translator_url/chat/completions` endpoint using Hermes's `open_credentialed_url` helper. Manual tests from the settings UI send a short test sentence to the same endpoint. No telemetry, analytics, or external endpoints are contacted by default.
- **Stream holding**: Registers `transform_llm_output` with `hold_stream=True`, which buffers streaming output until the relay can return the translated reply. If the translator is unset, the original English reply is delivered as-is; if translation fails or times out, the original English reply is delivered with a one-line translation-failed note. The relay reserves time to return that reply before Hermes's `plugins.hook_callback_timeout` expires.
- **Prompt & `SOUL.md` reads**: When `ignore_soul_md` is `true`, reads `<HERMES_HOME>/SOUL.md` read-only to replace that section in the outgoing main-model system prompt. `SOUL.md` is never modified or deleted.
- **Local storage**: Stores translated-text SHA-256 hashes and corresponding English replies in `<HERMES_HOME>/plugin-data/en-ja-relay/history_map.sqlite3` (capped at 5,000 rows, clearable from the UI), optional prompt files under `<HERMES_HOME>/plugin-data/en-ja-relay/`, and redacted activity logs in `<HERMES_HOME>/logs/en-ja-relay.jsonl`.
- **Credentials**: The optional `translator_api_key` is stored via Hermes's credential flow (`EN_JA_RELAY_TRANSLATOR_API_KEY`) and read exclusively through `agent.secret_scope.get_secret()`.

---

## 日本語ガイド（クイックリファレンス）

メインモデルの思考・ツール実行・過去応答履歴を英語のまま維持し、最終応答のみを別の OpenAI 互換モデル（例: Gemma 4）で自然な日本語へ翻訳する Hermes Agent プラグインです。

### 導入

[Hermes Marketplace](https://hermesagent.com/marketplace/en-ja-relay) の **Install in Hermes**（またはアプリ内の **Hermes Market**）から導入するか、CLI で以下を実行します。

```bash
hermes plugins install en-ja-relay
hermes plugins enable en-ja-relay
hermes plugins config en-ja-relay
```

翻訳するには `translator_url`（OpenAI 互換の `/v1` URL）と `translator_model`（モデル ID）を設定してください。API キーが必要な場合のみ `translator_api_key` を設定します。翻訳先が未設定の場合は元の英語の応答をそのまま表示し、翻訳に失敗した場合は元の英語の応答に1行の翻訳失敗注記を付けて表示します。

### 既存の `SOUL.md` がある場合の移行目安

- 既存の `SOUL.md` 本体は削除・上書きせず残したままで構いません（`ignore_soul_md: true` でプラグイン有効中のみ無視されます）。
- 思考・行動方針は `main_prompt`（または `plugin-data/en-ja-relay/main_prompt.md`、英語推奨）へ、口調・敬語・呼び方は `translator_prompt`（または `plugin-data/en-ja-relay/translator_prompt.md`、日本語）へ分けて設定します。

## License

MIT License ([LICENSE](LICENSE))
