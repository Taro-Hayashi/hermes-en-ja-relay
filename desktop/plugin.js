import React from 'react'

const h = React.createElement

function formatTs(ts) {
  if (!ts) return '-'
  try {
    return new Date(ts * 1000).toLocaleString()
  } catch (_) {
    return String(ts)
  }
}

const STYLES = {
  root: {
    maxWidth: '860px',
    display: 'flex',
    flexDirection: 'column',
    gap: '16px',
    padding: '4px 0 36px',
    fontSize: '13px',
    lineHeight: 1.5,
  },
  header: {
    display: 'flex',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
    gap: '12px',
    flexWrap: 'wrap',
  },
  title: {
    margin: '0 0 4px',
    fontSize: '18px',
    fontWeight: 600,
  },
  sub: {
    margin: 0,
    opacity: 0.7,
    fontSize: '12px',
  },
  card: {
    border: '1px solid var(--border, rgba(128,128,128,0.28))',
    borderRadius: '8px',
    padding: '16px 18px',
    display: 'flex',
    flexDirection: 'column',
    gap: '12px',
    background: 'var(--card, rgba(128,128,128,0.03))',
  },
  cardTitle: {
    margin: 0,
    fontSize: '14px',
    fontWeight: 600,
  },
  grid: {
    display: 'grid',
    gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
    gap: '12px',
  },
  field: {
    display: 'flex',
    flexDirection: 'column',
    gap: '5px',
  },
  label: {
    fontSize: '12px',
    fontWeight: 600,
  },
  hint: {
    fontSize: '11px',
    opacity: 0.7,
    margin: 0,
  },
  input: {
    width: '100%',
    boxSizing: 'border-box',
    border: '1px solid var(--border, rgba(128,128,128,0.38))',
    borderRadius: '6px',
    background: 'var(--background, transparent)',
    color: 'inherit',
    padding: '7px 10px',
    fontSize: '13px',
    fontFamily: 'inherit',
  },
  textarea: {
    width: '100%',
    boxSizing: 'border-box',
    minHeight: '160px',
    resize: 'vertical',
    border: '1px solid var(--border, rgba(128,128,128,0.38))',
    borderRadius: '6px',
    background: 'var(--background, transparent)',
    color: 'inherit',
    padding: '10px 12px',
    fontSize: '13px',
    lineHeight: 1.6,
    fontFamily: 'inherit',
  },
  check: {
    display: 'flex',
    alignItems: 'flex-start',
    gap: '8px',
    cursor: 'pointer',
    fontSize: '13px',
  },
  actions: {
    display: 'flex',
    gap: '8px',
    flexWrap: 'wrap',
    alignItems: 'center',
  },
  btn: {
    border: '1px solid var(--border, rgba(128,128,128,0.4))',
    borderRadius: '6px',
    background: 'transparent',
    color: 'inherit',
    padding: '7px 14px',
    fontSize: '12px',
    fontWeight: 500,
    cursor: 'pointer',
  },
  btnPrimary: {
    border: '1px solid transparent',
    borderRadius: '6px',
    background: 'var(--primary, #2563eb)',
    color: 'var(--primary-foreground, #ffffff)',
    padding: '7px 16px',
    fontSize: '12px',
    fontWeight: 600,
    cursor: 'pointer',
  },
  notice: {
    padding: '10px 12px',
    borderRadius: '6px',
    border: '1px solid var(--border, rgba(128,128,128,0.35))',
    fontSize: '12px',
    whiteSpace: 'pre-wrap',
  },
  noticeErr: {
    padding: '10px 12px',
    borderRadius: '6px',
    border: '1px solid #dc2626',
    color: '#dc2626',
    fontSize: '12px',
    whiteSpace: 'pre-wrap',
  },
  logList: {
    display: 'flex',
    flexDirection: 'column',
    gap: '8px',
    maxHeight: '300px',
    overflowY: 'auto',
  },
  logItem: {
    border: '1px solid var(--border, rgba(128,128,128,0.22))',
    borderRadius: '6px',
    padding: '8px 10px',
    fontSize: '12px',
    fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
  },
  logMeta: {
    opacity: 0.72,
    marginBottom: '4px',
  },
}

