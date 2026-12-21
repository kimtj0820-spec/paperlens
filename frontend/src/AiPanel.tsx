import { useEffect, useMemo, useRef, useState } from 'react'
import { flashEl, quotePreview, revealQuote, type AnswerQuote } from './answerquote'
import { fmtDate, fmtUsd } from './api'
import { IconBack, IconClose } from './icons'
import { findSentence, sentenceRanges } from './citeflash'
import { attachLinkPreview, type HoverLink, type PreviewContent } from './linkpreview'
import { hidePartialMarker, renderAnswer, type SegLookup } from './markdown'
import type { Job, Message, Region, Report, Selection, SettingsView, Structure, Summary, Usage } from './types'
import { IS_WEB, REPORTS } from './release'
import { scHint } from './shortcuts'
import { t, useLang } from './i18n'
import { warnDetail, warnText } from './warnings'

/** note: AI를 쓰지 않는 노트(글과 이 논문의 그림·표). multi: 여러 논문 대화(서재 대화의 근거를 눌러 열었을 때만 보인다) */
export type AiTab = 'summary' | 'chat' | 'note' | 'info' | 'multi'

type Props = {
  tab: AiTab
  setTab: (t: AiTab) => void
  structure: Structure | null
  keyConfigured: boolean
  models: Record<string, string>
  // 요약
  summary: Summary | null
  summaryJob: Job | null
  onMakeSummary: (force: boolean) => void
  onCancelJob: (id: string) => void
  // 대화
  messages: Message[]
  streaming: boolean
  /** quote: 답에서 골라 인용한 글(답 일부를 골라 '질문하기'를 누르면) */
  pending: { sel: Selection | null; region: Region | null; quote?: AnswerQuote | null }
  clearPending: () => void
  clearQuote: () => void
  onSend: (question: string) => void
  onStop: () => void
  onClearChat: () => void
  /** 원문 위의 질문 표시를 눌렀을 때 보여 줄 질문(대화 번호) */
  focusMsg: { id: number; nonce: number } | null
  // 정보
  usage: { items: (Usage & { task: string; model: string; calls: number })[]; totalCostUsd: number } | null
  /** latest: 처음 쓴 모델 대신 지금 기본 모델로(예전 논문을 새 모델로 옮기기) */
  onReanalyze: (latest?: boolean) => void
  /** 새 논문을 분석할 모델(설정의 layout) */
  latestLayout?: SettingsView['layout']
  onClearTranslations: () => void
  /** 레이아웃 신고(영역 막대의 '이상해요') */
  reports: Report[]
  onGoPage: (page: number) => void
  onDeleteReport: (id: number) => void
  /** '확인해 보세요' 쪽을 한 번 눌러 신고(쪽 전체) */
  onReportPage: (page: number, note: string) => void
  onCite: (seg: string, quote?: string) => void
  onOpenSettings: (tab?: string) => void
  inputRef: React.RefObject<HTMLTextAreaElement | null>
  segLookup: SegLookup
  engine: string
  onClose: () => void
  /** 여러 논문 대화(ChatRoom). 있으면 '여러 논문' 탭이 생긴다 */
  multi?: React.ReactNode
  /** 노트 탭(NoteTab) */
  notes: React.ReactNode
}

const taskLabel = (k: string): string | undefined =>
  ({ translate: t('ai.task.translate'), glossary: t('ai.task.glossary'), summary: t('ai.task.summary'), qa: t('ai.task.qa'), folder: t('ai.task.folder'), chat: t('ai.task.chat'), pair: t('ai.task.pair') })[k]
const actionLabel = (k: string): string | undefined =>
  ({ translate: t('ai.action.translate'), explain: t('ai.action.explain'), ask: t('ai.action.ask'), region: t('ai.action.region') })[k]

type CiteTarget = { seg: string; quote: string }

