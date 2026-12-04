import React from 'react'

const h = React.createElement

function formatTs(ts) {
  if (!ts) return '-'
  try {
    return new Date(ts * 1000).toLocaleString('ja-JP')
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
          setNotice({ err: true, text: '設定の読み込みに失敗しました: ' + (s?.error || '不明なエラー') })
        }
        if (l && l.ok) {
          setLogs(l.logs || [])
        }
      })
      .catch(err => {
        setNotice({
          err: true,
          text:
            'このプロファイルでは en-ja-relay のバックエンド API に接続できませんでした。\n' +
            'プロファイルを en-ja-relay を有効化したプロファイルへ切り替えて再読み込みしてください。\n詳細: ' +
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
          setNotice({ err: false, text: '設定を保存しました。次のターンから再起動なしで反映されます。' })
        } else {
          setNotice({ err: true, text: '保存に失敗しました: ' + (res?.error || '不明なエラー') })
        }
      })
      .catch(err => setNotice({ err: true, text: '保存エラー: ' + String(err?.message || err) }))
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
            text: `翻訳成功 (${res.latency_s}秒)\n原文: ${res.sample}\n出力: ${res.translated}`,
          })
        } else {
          setTestResult({ err: true, text: '翻訳テスト失敗: ' + (res?.error || '不明なエラー') })
        }
      })
      .catch(err => setTestResult({ err: true, text: '翻訳テストエラー: ' + String(err?.message || err) }))
      .finally(() => setTesting(false))
  }

  const onClearHistory = () => {
    ctx
      .rest('/clear-history-map', { method: 'POST', body: {} })
      .then(res => {
        if (res && res.ok) {
          setHistoryRows(0)
          setNotice({ err: false, text: '英語履歴キャッシュを削除しました。' })
        }
      })
      .catch(err => setNotice({ err: true, text: '削除エラー: ' + String(err?.message || err) }))
  }

  if (loading) {
    return h('div', { style: STYLES.root }, h('p', { style: STYLES.sub }, '設定を読み込んでいます...'))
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
        h('h2', { style: STYLES.title }, 'EN-JA Relay 設定'),
        h(
          'p',
          { style: STYLES.sub },
          'メインモデルの英語推論・英語履歴復元と、翻訳モデルによる日本語化を設定します。'
        )
      ),
      h(
        'div',
        { style: STYLES.actions },
        h('button', { style: STYLES.btn, onClick: loadAll, disabled: saving || testing }, '再読み込み'),
        h(
          'button',
          { style: STYLES.btnPrimary, onClick: onSave, disabled: saving },
          saving ? '保存中...' : '設定を保存'
        )
      )
    ),
    notice && h('div', { style: notice.err ? STYLES.noticeErr : STYLES.notice }, notice.text),
    h(
      'section',
      { style: STYLES.card },
      h('h3', { style: STYLES.cardTitle }, '2分割プロンプト'),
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
          'プロファイルの SOUL.md を無視し、下のメインモデル向け指示（空欄時は Hermes デフォルト）を使う'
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
          `過去の assistant 履歴を保存済みの英語原文へ戻してメインモデルへ送る（保存件数: ${historyRows}件）`
        )
      ),
      h(
        'div',
        { style: STYLES.field },
        h('label', { style: STYLES.label }, 'メインモデル向け指示（実行方針・行動ルール）'),
        h(
          'p',
          { style: STYLES.hint },
          '推論・ツール実行を担当するメインモデルへ渡す指示を直接記入します（英語推奨）。空欄時は Hermes 本体のデフォルト指示＋英語出力ルールを使います。'
        ),
        h('textarea', {
          style: STYLES.textarea,
          rows: 7,
          value: settings.main_prompt || '',
          placeholder: '空欄時は Hermes デフォルトの動作指示を使用します。',
          onChange: e => setField('main_prompt', e.target.value),
        })
      ),
      h(
        'div',
        { style: STYLES.field },
        h('label', { style: STYLES.label }, '翻訳モデル向け指示（口調・性格・呼び方）'),
        h(
          'p',
          { style: STYLES.hint },
          'ユーザーへ返す日本語の口調・敬語・呼び方・文体を直接記入します。空欄時は中立で自然な標準日本語訳になります。'
        ),
        h('textarea', {
          style: STYLES.textarea,
          rows: 7,
          value: settings.translator_prompt || '',
          placeholder: '例: 丁寧な敬語で回答し、ユーザーのことは「〇〇」と呼んでください。（空欄時は中立な標準日本語訳）',
          onChange: e => setField('translator_prompt', e.target.value),
        })
      ),
      h(
        'div',
        { style: STYLES.actions },
        h(
          'button',
          { style: STYLES.btn, onClick: onTest, disabled: testing },
          testing ? '翻訳テスト中...' : '現在の口調で翻訳テストを実行'
        ),
        h('button', { style: STYLES.btn, onClick: onClearHistory }, '英語履歴キャッシュをクリア')
      ),
      testResult && h('div', { style: testResult.err ? STYLES.noticeErr : STYLES.notice }, testResult.text)
    ),
    h(
      'section',
      { style: STYLES.card },
      h('h3', { style: STYLES.cardTitle }, '翻訳モデル接続設定'),
      h(
        'div',
        { style: STYLES.grid },
        h(
          'div',
          { style: STYLES.field },
          h('label', { style: STYLES.label }, '翻訳エンドポイント URL (OpenAI 互換 /v1)'),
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
          h('label', { style: STYLES.label }, '翻訳モデル名'),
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
          h('label', { style: STYLES.label }, '翻訳 API キー（.env に保存）'),
          h('input', {
            style: STYLES.input,
            type: 'password',
            value: newApiKey,
            placeholder: apiKeyConfigured ? '設定済み（変更時のみ入力）' : '未設定（認証不要なら空欄）',
            onChange: e => setNewApiKey(e.target.value),
          })
        ),
        h(
          'div',
          { style: STYLES.field },
          h('label', { style: STYLES.label }, '出力言語'),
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
          h('label', { style: STYLES.label }, 'タイムアウト（秒）'),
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
          h('label', { style: STYLES.label }, '最大出力トークン数'),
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
      h('h3', { style: STYLES.cardTitle }, '直近の動作ログ（最新20件）'),
      h(
        'div',
        { style: STYLES.logList },
        logs.length === 0
          ? h('div', { style: STYLES.sub }, 'まだログはありません。')
          : logs.map((item, idx) => {
              const summary =
                item.action === 'translated'
                  ? `翻訳完了 | ${item.latency_s}秒 | 口調指定=${Boolean(item.custom_style)} | フォールバック=${Boolean(item.fallback)}`
                  : `${item.action} | 指示=${item.identity_mode || '-'} | SOUL無視=${Boolean(item.soul_replaced)} | 英語履歴復元=${item.restored_count || 0}件`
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
  description: '英語推論・英語履歴復元と日本語翻訳リレーの専用設定画面（大きなプロンプト入力欄・翻訳テスト付き）',
  register(ctx) {
    ctx.registerSettingsPage?.({
      id: 'main',
      title: 'EN-JA Relay',
      icon: 'globe',
      render: () => h(EnJaRelaySettings, { ctx }),
    })
  },
}
