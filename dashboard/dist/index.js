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
            setNotice({ err: true, text: "Failed to load settings: " + s.error });
          }
          if (l && l.ok) {
            setLogs(l.logs || []);
          }
        })
        .catch(function (err) {
          setNotice({ err: true, text: "API request failed: " + String(err) });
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
            setNotice({ err: false, text: "Settings saved. Changes take effect on the next turn without restarting." });
          } else {
            setNotice({ err: true, text: "Failed to save settings: " + (res && res.error ? res.error : "Unknown error") });
          }
        })
        .catch(function (err) {
          setNotice({ err: true, text: "Save error: " + String(err) });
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
              text: "Translation succeeded (" + res.latency_s + "s)\nSource: " + res.sample + "\nOutput: " + res.translated,
            });
          } else {
            setTestResult({ err: true, text: "Translation test failed: " + (res && res.error ? res.error : "Unknown error") });
          }
        })
        .catch(function (err) {
          setTestResult({ err: true, text: "Translation test error: " + String(err) });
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
            setNotice({ err: false, text: "Cleared the English history cache." });
          }
        })
        .catch(function (err) {
          setNotice({ err: true, text: "Failed to clear cache: " + String(err) });
        });
    }

    if (loading) {
      return h("div", { className: "ejr-root" }, h("p", null, "Loading settings..."));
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
          h("h2", { className: "ejr-title" }, "EN-JA Relay Settings"),
          h(
            "p",
            { className: "ejr-sub" },
            "Configure English reasoning, English assistant history replay, and post-processing translation."
          )
        ),
        h(
          "div",
          { className: "ejr-actions" },
          h("button", { className: "ejr-btn", onClick: loadAll, disabled: saving || testing }, "Reload"),
          h(
            "button",
            { className: "ejr-btn ejr-btn-primary", onClick: onSave, disabled: saving },
            saving ? "Saving..." : "Save Settings"
          )
        )
      ),
      notice &&
        h("div", { className: "ejr-status" + (notice.err ? " ejr-status-err" : "") }, notice.text),
      h(
        "section",
        { className: "ejr-card" },
        h("h3", null, "Translator Endpoint"),
        h(
          "div",
          { className: "ejr-grid" },
          h(
            "div",
            { className: "ejr-field" },
            h("label", null, "Endpoint URL (OpenAI-compatible /v1)"),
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
            h("label", null, "Translator Model"),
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
            h("label", null, "API Key (stored via Hermes .env)"),
            h("input", {
              className: "ejr-input",
              type: "password",
              value: newApiKey,
              placeholder: apiKeyConfigured ? "Configured (enter to replace)" : "Optional (leave empty if not required)",
              onChange: function (e) { setNewApiKey(e.target.value); },
            })
          ),
          h(
            "div",
            { className: "ejr-field" },
            h("label", null, "Target Language"),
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
            h("label", null, "Timeout (seconds)"),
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
            h("label", null, "Max Output Tokens"),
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
            testing ? "Testing..." : "Test Translation"
          )
        ),
        testResult &&
          h("div", { className: "ejr-status" + (testResult.err ? " ejr-status-err" : "") }, testResult.text)
      ),
      h(
        "section",
        { className: "ejr-card" },
        h("h3", null, "Split Prompts & History"),
        h(
          "label",
          { className: "ejr-check" },
          h("input", {
            type: "checkbox",
            checked: Boolean(settings.ignore_soul_md),
            onChange: function (e) { setField("ignore_soul_md", e.target.checked); },
          }),
          "Ignore profile SOUL.md for the main model and use Main Model Instructions below (or default Hermes identity when empty)"
        ),
        h(
          "label",
          { className: "ejr-check" },
          h("input", {
            type: "checkbox",
            checked: Boolean(settings.restore_english_history),
            onChange: function (e) { setField("restore_english_history", e.target.checked); },
          }),
          "Restore prior assistant turns to saved English originals before sending to the main model (" + historyRows + " cached)"
        ),
        h(
          "div",
          { className: "ejr-field" },
          h("label", null, "Main Model Instructions (Behavior & Execution / English recommended)"),
          h("textarea", {
            className: "ejr-textarea",
            value: settings.main_prompt || "",
            placeholder: "Leave empty to use default Hermes instructions plus the English-only output rule.",
            onChange: function (e) { setField("main_prompt", e.target.value); },
          })
        ),
        h(
          "div",
          { className: "ejr-field" },
          h("label", null, "Translator Instructions (Tone, Politeness & Persona)"),
          h("textarea", {
            className: "ejr-textarea",
            value: settings.translator_prompt || "",
            placeholder: "Example: Use polite Japanese (desu/masu) and concise phrasing.",
            onChange: function (e) { setField("translator_prompt", e.target.value); },
          })
        ),
        h(
          "div",
          { className: "ejr-actions" },
          h("button", { className: "ejr-btn", onClick: onClearHistory }, "Clear English History Cache")
        )
      ),
      h(
        "section",
        { className: "ejr-card" },
        h("h3", null, "Recent Activity Logs (Latest 20)"),
        h(
          "div",
          { className: "ejr-log-list" },
          logs.length === 0
            ? h("div", { className: "ejr-sub" }, "No log entries yet.")
            : logs.map(function (item, idx) {
                const summary =
                  item.action === "translated"
                    ? "translated | " +
                      item.latency_s +
                      "s | custom_style=" +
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
