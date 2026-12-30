// AI 패널의 질문 탭: 대화와 입력 칸
import { useEffect, useMemo, useRef, useState } from 'react'
import { useKept } from '../../library/kept'
import { flashEl, quotePreview, revealQuote } from '../answerquote'
import { fmtUsd } from '../../shared/api'
import { IconBack, IconClose } from '../../shared/icons'
import { hidePartialMarker } from '../../shared/markdown'
import type { Message } from '../../shared/types'
import { IS_WEB } from '../../release'
import { t } from '../../i18n'
import { Answer } from './Answer'
import { askDraft, type Props } from './props'

const actionLabel = (k: string): string | undefined =>
  ({ translate: t('ai.action.translate'), explain: t('ai.action.explain'), ask: t('ai.action.ask'), region: t('ai.action.region') })[k]

/** 내 질문 말풍선의 '답변 인용'. onJump가 있으면(인용한 답이 대화에 있으면) 눌러서 그 답으로 옮겨 간다 */
function QuotedAnswer({ text, onJump }: { text: string; onJump?: () => void }) {
  const go = onJump && {
    role: 'button',
    tabIndex: 0,
    onClick: onJump,
    onKeyDown: (e: React.KeyboardEvent) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault()
        onJump()
      }
    },
  }
  return (
    <blockquote className={'quote answer-quote' + (go ? ' jump' : '')} title={go ? t('ai.toQuoted') : text} {...go}>
      <span className="quote-label">{t('ai.answerQuote')}</span>
      {quotePreview(text, 400)}
    </blockquote>
  )
}

