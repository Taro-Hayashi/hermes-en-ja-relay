# hermes-en-ja-relay

Hermes Agent 向けのプラグインです。メインモデル（例: Qwen4 などのローカル推論モデル）の思考・ツール呼び出し・会話履歴を英語に保ったまま、ユーザーへ返す最終応答だけを専用の翻訳モデル（例: Gemma 4 などの OpenAI 互換エンドポイント）で自然な日本語へ変換します。

## 主な機能

- **最終応答のみの日本語変換**: `transform_llm_output`（`hold_stream=True`）を使い、ツール実行ループ完了後の最終応答だけを翻訳モデルへ渡します。中間のツール呼び出しには翻訳が入らないため遅延を抑えられます。
- **過去応答の英語履歴復元**: `llm_request` ミドルウェアにより、次ターン以降のメインモデル送信時に過去の `assistant` 履歴だけを保存済みの英語原文へ自動復元します。ユーザー入力は日本語のまま渡すため表現やニュアンスを損なわず、2ターン目以降の言語ブレや KV キャッシュの悪化を防ぎます。
- **コードブロック保護**: フェンスドコードブロック（```` ``` ````）を翻訳前にプレースホルダへ退避し、翻訳後に原文のまま復元します。
- **2分割プロンプトと `SOUL.md` 自動除外**:
  - メインモデル向け（実行方針・行動ルール）: 未設定時はプロファイルの `SOUL.md` を無視して Hermes 本体のデフォルト指示＋英語出力ルールを使用します。
  - 翻訳モデル向け（口調・敬語・呼び方・性格）: 未設定時は中立で自然な標準日本語訳のみを行います。
- **再起動不要の設定反映**: CLI（`hermes plugins config`）、Web/Desktop 設定画面、`plugin-data/en-ja-relay/*.md` のいずれから変更しても次のターンから即反映されます。

## インストール

```bash
hermes plugins install Taro-Hayashi/hermes-en-ja-relay
hermes plugins enable en-ja-relay
```

特定プロファイルへ導入する場合（例: `my-profile`）:

```bash
hermes -p my-profile plugins install Taro-Hayashi/hermes-en-ja-relay
hermes -p my-profile plugins enable en-ja-relay
```

## 設定方法

### 1. CLI から設定する

```bash
hermes plugins config en-ja-relay
```

最低限、`translator_url`（OpenAI 互換の `/v1` URL）と `translator_model`（モデル ID）を設定してください。API キーが必要なエンドポイントの場合は `translator_api_key` を設定します（プロファイルの `.env` に `EN_JA_RELAY_TRANSLATOR_API_KEY` として保存されます）。

### 2. Hermes Web / Desktop UI から設定する

- **標準設定画面**: `Settings → Plugins → en-ja-relay` から全項目を設定できます。
- **大きい入力欄・翻訳テスト・ログ閲覧付きの専用設定画面**: サイドバーの `Capabilities → Plugins` で `en-ja-relay` を検索し、UI（Desktop）側のトグルをオンにすると、`Settings → Plugins → EN-JA Relay` で複数行の大きなテキストエリアや翻訳テストボタンを使用できます。

### 3. `.md` ファイルでプロンプトを直接編集する

プラグインを有効化すると、プロファイルの `plugin-data/en-ja-relay/` に以下の空ファイルが自動作成されます（既存ファイルは上書きしません）。

- `plugin-data/en-ja-relay/main_prompt.md`（メインモデル向け指示）
- `plugin-data/en-ja-relay/translator_prompt.md`（翻訳モデル向け口調・性格指定）

設定画面・CLI・`.md` ファイルのいずれを編集しても、更新日時が新しい内容が自動で適用されます。

## 設定項目一覧

| キー | 型 | デフォルト | 説明 |
|---|---|---|---|
| `translator_url` | `str` | `""` | 翻訳モデルの OpenAI 互換 API URL（例: `http://127.0.0.1:8002/v1`） |
| `translator_model` | `str` | `""` | 翻訳エンドポイント上のモデル ID（例: `gemma4-12b-qat-q4`） |
| `translator_api_key` | `secret` | `""` | 任意の Bearer API キー（`.env` に保存） |
| `translator_timeout` | `float` | `120.0` | 翻訳リクエストのタイムアウト秒 |
| `translator_temperature` | `float` | `0.2` | 翻訳モデルの temperature |
| `translator_max_tokens` | `int` | `3072` | 翻訳モデルの最大出力トークン数 |
| `target_language` | `str` | `"Japanese"` | 出力言語 |
| `ignore_soul_md` | `bool` | `true` | `SOUL.md` をメインモデルへ渡さず、`main_prompt`（空欄時は Hermes デフォルト）を使う |
| `restore_english_history` | `bool` | `true` | 過去の `assistant` 履歴を英語原文へ復元してメインモデルへ送る |
| `main_prompt` | `str` | `""` | メインモデル向け実行方針・行動指示（空欄時は Hermes デフォルト） |
| `translator_prompt` | `str` | `""` | 翻訳モデル向け口調・性格・呼び方（空欄時は中立な標準翻訳） |

## 動作確認・ログ

翻訳の所要時間、英語原文プレビュー、履歴復元の件数はプロファイル配下の `logs/en-ja-relay.jsonl` に記録されます。

```bash
tail -f ~/.hermes/logs/en-ja-relay.jsonl
```

プラグイン検証:

```bash
hermes plugins doctor en-ja-relay
hermes plugins validate ~/.hermes/plugins/en-ja-relay
```

## アップデート・アンインストール

```bash
hermes plugins update en-ja-relay
hermes plugins remove en-ja-relay
```

## ライセンス

MIT License（[LICENSE](LICENSE)）
