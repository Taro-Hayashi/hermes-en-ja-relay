# hermes-en-ja-relay

Hermes Agent 向けのプラグインです。メインモデル（例: Qwen4 などのローカル推論モデル）の思考・ツール呼び出し・会話履歴を英語に保ったまま、ユーザーへ返す最終応答だけを専用の翻訳モデル（例: Gemma 4 などの OpenAI 互換エンドポイント）で自然な日本語へ変換します。

### 出力比較（Qwen4-35B-A3B）

左がプラグインなし（英語の思考漏れや中国語・簡体字の混入が発生）、右が `en-ja-relay` 適用後（英語推論＋日本語翻訳）の出力です。

![プラグイン有無の出力比較](img/before-after.png)

## 主な機能

- **最終応答のみの日本語変換**: `transform_llm_output`（`hold_stream=True`）を使い、ツール実行ループ完了後の最終応答だけを翻訳モデルへ渡します。中間のツール呼び出しには翻訳が入らないため遅延を抑えられます。
- **過去応答の英語履歴復元**: `llm_request` ミドルウェアにより、次ターン以降のメインモデル送信時に過去の `assistant` 履歴だけを保存済みの英語原文へ自動復元します。ユーザー入力は日本語のまま渡すため表現やニュアンスを損なわず、2ターン目以降の言語ブレや KV キャッシュの悪化を防ぎます。
- **コードブロック保護**: フェンスドコードブロック（```` ``` ````）を翻訳前にプレースホルダへ退避し、翻訳後に原文のまま復元します。
- **2分割プロンプトと `SOUL.md` 自動除外**:
  - メインモデル向け（実行方針・行動ルール）: 未設定時はプロファイルの `SOUL.md` を無視して Hermes 本体のデフォルト指示＋英語出力ルールを使用します。
  - 翻訳モデル向け（口調・敬語・呼び方・性格）: 未設定時は中立で自然な標準日本語訳のみを行います。
- **再起動不要の設定反映**: CLI（`hermes plugins config`）、Web/Desktop 設定画面、`plugin-data/en-ja-relay/*.md` のいずれから変更しても次のターンから即反映されます。

## インストール

### Web / Desktop UI からインストールする

1. サイドバーの **Capabilities** → **Plugins** タブを開き、右上の **Install from Git** をクリックします。

![Plugins タブの Install from Git](img/install-step1.png)

2. Repository 欄に `https://github.com/Taro-Hayashi/hermes-en-ja-relay.git` を入力し、**リポジトリを確認** をクリックしてインストールします。

![Install plugin ダイアログ](img/install-step2.png)

### CLI からインストールする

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

1. サイドバーの **Capabilities** → **Plugins** で `en-ja` を検索し、**EN-JA Relay** のトグルを **On** にします。

![Capabilities での EN-JA Relay トグル有効化](img/enable-ui.png)

2. **Settings → Plugins → EN-JA Relay** を開くと、大きな複数行テキストエリアで 2 分割プロンプト（メインモデル向け指示／翻訳モデル向け口調・性格）を編集できる専用画面が表示されます。翻訳テストや動作ログ確認もこの画面から行えます。
   - ※従来の 1 行入力フォームも左メニューの **Agent settings** から開けます。

![EN-JA Relay 専用設定画面](img/settings-ui.png)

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

## AI エージェント向けセットアップ手順

ユーザーからこのリポジトリの URL を渡されて導入・設定を依頼された AI エージェント（Hermes 自身、Gemini、Claude Code、Codex 等）は、以下の手順に従ってください。

### 1. インストールと有効化

```bash
hermes plugins install Taro-Hayashi/hermes-en-ja-relay
hermes plugins enable en-ja-relay
```

特定プロファイルへ入れる場合は `hermes -p <profile> ...` を使用してください。

### 2. 非対話環境での最小設定（`config.yaml` / `.env`）

`hermes plugins config en-ja-relay` は対話式のため、非対話シェルから設定する場合は対象プロファイルの `config.yaml` へ以下を追記してください。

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

- 翻訳エンドポイントに認証が必要な場合のみ、プロファイルの `.env` に `EN_JA_RELAY_TRANSLATOR_API_KEY=<key>` を設定します（`config.yaml` には書かないこと）。クラウド LLM 経由で作業している場合は、API キーはユーザー自身が `hermes plugins config en-ja-relay` または Web UI から入力するよう案内してください。
- Web / Desktop UI で大きな複数行テキストエリアを使いたい場合は、サイドバーの `Capabilities → Plugins` で `en-ja-relay` の UI（Desktop）側トグルをオンにするようユーザーへ案内してください。

### 3. 既存の `SOUL.md` がある場合のプロンプト 2 分割ルール

対象プロファイルにユーザー独自の `SOUL.md` がある場合は、次のように 2 分割して移行してください。

1. **既存の `SOUL.md` 本体は削除・上書きせずそのまま残す**（`ignore_soul_md: true` によりプラグイン有効中だけ無視され、無効化すれば元の運用へ戻せるため）。
2. `SOUL.md` の内容を読み、次の 2 ファイルへ分類する：
   - **`plugin-data/en-ja-relay/main_prompt.md`（英語で記述）**: 実行方針、行動ルール、ツール運用の注意点、判断基準、簡潔さなど、**思考と行動に影響する指示**。
     - 「日本語で答える」といった出力言語指定はここへ含めない（プラグインが自動で英語固定ルールを付与するため）。
   - **`plugin-data/en-ja-relay/translator_prompt.md`（日本語で記述）**: 口調、敬語／タメ口、一人称、ユーザーの呼び方、語尾、文体、キャラクター設定など、**表現とトーンに関わる指示**。
     - 事実関係・技術情報・コードブロックを変えない前提で自然に適用されるよう簡潔にまとめる。
3. 既存の `SOUL.md` が Hermes 標準のまま、または未作成の場合は、両ファイルとも空のままにする（メインは Hermes デフォルト＋英語固定、翻訳は中立な標準日本語訳が使われる）。
4. **分割案を作成したら、ファイルへ書き込む前に必ずユーザーへ提示して確認を取る。**
5. 反映後は `hermes plugins doctor en-ja-relay` でエラーがないことを確認する（設定ファイルと `.md` は毎ターン読み込まれるため、書き換え後のプラグイン再起動は不要）。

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

※アンインストール後も稼働中の Hermes gateway に古いプラグインがメモリ上残る場合があるため、完全に停止するには `hermes gateway restart` を実行してください。

## ライセンス

MIT License（[LICENSE](LICENSE)）