export function ChatTab(p: Props) {
  const [q, setQ] = useKept(askDraft(p.pid), '') // 쓰던 질문(다른 탭·논문·서재에 갔다 오거나 패널을 닫아도 남게)
  const listRef = useRef<HTMLDivElement>(null)
  // 맨 아래를 보고 있을 때만 새로 쓰이는 답을 따라 내려간다. 위로 올려 읽는 중이면 그 자리에 둔다(맨 아래로 내리면 다시 따라감)
  const follow = useRef(true)
  const count = p.messages.length
  const lastLen = count ? p.messages[count - 1].content.length : 0
  // 말풍선의 '답변 인용'을 눌러 그 답으로 옮겨 가기 전 자리(돌아가면 그 질문을 깜박인다)
  const [back, setBack] = useState<{ top: number; msg: number } | null>(null)
  useEffect(() => {
    follow.current = true // 새 질문을 보내면(또는 탭을 처음 열면) 맨 아래로
    setBack(null)
  }, [count])
  const jumpToQuote = (m: Message) => {
    const aq = m.payload?.answerQuote
    const list = listRef.current
    const ans = aq?.msg ? (list?.querySelector(`[data-quote-msg="${aq.msg}"]`) as HTMLElement | null) : null
    if (!list || !ans) return
    follow.current = false
    setBack({ top: list.scrollTop, msg: m.id })
    revealQuote(list, ans, aq.text)
  }
  const goBack = () => {
    const list = listRef.current
    if (!list || !back) return
    follow.current = false
    list.scrollTop = back.top
    flashEl(list.querySelector(`[data-msg="${back.msg}"]`))
    setBack(null)
  }
  const ids = useMemo(() => new Set(p.messages.map((m) => m.id)), [p.messages])
  useEffect(() => {
    const el = listRef.current
    if (el && follow.current) el.scrollTop = el.scrollHeight
  }, [count, lastLen])
  // 원문 위의 질문 표시를 누르면 그 질문으로(위 effect가 맨 아래로 내린 뒤에 돈다)
  useEffect(() => {
    const el = p.focusMsg ? (listRef.current?.querySelector(`[data-msg="${p.focusMsg.id}"]`) as HTMLElement | null) : null
    if (!el) return
    follow.current = false
    el.scrollIntoView({ block: 'start' })
    flashEl(el)
  }, [p.focusMsg])

  const send = () => {
    const text = q.trim()
    if (!text && !p.pending.region) return
    if (p.onSend(text)) setQ('')
  }

  return (
    <div className="chat">
      <div
        className="chat-list"
        ref={listRef}
        onScroll={(e) => {
          const el = e.currentTarget
          follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40
        }}
      >
        {!p.messages.length ? (
          <div className="empty">
            <p>{t('ai.chat.empty1')}</p>
            <p>{t('ai.chat.empty2')}</p>
          </div>
        ) : null}
        {p.messages.map((m) => (
          <div key={m.id} className={'msg ' + m.role} data-msg={m.id}>
            {m.role === 'user' ? (
              <>
                <div className="msg-head">{actionLabel(m.action) || t('ai.action.ask')}</div>
                {m.payload?.cropUrl ? <img className="msg-crop" src={m.payload.cropUrl} alt={t('ai.regionAlt')} /> : null}
                {m.payload?.selection?.text ? (
                  <blockquote className="quote" title={m.payload.selection.text}>
                    {m.payload.selection.text.length > 400 ? m.payload.selection.text.slice(0, 400) + '…' : m.payload.selection.text}
                    {m.payload.selection.page ? <span className="quote-page">p.{m.payload.selection.page}</span> : null}
                  </blockquote>
                ) : null}
                {m.payload?.answerQuote?.text ? (
                  <QuotedAnswer text={m.payload.answerQuote.text} onJump={ids.has(m.payload.answerQuote.msg) ? () => jumpToQuote(m) : undefined} />
                ) : null}
                {m.payload?.question ? <div className="msg-q">{m.payload.question}</div> : null}
              </>
            ) : (
              <>
                {m.streaming && !m.content ? (
                  <div className="job-line">
                    <span className="spinner" />{' '}
                    {m.status === 'math' ? t('ai.st.math') : m.status === 'thinking' ? t('ai.st.thinking') : t('ai.st.writing')}
                  </div>
                ) : null}
                <Answer md={m.streaming ? hidePartialMarker(m.content) : m.content} citations={m.payload?.citations || []} onCite={p.onCite} lookup={p.segLookup} msg={m.id} />
                {!m.streaming ? (
                  <div className="msg-meta">
                    {m.payload?.cached ? t('ai.cached') : ''}
                    {m.payload?.model || ''}
                    {m.payload?.usage?.costUsd ? ` · ${fmtUsd(m.payload.usage.costUsd)}` : m.payload?.engine === 'claude_code' && m.payload?.usage ? t('ai.subUsage') : ''}
                  </div>
                ) : null}
              </>
            )}
          </div>
        ))}
      </div>
      {back ? (
        <div className="xref-back chat-back" role="group" aria-label={t('ai.back')}>
          <button className="btn small" onClick={goBack} title={t('ai.backTitle')}>
            <IconBack /> {t('ai.back')}
          </button>
          <button className="btn icon small" onClick={() => setBack(null)} aria-label={t('c.close')} title={t('c.close')}>
            <IconClose />
          </button>
        </div>
      ) : null}
      <div className="chat-input">
        {p.pending.sel || p.pending.region ? (
          <div className="attached">
            <span className="attached-label">{p.pending.region ? t('ai.attRegion')(p.pending.region.page) : t('ai.attSel')(p.pending.sel!.page)}</span>
            {p.pending.sel ? <span className="attached-text">{p.pending.sel.text.slice(0, 120)}</span> : null}
            <button className="x" aria-label={t('ai.unattach')} onClick={p.clearPending}>
              ×
            </button>
          </div>
        ) : null}
        {p.pending.quote ? (
          <div className="attached" title={p.pending.quote.text}>
            <span className="attached-label">{t('ai.quotedAnswer')}</span>
            <span className="attached-text">{quotePreview(p.pending.quote.text, 200)}</span>
            <button className="x" aria-label={t('aq.unquote')} onClick={p.clearQuote}>
              ×
            </button>
          </div>
        ) : null}
        <textarea
          ref={p.inputRef}
          value={q}
          placeholder={!p.keyConfigured ? t('ai.ph.noAi') : p.pending.quote ? t('ai.ph.quote') : t('ai.ph.paper')}
          disabled={!p.keyConfigured}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault()
              if (!p.streaming) send()
            }
          }}
          rows={3}
        />
        <div className="chat-actions">
          <button className="btn small ghost" onClick={() => confirm(t('ai.chat.clearConfirm')) && p.onClearChat()} disabled={!p.messages.length || p.streaming}>
            {t('ai.chat.clear')}
          </button>
          {p.streaming ? (
            <button className="btn small" onClick={p.onStop}>
              {t('c.stop')}
            </button>
          ) : (
            <button className="btn small primary" onClick={send} disabled={!p.keyConfigured || (!q.trim() && !p.pending.region)}>
              {t('c.send')}
            </button>
          )}
        </div>
        <div className="muted tiny">{IS_WEB ? t('ai.chat.footDemo')(p.models.qa) : t('ai.chat.foot')(p.models.qa, p.engine === 'api')}</div>
      </div>
    </div>
  )
}
