(function () {
  "use strict";
  const SDK = window.__HERMES_PLUGIN_SDK__;
  if (!SDK || !window.__HERMES_PLUGINS__) return;

  const React = SDK.React;
  const h = React.createElement;

  function api(path, options) {
    return SDK.fetchJSON("/api/plugins/en-ja-relay" + path, options);
  }

  function formatTs(ts) {
    if (!ts) return "-";
    try {
      return new Date(ts * 1000).toLocaleString();
    } catch (_) {
      return String(ts);
    }
  }

  function EnJaRelaySettingsPage() {
    const [loading, setLoading] = React.useState(true);
    const [saving, setSaving] = React.useState(false);
    const [testing, setTesting] = React.useState(false);
    const [settings, setSettings] = React.useState({
      translator_url: "",
      translator_model: "",
      translator_timeout: 120,
      translator_temperature: 0.2,
      translator_max_tokens: 3072,
      target_language: "Japanese",
      ignore_soul_md: true,
      restore_english_history: true,
      main_prompt: "",
      translator_prompt: "",
    });
    const [apiKeyConfigured, setApiKeyConfigured] = React.useState(false);
    const [newApiKey, setNewApiKey] = React.useState("");
    const [historyRows, setHistoryRows] = React.useState(0);
    const [logs, setLogs] = React.useState([]);
    const [notice, setNotice] = React.useState(null);
    const [testResult, setTestResult] = React.useState(null);

    function loadAll() {
      setLoading(true);
      Promise.all([api("/settings"), api("/logs?limit=20")])
        .then(function (res) {
          const s = res[0];
          const l = res[1];
          if (s && s.ok) {
            setSettings(s.settings);
            setApiKeyConfigured(Boolean(s.api_key_configured));
            setHistoryRows(Number(s.history_map_rows || 0));
          } else if (s && s.error) {
            setNotice({ err: true, text: "設定の読み込みに失敗しました: " + s.error });
          }
          if (l && l.ok) {
            setLogs(l.logs || []);
          }
        })
        .catch(function (err) {
          setNotice({ err: true, text: "API 通信エラー: " + String(err) });
        })
        .finally(function () {
          setLoading(false);
        });
    }

    React.useEffect(loadAll, []);

    function setField(key, value) {
      setSettings(function (prev) {
        const next = Object.assign({}, prev);
        next[key] = value;
        return next;
      });
    }

    function onSave() {
      setSaving(true);
      setNotice(null);
      const body = { settings: settings };
      if (newApiKey.trim()) {
        body.translator_api_key = newApiKey.trim();
      }
      api("/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      })
        .then(function (res) {
          if (res && res.ok) {
            setSettings(res.settings);
            setApiKeyConfigured(Boolean(res.api_key_configured));
            setHistoryRows(Number(res.history_map_rows || 0));
            setNewApiKey("");
            setNotice({ err: false, text: "設定を保存しました。次のターンから再起動なしで反映されます。" });
          } else {
            setNotice({ err: true, text: "保存に失敗しました: " + (res && res.error ? res.error : "不明なエラー") });
          }
        })
        .catch(function (err) {
          setNotice({ err: true, text: "保存エラー: " + String(err) });
        })
        .finally(function () {
          setSaving(false);
        });
    }

    function onTest() {
      setTesting(true);
      setTestResult(null);
      api("/test-translator", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          translator_url: settings.translator_url,
          translator_model: settings.translator_model,
          target_language: settings.target_language,
          translator_prompt: settings.translator_prompt,
          translator_api_key: newApiKey.trim() || undefined,
        }),
      })
        .then(function (res) {
          if (res && res.ok) {
            setTestResult({
              err: false,
              text: "翻訳成功 (" + res.latency_s + "秒)\n原文: " + res.sample + "\n出力: " + res.translated,
            });
          } else {
            setTestResult({ err: true, text: "翻訳テスト失敗: " + (res && res.error ? res.error : "不明なエラー") });
          }
        })
        .catch(function (err) {
          setTestResult({ err: true, text: "翻訳テストエラー: " + String(err) });
        })
        .finally(function () {
          setTesting(false);
        });
    }

    function onClearHistory() {
      api("/clear-history-map", { method: "POST" })
        .then(function (res) {
          if (res && res.ok) {
            setHistoryRows(0);
            setNotice({ err: false, text: "英語履歴キャッシュを削除しました。" });
          }
        })
        .catch(function (err) {
          setNotice({ err: true, text: "キャッシュ削除エラー: " + String(err) });
        });
    }

    if (loading) {
      return h("div", { className: "ejr-root" }, h("p", null, "設定を読み込んでいます..."));
    }

    return h(
      "div",
      { className: "ejr-root" },
      h(
        "div",
        { className: "ejr-header" },
        h(
          "div",
          null,
          h("h2", { className: "ejr-title" }, "EN-JA Relay 設定"),
          h(
            "p",
            { className: "ejr-sub" },
            "メインモデルの英語推論・英語履歴復元と、翻訳モデルによる最終応答の変換を設定します。"
          )
        ),
        h(
          "div",
          { className: "ejr-actions" },
          h("button", { className: "ejr-btn", onClick: loadAll, disabled: saving || testing }, "再読み込み"),
          h(
            "button",
            { className: "ejr-btn ejr-btn-primary", onClick: onSave, disabled: saving },
            saving ? "保存中..." : "設定を保存"
          )
        )
      ),
      notice &&
        h("div", { className: "ejr-status" + (notice.err ? " ejr-status-err" : "") }, notice.text),
      h(
        "section",
        { className: "ejr-card" },
        h("h3", null, "翻訳モデル接続設定"),
        h(
          "div",
          { className: "ejr-grid" },
          h(
            "div",
            { className: "ejr-field" },
            h("label", null, "翻訳エンドポイント URL (OpenAI 互換 /v1)"),
            h("input", {
              className: "ejr-input",
              type: "text",
              value: settings.translator_url || "",
              placeholder: "http://127.0.0.1:8002/v1",
              onChange: function (e) { setField("translator_url", e.target.value); },
            })
          ),
          h(
            "div",
            { className: "ejr-field" },
            h("label", null, "翻訳モデル名"),
            h("input", {
              className: "ejr-input",
              type: "text",
              value: settings.translator_model || "",
              placeholder: "gemma4-12b-qat-q4",
              onChange: function (e) { setField("translator_model", e.target.value); },
            })
          ),
          h(
            "div",
            { className: "ejr-field" },
            h("label", null, "API キー (.env に保存)"),
            h("input", {
              className: "ejr-input",
              type: "password",
              value: newApiKey,
              placeholder: apiKeyConfigured ? "設定済み（変更時のみ入力）" : "未設定（不要なら空欄）",
              onChange: function (e) { setNewApiKey(e.target.value); },
            })
          ),
          h(
            "div",
            { className: "ejr-field" },
            h("label", null, "出力言語"),
            h("input", {
              className: "ejr-input",
              type: "text",
              value: settings.target_language || "Japanese",
              onChange: function (e) { setField("target_language", e.target.value); },
            })
          ),
          h(
            "div",
            { className: "ejr-field" },
            h("label", null, "タイムアウト（秒）"),
            h("input", {
              className: "ejr-input",
              type: "number",
              value: settings.translator_timeout,
              onChange: function (e) { setField("translator_timeout", Number(e.target.value)); },
            })
          ),
          h(
            "div",
            { className: "ejr-field" },
            h("label", null, "Temperature"),
            h("input", {
              className: "ejr-input",
              type: "number",
              step: "0.05",
              min: "0",
              max: "2",
              value: settings.translator_temperature,
              onChange: function (e) { setField("translator_temperature", Number(e.target.value)); },
            })
          ),
          h(
            "div",
            { className: "ejr-field" },
            h("label", null, "最大出力トークン数"),
            h("input", {
              className: "ejr-input",
              type: "number",
              value: settings.translator_max_tokens,
              onChange: function (e) { setField("translator_max_tokens", Number(e.target.value)); },
            })
          )
        ),
        h(
          "div",
          { className: "ejr-actions" },
          h(
            "button",
            { className: "ejr-btn", onClick: onTest, disabled: testing },
            testing ? "テスト中..." : "翻訳テストを実行"
          )
        ),
        testResult &&
          h("div", { className: "ejr-status" + (testResult.err ? " ejr-status-err" : "") }, testResult.text)
      ),
      h(
        "section",
        { className: "ejr-card" },
        h("h3", null, "2分割プロンプトと履歴制御"),
        h(
          "label",
          { className: "ejr-check" },
          h("input", {
            type: "checkbox",
            checked: Boolean(settings.ignore_soul_md),
            onChange: function (e) { setField("ignore_soul_md", e.target.checked); },
          }),
          "プロファイルの SOUL.md を無視し、下のメインモデル指示（空欄時は Hermes デフォルト）を使う"
        ),
        h(
          "label",
          { className: "ejr-check" },
          h("input", {
            type: "checkbox",
            checked: Boolean(settings.restore_english_history),
            onChange: function (e) { setField("restore_english_history", e.target.checked); },
          }),
          "過去の assistant 履歴を英語原文へ自動復元してメインモデルへ送る（保存件数: " + historyRows + "件）"
        ),
        h(
          "div",
          { className: "ejr-field" },
          h("label", null, "メインモデル向け指示（実行方針・行動ルール / 英語推奨・空欄時は Hermes デフォルト）"),
          h("textarea", {
            className: "ejr-textarea",
            value: settings.main_prompt || "",
            placeholder: "空欄時は Hermes 本体のデフォルト指示（DEFAULT_AGENT_IDENTITY）に英語出力ルールのみ付与します。",
            onChange: function (e) { setField("main_prompt", e.target.value); },
          })
        ),
        h(
          "div",
          { className: "ejr-field" },
          h("label", null, "翻訳モデル向け指示（口調・呼び方・性格 / 空欄時は中立な標準翻訳）"),
          h("textarea", {
            className: "ejr-textarea",
            value: settings.translator_prompt || "",
            placeholder: "例: 丁寧な敬語で回答し、ユーザーのことは「〇〇」と呼んでください。（空欄時は中立な標準翻訳）",
            onChange: function (e) { setField("translator_prompt", e.target.value); },
          })
        ),
        h(
          "div",
          { className: "ejr-actions" },
          h("button", { className: "ejr-btn", onClick: onClearHistory }, "英語履歴キャッシュをクリア")
        )
      ),
      h(
        "section",
        { className: "ejr-card" },
        h("h3", null, "直近の動作ログ（最新20件）"),
        h(
          "div",
          { className: "ejr-log-list" },
          logs.length === 0
            ? h("div", { className: "ejr-sub" }, "まだログはありません。")
            : logs.map(function (item, idx) {
                const summary =
                  item.action === "translated"
                    ? "translated | " +
                      item.latency_s +
                      "s | style=" +
                      Boolean(item.custom_style) +
                      " | fallback=" +
                      Boolean(item.fallback)
                    : item.action +
                      " | identity=" +
                      (item.identity_mode || "-") +
                      " | soul_replaced=" +
                      Boolean(item.soul_replaced) +
                      " | restored_en=" +
                      (item.restored_count || 0);
                return h(
                  "div",
                  { className: "ejr-log-item", key: idx },
                  h("div", { className: "ejr-log-meta" }, formatTs(item.ts) + " — " + summary),
                  item.src_preview && h("div", null, item.src_preview)
                );
              })
        )
      )
    );
  }

  window.__HERMES_PLUGINS__.register("en-ja-relay", EnJaRelaySettingsPage);
})();