function EnJaRelaySettings({ ctx }) {
  const [loading, setLoading] = React.useState(true)
  const [saving, setSaving] = React.useState(false)
  const [testing, setTesting] = React.useState(false)
  const [settings, setSettings] = React.useState({
    translator_url: '',
    translator_model: '',
    translator_timeout: 120,
    translator_temperature: 0.2,
    translator_max_tokens: 3072,
    target_language: 'Japanese',
    ignore_soul_md: true,
    restore_english_history: true,
    main_prompt: '',
    translator_prompt: '',
  })
  const [apiKeyConfigured, setApiKeyConfigured] = React.useState(false)
  const [newApiKey, setNewApiKey] = React.useState('')
  const [historyRows, setHistoryRows] = React.useState(0)
  const [logs, setLogs] = React.useState([])
  const [notice, setNotice] = React.useState(null)
  const [testResult, setTestResult] = React.useState(null)

  const loadAll = React.useCallback(() => {
    setLoading(true)
    setNotice(null)
    Promise.all([ctx.rest('/settings'), ctx.rest('/logs?limit=20')])
      .then(([s, l]) => {
        if (s && s.ok) {
          setSettings(s.settings)
          setApiKeyConfigured(Boolean(s.api_key_configured))
          setHistoryRows(Number(s.history_map_rows || 0))
        } else {
          setNotice({ err: true, text: 'Failed to load settings: ' + (s?.error || 'Unknown error') })
        }
        if (l && l.ok) {
          setLogs(l.logs || [])
        }
      })
      .catch(err => {
        setNotice({
          err: true,
          text:
            'Could not reach the en-ja-relay backend API in the active profile.\n' +
            'Switch to a profile where en-ja-relay is enabled and reload.\nDetails: ' +
            String(err?.message || err),
        })
      })
      .finally(() => setLoading(false))
  }, [ctx])

  React.useEffect(() => {
    loadAll()
  }, [loadAll])

  const setField = (key, value) => {
    setSettings(prev => ({ ...prev, [key]: value }))
  }

  const onSave = () => {
    setSaving(true)
    setNotice(null)
    const body = { settings }
    if (newApiKey.trim()) {
      body.translator_api_key = newApiKey.trim()
    }
    ctx
      .rest('/settings', { method: 'POST', body })
      .then(res => {
        if (res && res.ok) {
          setSettings(res.settings)
          setApiKeyConfigured(Boolean(res.api_key_configured))
          setHistoryRows(Number(res.history_map_rows || 0))
          setNewApiKey('')
          setNotice({ err: false, text: 'Settings saved. Changes take effect on the next turn without restarting.' })
        } else {
          setNotice({ err: true, text: 'Failed to save settings: ' + (res?.error || 'Unknown error') })
        }
      })
      .catch(err => setNotice({ err: true, text: 'Save error: ' + String(err?.message || err) }))
      .finally(() => setSaving(false))
  }

  const onTest = () => {
    setTesting(true)
    setTestResult(null)
    const body = {
      translator_url: settings.translator_url,
      translator_model: settings.translator_model,
      target_language: settings.target_language,
      translator_prompt: settings.translator_prompt,
    }
    if (newApiKey.trim()) {
      body.translator_api_key = newApiKey.trim()
    }
    ctx
      .rest('/test-translator', { method: 'POST', body })
      .then(res => {
        if (res && res.ok) {
          setTestResult({
            err: false,
            text: `Translation succeeded (${res.latency_s}s)\nSource: ${res.sample}\nOutput: ${res.translated}`,
          })
        } else {
          setTestResult({ err: true, text: 'Translation test failed: ' + (res?.error || 'Unknown error') })
        }
      })
      .catch(err => setTestResult({ err: true, text: 'Translation test error: ' + String(err?.message || err) }))
      .finally(() => setTesting(false))
  }

  const onClearHistory = () => {
    ctx
      .rest('/clear-history-map', { method: 'POST', body: {} })
      .then(res => {
        if (res && res.ok) {
          setHistoryRows(0)
          setNotice({ err: false, text: 'Cleared the English history cache.' })
        }
      })
      .catch(err => setNotice({ err: true, text: 'Failed to clear cache: ' + String(err?.message || err) }))
  }

  if (loading) {
    return h('div', { style: STYLES.root }, h('p', { style: STYLES.sub }, 'Loading settings...'))
  }

  return h(
    'div',
    { style: STYLES.root },
    h(
      'div',
      { style: STYLES.header },
      h(
        'div',
        null,
        h('h2', { style: STYLES.title }, 'EN-JA Relay Settings'),
        h(
          'p',
          { style: STYLES.sub },
          'Configure English reasoning, English assistant history replay, and post-processing translation.'
        )
      ),
      h(
        'div',
        { style: STYLES.actions },
        h('button', { style: STYLES.btn, onClick: loadAll, disabled: saving || testing }, 'Reload'),
        h(
          'button',
          { style: STYLES.btnPrimary, onClick: onSave, disabled: saving },
          saving ? 'Saving...' : 'Save Settings'
        )
      )
    ),
    notice && h('div', { style: notice.err ? STYLES.noticeErr : STYLES.notice }, notice.text),
    h(
      'section',
      { style: STYLES.card },
      h('h3', { style: STYLES.cardTitle }, 'Split Prompts & History'),
      h(
        'label',
        { style: STYLES.check },
        h('input', {
          type: 'checkbox',
          checked: Boolean(settings.ignore_soul_md),
          onChange: e => setField('ignore_soul_md', e.target.checked),
        }),
        h(
          'span',
          null,
          'Ignore profile SOUL.md for the main model and use Main Model Instructions below (or default Hermes identity when empty)'
        )
      ),
      h(
        'label',
        { style: STYLES.check },
        h('input', {
          type: 'checkbox',
          checked: Boolean(settings.restore_english_history),
          onChange: e => setField('restore_english_history', e.target.checked),
        }),
        h(
          'span',
          null,
          `Restore prior assistant turns to saved English originals before sending to the main model (${historyRows} cached)`
        )
      ),
      h(
        'div',
        { style: STYLES.field },
        h('label', { style: STYLES.label }, 'Main Model Instructions (Behavior & Execution)'),
        h(
          'p',
          { style: STYLES.hint },
          'Instructions sent to the main reasoning model (English recommended). Leave empty to use the default Hermes identity plus the English-only output rule.'
        ),
        h('textarea', {
          style: STYLES.textarea,
          rows: 7,
          value: settings.main_prompt || '',
          placeholder: 'Leave empty to use default Hermes instructions.',
          onChange: e => setField('main_prompt', e.target.value),
        })
      ),
      h(
        'div',
        { style: STYLES.field },
        h('label', { style: STYLES.label }, 'Translator Instructions (Tone, Politeness & Persona)'),
        h(
          'p',
          { style: STYLES.hint },
          'Optional tone, politeness, and persona instructions applied during translation. Leave empty for a neutral translation.'
        ),
        h('textarea', {
          style: STYLES.textarea,
          rows: 7,
          value: settings.translator_prompt || '',
          placeholder: 'Example: Use polite Japanese (desu/masu) and concise phrasing.',
          onChange: e => setField('translator_prompt', e.target.value),
        })
      ),
      h(
        'div',
        { style: STYLES.actions },
        h(
          'button',
          { style: STYLES.btn, onClick: onTest, disabled: testing },
          testing ? 'Testing...' : 'Test Translation'
        ),
        h('button', { style: STYLES.btn, onClick: onClearHistory }, 'Clear English History Cache')
      ),
      testResult && h('div', { style: testResult.err ? STYLES.noticeErr : STYLES.notice }, testResult.text)
    ),
    h(
      'section',
      { style: STYLES.card },
      h('h3', { style: STYLES.cardTitle }, 'Translator Endpoint'),
      h(
        'div',
        { style: STYLES.grid },
        h(
          'div',
          { style: STYLES.field },
          h('label', { style: STYLES.label }, 'Endpoint URL (OpenAI-compatible /v1)'),
          h('input', {
            style: STYLES.input,
            type: 'text',
            value: settings.translator_url || '',
            placeholder: 'http://127.0.0.1:8002/v1',
            onChange: e => setField('translator_url', e.target.value),
          })
        ),
        h(
          'div',
          { style: STYLES.field },
          h('label', { style: STYLES.label }, 'Translator Model'),
          h('input', {
            style: STYLES.input,
            type: 'text',
            value: settings.translator_model || '',
            placeholder: 'gemma4-12b-qat-q4',
            onChange: e => setField('translator_model', e.target.value),
          })
        ),
        h(
          'div',
          { style: STYLES.field },
          h('label', { style: STYLES.label }, 'API Key (stored via Hermes .env)'),
          h('input', {
            style: STYLES.input,
            type: 'password',
            value: newApiKey,
            placeholder: apiKeyConfigured ? 'Configured (enter to replace)' : 'Optional (leave empty if not required)',
            onChange: e => setNewApiKey(e.target.value),
          })
        ),
        h(
          'div',
          { style: STYLES.field },
          h('label', { style: STYLES.label }, 'Target Language'),
          h('input', {
            style: STYLES.input,
            type: 'text',
            value: settings.target_language || 'Japanese',
            onChange: e => setField('target_language', e.target.value),
          })
        ),
        h(
          'div',
          { style: STYLES.field },
          h('label', { style: STYLES.label }, 'Timeout (seconds)'),
          h('input', {
            style: STYLES.input,
            type: 'number',
            value: settings.translator_timeout,
            onChange: e => setField('translator_timeout', Number(e.target.value)),
          })
        ),
        h(
          'div',
          { style: STYLES.field },
          h('label', { style: STYLES.label }, 'Temperature'),
          h('input', {
            style: STYLES.input,
            type: 'number',
            step: '0.05',
            min: '0',
            max: '2',
            value: settings.translator_temperature,
            onChange: e => setField('translator_temperature', Number(e.target.value)),
          })
        ),
        h(
          'div',
          { style: STYLES.field },
          h('label', { style: STYLES.label }, 'Max Output Tokens'),
          h('input', {
            style: STYLES.input,
            type: 'number',
            value: settings.translator_max_tokens,
            onChange: e => setField('translator_max_tokens', Number(e.target.value)),
          })
        )
      )
    ),
    h(
      'section',
      { style: STYLES.card },
      h('h3', { style: STYLES.cardTitle }, 'Recent Activity Logs (Latest 20)'),
      h(
        'div',
        { style: STYLES.logList },
        logs.length === 0
          ? h('div', { style: STYLES.sub }, 'No log entries yet.')
          : logs.map((item, idx) => {
              const summary =
                item.action === 'translated'
                  ? `translated | ${item.latency_s}s | custom_style=${Boolean(item.custom_style)} | fallback=${Boolean(item.fallback)}`
                  : `${item.action} | identity=${item.identity_mode || '-'} | soul_replaced=${Boolean(item.soul_replaced)} | restored_en=${item.restored_count || 0}`
              return h(
                'div',
                { style: STYLES.logItem, key: idx },
                h('div', { style: STYLES.logMeta }, `${formatTs(item.ts)} — ${summary}`),
                item.src_preview && h('div', null, item.src_preview)
              )
            })
      )
    )
  )
}

export default {
  id: 'en-ja-relay',
  name: 'EN-JA Relay',
  description: 'Settings page for English reasoning, history replay, split prompts, and translation testing.',
  register(ctx) {
    ctx.registerSettingsPage?.({
      id: 'main',
      title: 'EN-JA Relay',
      icon: 'globe',
      render: () => h(EnJaRelaySettings, { ctx }),
    })
  },
}