/** 근거 칩에 마우스를 올려 두면 보이는 내용: 근거 문장(옮긴 글이 든 문장)을 칠하고 앞뒤 문장을 함께, 문장을 모르면 문단 */
export function citeContent(lookup: SegLookup | undefined, ct: CiteTarget): PreviewContent | null {
  const info = lookup?.(ct.seg)
  if (!info) return null
  const body = document.createElement('p')
  body.className = 'pl-link-pop-ref'
  const f = ct.quote ? findSentence(info.text, ct.quote) : null
  if (!f) body.textContent = info.text
  else {
    const sents = sentenceRanges(info.text)
    const from = sents[Math.max(0, f.index - 1)][0]
    const to = sents[Math.min(sents.length - 1, f.index + 1)][1]
    const mark = document.createElement('mark')
    mark.className = 'pl-link-pop-mark'
    mark.textContent = info.text.slice(f.range[0], f.range[1])
    body.append((from > 0 ? '… ' : '') + info.text.slice(from, f.range[0]), mark, info.text.slice(f.range[1], to) + (to < info.text.length ? ' …' : ''))
  }
  return { title: t('ai.citeTitle')(info.page), body }
}

/** 마우스 아래의 근거 칩(sel에 맞는 단추)을 미리보기 창에 넘길 링크로. AI 패널 답과 원문 위 카드 답이 함께 쓴다 */
export function citeLink(ev: MouseEvent, sel: string, go: (b: HTMLElement, t: CiteTarget) => void): HoverLink<CiteTarget> | null {
  const b = (ev.target as Element).closest?.(sel) as HTMLElement | null
  const seg = b?.dataset.seg
  if (!b || !seg) return null
  const t = { seg, quote: b.dataset.quote || '' }
  return { id: `c:${seg}:${t.quote}`, rect: () => b.getBoundingClientRect(), target: () => t, go: () => go(b, t) }
}

/** msg: 이 답의 대화 번호. 주면 답의 글을 골라 인용해 다시 물을 수 있다(data-quote-msg, answerquote.ts) */
function Answer({ md, citations, onCite, lookup, msg }: { md: string; citations: any[]; onCite: (seg: string, quote?: string) => void; lookup?: SegLookup; msg?: number }) {
  const lang = useLang() // 근거 칩의 aria-label·'논문 밖 정보' 이름표가 화면 언어를 따르게
  const html = useMemo(() => renderAnswer(md, citations, lookup), [md, citations, lookup, lang])
  const ref = useRef<HTMLDivElement>(null)
  const latest = useRef({ lookup, onCite })
  latest.current = { lookup, onCite }
  // 근거 칩에 마우스를 올려 두면 링크 미리보기와 같은 창으로 근거 문장을 보여 준다
  useEffect(() => {
    const ctl = attachLinkPreview<CiteTarget>(
      ref.current!,
      (ev) => citeLink(ev, 'button.cite', (_, t) => latest.current.onCite(t.seg, t.quote || undefined)),
      async (t) => citeContent(latest.current.lookup, t),
    )
    return ctl.destroy
  }, [])
  return (
    <div
      ref={ref}
      className="answer"
      data-quote-msg={msg}
      dangerouslySetInnerHTML={{ __html: html }}
      onClick={(e) => {
        const b = (e.target as HTMLElement).closest('.cite') as HTMLElement | null
        if (b?.dataset.seg) onCite(b.dataset.seg, b.dataset.quote || undefined)
      }}
    />
  )
}

export function AiPanel(p: Props) {
  return (
    <div className="ai-panel">
      <div className="tabs" role="tablist">
        {(
          [
            ['summary', t('ai.tab.summary')],
            ['chat', t('ai.tab.chat')],
            ['note', t('ai.tab.note')],
            ['info', t('ai.tab.info')],
            ...(p.multi ? [['multi', t('ai.tab.multi')]] : []),
          ] as [AiTab, string][]
        ).map(([k, label]) => (
          <button key={k} role="tab" aria-selected={p.tab === k} className={'tab' + (p.tab === k ? ' on' : '')} title={label + scHint(`tab-${k}`)} onClick={() => p.setTab(k)}>
            {label}
            {k === 'info' && REPORTS && p.structure?.warnings.some((w) => w.level !== 'info') ? <span className="dot" /> : null}
          </button>
        ))}
        {/* 좁은 화면에서는 패널이 화면을 덮으므로 여기서 닫는다 */}
        <button className="tab ai-close" onClick={p.onClose} aria-label={t('ai.closePanel')} title={t('c.close')}>
          <IconClose />
        </button>
      </div>
      <div className="tab-body">
        {p.tab === 'summary' && <SummaryTab {...p} />}
        {p.tab === 'chat' && <ChatTab {...p} />}
        {p.tab === 'note' && p.notes}
        {p.tab === 'info' && <InfoTab {...p} />}
        {p.tab === 'multi' && p.multi}
      </div>
    </div>
  )
}

function SummaryTab(p: Props) {
  const job = p.summaryJob && p.summaryJob.status === 'running' ? p.summaryJob : null
  if (!p.keyConfigured)
    return (
      <div className="empty">
        <p>{t('ai.sum.needAi')}</p>
        <button className="btn primary" onClick={() => p.onOpenSettings('ai')}>
          {t('ai.setupAi')}
        </button>
      </div>
    )
  if (job) {
    const partial = job.partial
    return (
      <div className="summary">
        <div className="job-line">
          <span className="spinner" /> {job.message || t('ai.sum.working')}
          <button className="btn small" onClick={() => p.onCancelJob(job.id)}>
            {t('c.cancel')}
          </button>
        </div>
        {partial?.markdown ? <Answer md={hidePartialMarker(partial.markdown)} citations={partial.citations || []} onCite={p.onCite} lookup={p.segLookup} /> : null}
      </div>
    )
  }
  if (!p.summary)
    return (
      <div className="empty">
        <p>{t('ai.sum.intro')}</p>
        {p.summaryJob?.status === 'error' ? <p className="error-text">{p.summaryJob.error}</p> : null}
        <button className="btn primary" onClick={() => p.onMakeSummary(false)}>
          {t('ai.sum.make')}
        </button>
        <p className="muted small">
          {t('ai.model')(p.models.summary)} · {IS_WEB ? t('ai.sum.costDemo') : p.engine === 'api' ? t('ai.sum.costApi') : t('ai.sum.costSub')}
        </p>
      </div>
    )
  return (
    <div className="summary">
      <Answer md={p.summary.markdown} citations={p.summary.citations} onCite={p.onCite} lookup={p.segLookup} />
      <div className="meta-line">
        <span>
          {p.summary.model} · {fmtDate(p.summary.createdAt)}
          {p.summary.usage ? (p.summary.usage.costUsd ? t('ai.approxCost')(fmtUsd(p.summary.usage.costUsd)) : t('ai.subUsageTokens')((p.summary.usage.input + p.summary.usage.output).toLocaleString())) : ''}
        </span>
        <button
          className="btn small"
          onClick={() => {
            if (confirm(t('ai.sum.remakeConfirm'))) p.onMakeSummary(true)
          }}
        >
          {t('ai.sum.remake')}
        </button>
      </div>
      <p className="muted small">
        {t('ai.sum.note')}
      </p>
    </div>
  )
}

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

function ChatTab(p: Props) {
  const [q, setQ] = useState('')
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
    p.onSend(text)
    setQ('')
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
                <Answer md={m.content} citations={m.payload?.citations || []} onCite={p.onCite} lookup={p.segLookup} msg={m.id} />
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

function InfoTab(p: Props) {
  const s = p.structure
  if (!s) return <div className="empty">{t('ai.info.none')}</div>
  const k = s.stats.kinds
  // 이 논문을 분석한 모델과 새 논문을 분석할 모델('pymupdf' = 예전 모델 PyMuPDF Layout)
  const used = s.layout?.engine === 'own' ? s.layout.model : 'pymupdf'
  const L = p.latestLayout
  const latest = !L || (L.engine === 'own' && !L.ready) ? null : L.engine === 'own' ? L.model : 'pymupdf'
  const modelName = (m: string) => (m === 'pymupdf' ? t('ai.info.oldModel') : m)
  return (
    <div className="info">
      <h4>{t('ai.info.status')}</h4>
      <ul className="facts">
        <li>
          {t('ai.info.counts')(s.pageCount, s.stats.translatableSegments, s.stats.translatableChars.toLocaleString())}
        </li>
        <li>
          {t('ai.info.kinds')(k)}
        </li>
        <li>{t('ai.info.seconds')(s.stats.seconds)}</li>
        <li>
          {t('ai.info.layout')(modelName(used))}
          {latest && latest !== used ? t('ai.info.newPapers')(modelName(latest)) : ''}
        </li>
      </ul>
      <h4>{t('ai.info.scope')}</h4>
      {s.warnings.length ? (
        s.warnings.map((w) =>
          w.code === 'check_pages' && w.pages ? (
            <div key={w.code} className="banner info">
              <div>
                {t('ai.info.check')}
                {REPORTS ? t('ai.info.checkReport') : ''}
              </div>
              <ul className="report-list">
                {w.pages.map((pg) => (
                  <li key={pg}>
                    <button className="rp-go" title={t('ai.info.goPage')(pg)} onClick={() => p.onGoPage(pg)}>
                      p.{pg} · {warnDetail(w.detail?.[pg])}
                    </button>
                    {!REPORTS ? null : p.reports.some((r) => r.page === pg) ? (
                      <span className="muted small">{t('ai.info.reported')}</span>
                    ) : (
                      <button className="btn small" title={t('ai.info.reportPage')} onClick={() => p.onReportPage(pg, t('ai.info.checkNote')(w.detail?.[pg] || ''))}>
                        {t('ai.info.report')}
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <div key={w.code} className={'banner ' + w.level}>
              {warnText(w)}
            </div>
          ),
        )
      ) : (
        <p className="muted small">{t('ai.info.noIssues')}</p>
      )}
      {REPORTS ? <h4>{t('ai.info.reports')}</h4> : null}
      {!REPORTS ? null : p.reports.length ? (
        <ul className="report-list">
          {p.reports.map((r) => (
            <li key={r.id}>
              <button className="rp-go" title={t('ai.info.goPage')(r.page)} onClick={() => p.onGoPage(r.page)}>
                p.{r.page} · {r.note || t('ai.info.noNote')}
              </button>
              <button className="btn small" onClick={() => p.onDeleteReport(r.id)}>
                {t('c.delete')}
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted small">{t('ai.info.noReports')}</p>
      )}
      <h4>{t('ai.info.usage')}</h4>
      {p.usage && p.usage.items.length ? (
        <table className="usage">
          <thead>
            <tr>
              <th>{t('ai.info.colTask')}</th>
              <th>{t('ai.info.colModel')}</th>
              <th>{t('ai.info.colIn')}</th>
              <th>{t('ai.info.colOut')}</th>
              <th>{t('ai.info.colCost')}</th>
            </tr>
          </thead>
          <tbody>
            {p.usage.items.map((u, i) => (
              <tr key={i}>
                <td>{taskLabel(u.task) || u.task}</td>
                <td>{u.model.replace('claude-', '')}</td>
                <td>{(u.input + u.cacheWrite + u.cacheRead).toLocaleString()}</td>
                <td>{u.output.toLocaleString()}</td>
                <td>{u.costUsd ? fmtUsd(u.costUsd) : t('ai.info.sub')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="muted small">{t('ai.info.noUsage')}</p>
      )}
      {p.usage?.items.length ? (
        <p className="muted small">
          {IS_WEB ? (
            t('ai.info.demoNote')
          ) : (
            <>
              {p.usage.totalCostUsd ? t('ai.info.total')(fmtUsd(p.usage.totalCostUsd)) : ''}
              {t('ai.info.subNote')}
            </>
          )}
        </p>
      ) : null}
      <h4>{t('ai.info.manage')}</h4>
      <div className="row gap wrap">
        <button className="btn small" onClick={() => confirm(t('ai.info.reanalyzeConfirm')) && p.onReanalyze()}>
          {t('ai.info.reanalyze')}
        </button>
        {latest && latest !== used ? (
          <button
            className="btn small"
            title={t('ai.info.latestTitle')}
            onClick={() => confirm(t('ai.info.latestConfirm')(modelName(latest))) && p.onReanalyze(true)}
          >
            {t('ai.info.latest')}
          </button>
        ) : null}
        <button className="btn small danger" onClick={() => confirm(t('ai.info.clearTrConfirm')) && p.onClearTranslations()}>
          {t('ai.info.clearTr')}
        </button>
      </div>
    </div>
  )
}
