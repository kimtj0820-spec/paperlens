import { useEffect, useMemo, useRef, useState } from 'react'
import { cropUrl } from '../shared/api'
import { sentenceAtPoint, sentenceRanges } from './citeflash'
import { alignSentences } from './text/sentalign'
import { attachLinkPreview, EQ_PAD, groupTarget, padBox, xrefAt, xrefGroup, xrefTarget, type PreviewContent, type PreviewTarget } from './linkpreview'
import { isPaint, koFoundIn, koMarkAt, koPartsOf, scheduleKoMarks, segAt, segPoint, segsUnder } from './marks/marks'
import { buildMathIndexes, dpiTier, mathSrc } from './text/mathimg'
import { MemoCard } from './marks/Notes'
import { RichText, type MathCtx } from './text/richtext'
import { pref, setPref } from '../shared/theme'
import { onTouchSelect } from '../shared/touch'
import { locale, t } from '../i18n'
import { shownWarnings, warnText } from './warnings'
import { bandHides, type VisionBand } from './vision'
import type { Block, Job, Mark, Selection, Segment, Structure, Translation } from '../shared/types'
import type { XrefIndex, XrefType } from './xref'

type Props = {
  pid: string
  structure: Structure
  translations: Record<string, Translation>
  job: Job | null
  keyConfigured: boolean
  model: string
  hoverSeg: string | null
  activeSeg: string | null
  syncSeg: string | null
  /** at: 돌아갈 자리(backspot의 textView). 없으면 문단 첫 줄이 보이게 */
  scrollToSeg: { seg: string; nonce: number; at?: number } | null
  onHover: (seg: string | null) => void
  /** 번역 문장 위에 마우스: 그 문장과 짝인 원문 문장(들) 글(PDF에서 칠한다). 벗어나면 null */
  onHoverSentence?: (h: { seg: string; src: string } | null) => void
  onClickSeg: (seg: string) => void
  onSelectText: (sel: Selection | null, anchor: DOMRect | null) => void
  onStart: (opts?: { force?: boolean }) => void
  /** 지금 뜬 Vision 모드 띠(같은 뜻의 경고 띠를 숨긴다) */
  visionBand?: VisionBand
  onCancel: () => void
  onOpenSettings: (tab?: string) => void
  /** 번역 문단에 대한 품질 피드백 퀵 제보 */
  onFeedbackSeg?: (seg: Segment, tr: Translation) => void
  /** 번역 글꼴(설정 > 화면에서 고른다) */
  font: string
  /** 본문 속 상호 참조(Fig. 3, Eq. (5) …) 색인과, 눌렀을 때 할 일 */
  xrefs: XrefIndex | null
  onXref: (type: XrefType, key: string, fromSeg: string | null, from?: 'pdf' | 'text') => void
  /** 링크 미리보기 내용(원문 PDF에서 그린다) */
  preview?: (t: PreviewTarget, signal: AbortSignal) => Promise<PreviewContent | null>
  /** 형광펜·포스트잇 메모(메모는 그 문단 아래에 카드로 보인다) */
  marks: Mark[]
  /** 원문에 칠한 형광펜·밑줄의 짝인 번역 글(koPair)을 이 칸에서 찾지 못했을 때(이 칸이 보일 때만 준다. 한 번만 묻는 것은 부른 쪽이) */
  onKoPair?: (id: number) => void
  /** 메모 붙이기: 문단을 누르면 그 문단에 새 메모 */
  memoMode: boolean
  onPlaceMemo: (seg: string) => void
  onMarkClick: (id: number, anchor: DOMRect) => void
  /** 번역 칸에서 고치는 중인 메모 */
  editMemo: number | null
  onEditMemo: (id: number | null) => void
  onMemoChange: (id: number, fields: Partial<Mark>) => void
  onMemoDone: (id: number) => void
  onMemoDelete: (id: number) => void
}

/** 문단 종류 이름(화면 언어로). 모르는 종류는 빈 글자 */
const kindLabel = (kind: string) => t('tp.kind')(kind)

type Item =
  | { type: 'page'; page: number; key: string }
  | { type: 'seg'; seg: Segment; key: string }
  | { type: 'refs'; segs: Segment[]; key: string }

export function TranslationPane(props: Props) {
  const { structure, translations } = props
  const paneRef = useRef<HTMLDivElement>(null)
  const [showSource, setShowSource] = useState(() => pref('pl.showSource', '0') === '1')
  const { font } = props
  const [follow, setFollow] = useState(() => pref('pl.follow', '1') === '1')
  const userScrollAt = useRef(0)

  useEffect(() => setPref('pl.showSource', showSource ? '1' : '0'), [showSource])
  // 번역 속 'Fig. 3'·'[12]'에 마우스를 올려 두면 그 그림·표·참고문헌을 작은 창으로
  const latest = useRef(props)
  latest.current = props
  useEffect(() => {
    const ctl = attachLinkPreview(
      paneRef.current!,
      (ev) => {
        const xr = xrefAt(ev.target as Element)
        const type = xr?.dataset.xt as XrefType | undefined
        const key = xr?.dataset.xk
        if (!xr || !type || !key || latest.current.memoMode) return null
        const seg = (xr.closest('[data-seg]') as HTMLElement | null)?.dataset.seg || null
        // 대괄호 묶음('[33, 34]')·식 범위('(7–9)')면 묶음 전체를 한 링크로
        const grp = type === 'ref' || type === 'eq' ? xrefGroup(xr) : null
        return {
          id: grp ? `g:${grp.id}` : `${type}:${key}`,
          rect: () => xr.getBoundingClientRect(),
          target: () => groupTarget(xrefTarget(latest.current.xrefs, type, key), latest.current.xrefs, grp?.nums),
          go: () => latest.current.onXref(type, key, seg, 'text'),
        }
      },
      (t, signal) => latest.current.preview?.(t, signal) ?? Promise.resolve(null),
    )
    return ctl.destroy
  }, [])
  useEffect(() => setPref('pl.follow', follow ? '1' : '0'), [follow])

  // 글 속 수식을 원문 그림으로: 문단마다 번역문의 <m> 조각을 원문 조각과 짝지을 색인
  const mathCtx = useMemo(() => {
    const idx = buildMathIndexes(structure)
    const dpr = typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1
    const out = new Map<string, MathCtx>()
    idx.forEach((ix, id) => {
      out.set(id, {
        index: ix,
        // 번역 칸 글자는 대략 16~20px
        src: (ref) => mathSrc(props.pid, structure, ref, dpiTier((20 / (ref.fs || 10)) * dpr)),
        lh: 1.78, // .tp-seg의 줄 높이
      })
    })
    return out
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [structure, props.pid])

  const blocksById = useMemo(() => {
    const m = new Map<string, Block>()
    for (const b of structure.blocks) m.set(b.id, b)
    return m
  }, [structure])

  const items = useMemo(() => {
    const out: Item[] = []
    let lastPage = 0
    let refs: Segment[] = []
    const flushRefs = () => {
      if (refs.length) out.push({ type: 'refs', segs: refs, key: 'refs-' + refs[0].id })
      refs = []
    }
    for (const s of structure.segments) {
      if (s.kind === 'reference') {
        if (!refs.length && s.page !== lastPage) {
          out.push({ type: 'page', page: s.page, key: 'p' + s.page })
          lastPage = s.page
        }
        refs.push(s)
        continue
      }
      flushRefs()
      if (s.page !== lastPage) {
        out.push({ type: 'page', page: s.page, key: 'p' + s.page })
        lastPage = s.page
      }
      out.push({ type: 'seg', seg: s, key: s.id })
    }
    flushRefs()
    return out
  }, [structure])

  // 번역 글에 칠한 형광펜: 글이 바뀌면 칠할 자리를 다시 찾는다
  useEffect(() => scheduleKoMarks(), [translations, props.marks, structure, showSource])
  // 원문에 칠한 형광펜·밑줄은 짝인 번역 글(koPair)에 칠한다(marks.ts): 그 문단이 이 칸에 있는데 짝을 모르거나 지금 번역에서 못 찾으면 찾게 한다
  useEffect(() => {
    const root = paneRef.current
    if (!root || !props.onKoPair) return
    const sel = (seg: string) => `.tp-seg[data-seg="${seg}"] > .tp-ko`
    for (const m of props.marks) {
      if (!isPaint(m) || !m.rects?.length) continue
      const segs = segsUnder(structure, m.rects).filter((s) => translations[s] && root.querySelector(sel(s)))
      if (segs.length && !koFoundIn((m.koPair || []).filter((k) => segs.includes(k.seg)), root, sel)) props.onKoPair(m.id)
    }
  }, [translations, props.marks, structure, props.onKoPair])

  // 메모는 붙인 문단 아래에(문단이 없어졌으면 붙인 자리에서 가장 가까운 문단)
  const memosBySeg = useMemo(() => {
    const ids = new Set(structure.segments.map((s) => s.id))
    const out = new Map<string, Mark[]>()
    for (const m of props.marks) {
      if (m.kind !== 'memo') continue
      const seg = m.seg && ids.has(m.seg) ? m.seg : segAt(structure, m.page, m.x, m.y)
      if (!seg) continue
      if (!out.has(seg)) out.set(seg, [])
      out.get(seg)!.push(m)
    }
    return out
  }, [props.marks, structure])
  const memoCards = (seg: string) =>
    memosBySeg.get(seg)?.map((m) => (
      <MemoCard
        key={m.id}
        memo={m}
        editing={props.editMemo === m.id}
        onEdit={() => props.onEditMemo(m.id)}
        onChange={(f) => props.onMemoChange(m.id, f)}
        onDone={() => {
          props.onEditMemo(null)
          props.onMemoDone(m.id)
        }}
        onDelete={() => props.onMemoDelete(m.id)}
      />
    ))

  const translatable = useMemo(() => structure.segments.filter((s) => s.translatable), [structure])
  const doneCount = translatable.filter((s) => translations[s.id] && !translations[s.id].stale).length
  const totalChars = structure.stats.translatableChars
  const running = props.job && props.job.status === 'running'

  // PDF 스크롤 따라가기
  useEffect(() => {
    if (!follow || !props.syncSeg) return
    if (Date.now() - userScrollAt.current < 1500) return
    scrollToSegEl(props.syncSeg, 'auto')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.syncSeg])

  useEffect(() => {
    if (!props.scrollToSeg) return
    // 일부러 옮긴 자리이므로, 원문 칸이 함께 움직이는 동안(잠깐) 원문 따라가기로 덮어쓰지 않는다
    userScrollAt.current = Date.now()
    scrollToSegEl(props.scrollToSeg.seg, 'smooth', props.scrollToSeg.at)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.scrollToSeg])

  function scrollToSegEl(seg: string, behavior: ScrollBehavior, at?: number) {
    const pane = paneRef.current
    if (!pane) return
    let el = pane.querySelector(`[data-seg="${seg}"]`) as HTMLElement | null
    if (!el) {
      // 참고문헌 묶음 안에 있으면 묶음으로
      el = pane.querySelector(`[data-segs~="${seg}"]`) as HTMLElement | null
    }
    if (!el) return
    const top = el.offsetTop + (at === undefined ? -56 : at * el.offsetHeight)
    if (Math.abs(pane.scrollTop - top) < 4) return
    pane.scrollTo({ top, behavior })
  }

  function cropFor(seg: Segment, dpi = 144) {
    const bs = seg.blocks.map((id) => blocksById.get(id)).filter(Boolean) as Block[]
    const first = bs.filter((b) => b.page === seg.page)
    if (!first.length) return null
    const p = structure.pages[seg.page - 1]
    const raw = [Math.min(...first.map((b) => b.bbox[0])), Math.min(...first.map((b) => b.bbox[1])), Math.max(...first.map((b) => b.bbox[2])), Math.max(...first.map((b) => b.bbox[3]))]
    const [x0, y0, x1, y1] = padBox(structure, seg.page, raw, seg.kind === 'formula' ? EQ_PAD : 3)
    return { url: cropUrl(props.pid, seg.page, [x0 / p.w, y0 / p.h, x1 / p.w, y1 / p.h], dpi), ratio: (x1 - x0) / p.w, aspect: `${(x1 - x0).toFixed(1)} / ${Math.max(1, y1 - y0).toFixed(1)}` }
  }

  // 손가락으로 고를 때는 mouseup이 오지 않으므로 선택이 멈추면 같은 처리를 한다
  const upRef = useRef<() => void>(() => {})
  useEffect(() => (paneRef.current ? onTouchSelect(paneRef.current, () => upRef.current()) : undefined), [])
  const onMouseUp = () => {
    setTimeout(() => {
      const sel = window.getSelection()
      if (!sel || sel.isCollapsed || !sel.rangeCount) return
      const range = sel.getRangeAt(0)
      if (!paneRef.current?.contains(range.commonAncestorContainer)) return
      const text = sel.toString().trim()
      if (!text) return
      const segIds: string[] = []
      paneRef.current.querySelectorAll('[data-seg]').forEach((el) => {
        if (sel.containsNode(el, true)) segIds.push((el as HTMLElement).dataset.seg!)
      })
      const first = structure.segments.find((s) => s.id === segIds[0])
      const rects = Array.from(range.getClientRects()).filter((r) => r.width > 0)
      // 형광펜: 번역 글에서 고른 조각(문단마다). 메모: 마지막 문단에 붙인다
      const groups = new Map<string, Element[]>()
      for (const id of segIds) {
        const el = paneRef.current.querySelector(`.tp-seg[data-seg="${id}"] > .tp-ko`)
        if (el) groups.set(id, [el])
      }
      const ko = koPartsOf(range, groups)
      const pt = segIds.length ? segPoint(structure, segIds[segIds.length - 1]) : null
      const at = pt ? { ...(ko.length ? { ko } : {}), ...pt } : undefined
      props.onSelectText({ text, page: first?.page || 1, segIds, source: 'translation', at }, rects[rects.length - 1] || range.getBoundingClientRect())
    }, 0)
  }
  upRef.current = onMouseUp

  // 번역 문장 위의 마우스 → 짝인 원문 문장(들). 짝짓기는 문단(번역 글)마다 한 번만 한다
  const alignCache = useRef(new Map<string, number[][]>())
  const lastSent = useRef<string>('')
  const clearSentence = () => {
    if (!lastSent.current) return
    lastSent.current = ''
    ;(CSS as any).highlights?.delete('pl-ko-sent')
    props.onHoverSentence?.(null)
  }
  const onKoMove = (s: Segment, e: React.MouseEvent<HTMLDivElement>) => {
    if (!props.onHoverSentence || !s.plain) return
    const hit = sentenceAtPoint(e.currentTarget, e.clientX, e.clientY)
    if (!hit) return clearSentence()
    const key = `${s.id}|${hit.index}`
    if (key === lastSent.current) return
    const en = sentenceRanges(s.plain).map(([a, b]) => s.plain.slice(a, b))
    const ck = `${s.id}|${hit.sentences.join('')}`
    let al = alignCache.current.get(ck)
    if (!al) {
      al = alignSentences(en, hit.sentences)
      alignCache.current.set(ck, al)
    }
    const src = (al[hit.index] || []).map((i) => en[i]).join(' ')
    if (!src) return clearSentence()
    lastSent.current = key
    const H = (window as any).Highlight
    if (H && (CSS as any).highlights) (CSS as any).highlights.set('pl-ko-sent', new H(hit.range))
    props.onHoverSentence({ seg: s.id, src })
  }

  function renderSeg(s: Segment) {
    // 번역하지 않는 문단(이미 한국어인 문단 등)은 예전에 받아 둔 번역이 있어도 원문을 본문처럼 보여 준다. 참고문헌은 흐리게 그대로
    const tr = s.translatable ? translations[s.id] : undefined
    const asIs = !s.translatable && s.kind !== 'reference'
    const isHover = props.hoverSeg === s.id
    const isActive = props.activeSeg === s.id
    const cls = ['tp-seg', `k-${s.kind}`, isHover ? 'is-hover' : '', isActive ? 'is-active' : ''].join(' ')
    const common = {
      'data-seg': s.id,
      className: cls,
      onMouseEnter: () => props.onHover(s.id),
      onMouseLeave: () => props.onHover(null),
      onClick: (e: React.MouseEvent) => {
        const sel = window.getSelection()
        if (sel && !sel.isCollapsed) return
        if ((e.target as HTMLElement).closest('button')) return
        if (props.memoMode) {
          props.onPlaceMemo(s.id)
          return
        }
        const xr = xrefAt(e.target as Element)
        if (xr?.dataset.xt && xr.dataset.xk) {
          props.onXref(xr.dataset.xt as XrefType, xr.dataset.xk, s.id, 'text')
          return
        }
        // 칠한 형광펜을 누르면 색 바꾸기·지우기 막대
        const km = koMarkAt(e.clientX, e.clientY)
        if (km !== null) {
          props.onMarkClick(km, new DOMRect(e.clientX - 1, e.clientY - 10, 2, 20))
          return
        }
        props.onClickSeg(s.id)
      },
    }
    if (s.kind === 'figure' || s.kind === 'formula' || s.kind === 'table') {
      const crop = cropFor(s)
      return (
        <div {...common}>
          <span className="tp-kind">{kindLabel(s.kind)}</span>
          {crop ? (
            <img className={'tp-crop crop-' + s.kind} src={crop.url} loading="lazy" alt={t('tp.cropAlt')(kindLabel(s.kind), s.page)} style={{ width: `${Math.min(100, crop.ratio * 165)}%`, aspectRatio: crop.aspect }} />
          ) : null}
          {s.kind === 'table' ? <div className="tp-note">{t('tp.tableNote')}</div> : null}
        </div>
      )
    }
    if (['authors', 'code', 'meta', 'keywords', 'symbols', 'index'].includes(s.kind)) {
      return (
        <div {...common}>
          <span className="tp-kind">{kindLabel(s.kind)}</span>
          <div className="tp-src only">
            <RichText text={s.text} />
          </div>
        </div>
      )
    }
    const level = s.kind === 'heading' ? Math.min(4, Math.max(1, s.level || 2)) : 0
    return (
      <div {...common}>
        {s.kind !== 'text' && s.kind !== 'heading' && s.kind !== 'title' ? <span className="tp-kind">{kindLabel(s.kind)}</span> : null}
        {tr || asIs ? (
          <div className={'tp-ko' + (level ? ` h${level}` : '')} onMouseMove={tr ? (e) => onKoMove(s, e) : undefined} onMouseLeave={tr ? clearSentence : undefined}>
            <RichText text={tr ? tr.ko : s.text} math={mathCtx.get(s.id)} refs={props.xrefs ? { index: props.xrefs, self: s.id } : null} />
            {tr?.stale ? <span className="tp-stale" title={t('tp.staleTitle')}>{t('tp.stale')}</span> : null}
            {tr && props.onFeedbackSeg && tr.ko !== s.text ? (
              <button
                type="button"
                className="tp-fb-btn"
                title={t('tp.feedbackTitle')}
                onClick={(e) => {
                  e.stopPropagation()
                  props.onFeedbackSeg!(s, tr)
                }}
              >
                {t('tp.feedback')}
              </button>
            ) : null}
          </div>
        ) : (
          <div className={'tp-pending' + (level ? ` h${level}` : '')}>
            <RichText text={s.text} math={mathCtx.get(s.id)} refs={props.xrefs ? { index: props.xrefs, self: s.id } : null} />
          </div>
        )}
        {tr && showSource && tr.ko !== s.text ? (
          <div className="tp-src">
            <RichText text={s.text} math={mathCtx.get(s.id)} refs={props.xrefs ? { index: props.xrefs, self: s.id } : null} />
          </div>
        ) : null}
      </div>
    )
  }

  return (
    <div className={'translation-pane font-' + font + (props.memoMode ? ' memo-mode' : '')}>
      <div className="tp-toolbar">
        <div className="tp-status">
          {running ? (
            <>
              <div className="tp-progress" aria-label={t('tp.progress')}>
                <div style={{ width: `${props.job!.total ? (100 * props.job!.done) / props.job!.total : 3}%` }} />
              </div>
              <span className="tp-msg">{props.job!.message || t('tp.preparing')}</span>
              <button className="btn small" onClick={props.onCancel}>
                {t('c.cancel')}
              </button>
            </>
          ) : (
            <>
              <span className="tp-count">
                {t('tp.count')(doneCount, translatable.length)}
              </span>
              {!props.keyConfigured ? (
                <button className="btn small primary" onClick={() => props.onOpenSettings('ai')}>
                  {t('tp.aiSetup')}
                </button>
              ) : doneCount === 0 ? (
                <button className="btn small primary" onClick={() => props.onStart()} title={t('tp.charsTitle')(totalChars.toLocaleString(locale()), props.model)}>
                  {t('tp.start')}
                </button>
              ) : doneCount < translatable.length ? (
                <button className="btn small primary" onClick={() => props.onStart()}>
                  {t('tp.remaining')}
                </button>
              ) : (
                <button
                  className="btn small"
                  onClick={() => {
                    if (confirm(t('tp.redoConfirm'))) props.onStart({ force: true })
                  }}
                >
                  {t('tp.redo')}
                </button>
              )}
              {props.job && props.job.status === 'error' ? <span className="tp-error">{props.job.error}</span> : null}
              {props.job && props.job.status === 'done' && props.job.message ? <span className="tp-msg muted">{props.job.message}</span> : null}
            </>
          )}
        </div>
        <div className="tp-options">
          <label className="check switch" title={t('tp.showSourceTitle')}>
            <input type="checkbox" checked={showSource} onChange={(e) => setShowSource(e.target.checked)} /> {t('tp.showSource')}
          </label>
          <label className="check switch" title={t('tp.followTitle')}>
            <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} /> {t('tp.follow')}
          </label>
        </div>
      </div>
      <div
        className="tp-scroll"
        ref={paneRef}
        onMouseUp={onMouseUp}
        onWheel={() => (userScrollAt.current = Date.now())}
        onKeyDown={() => (userScrollAt.current = Date.now())}
        onTouchMove={() => (userScrollAt.current = Date.now())}
      >
        {shownWarnings(props.structure.warnings).filter((w) => w.level !== 'info' && !bandHides(props.visionBand, w.code)).map((w) => (
          <div key={w.code} className={'banner ' + w.level}>
            {warnText(w)}
          </div>
        ))}
        {items.map((it) => {
          if (it.type === 'page')
            return (
              <div key={it.key} className="tp-page" data-page={it.page}>
                <span>{t('tp.page')(it.page)}</span>
              </div>
            )
          if (it.type === 'refs')
            return (
              <details key={it.key} className="tp-refs" data-segs={it.segs.map((s) => s.id).join(' ')}>
                <summary>{t('tp.refs')(it.segs.length)}</summary>
                {it.segs.map((s) => (
                  <div key={s.id}>
                    <div data-seg={s.id} className="tp-ref" onClick={() => (props.memoMode ? props.onPlaceMemo(s.id) : props.onClickSeg(s.id))}>
                      <RichText text={s.text} />
                    </div>
                    {memoCards(s.id)}
                  </div>
                ))}
              </details>
            )
          return (
            <div key={it.key}>
              {renderSeg(it.seg)}
              {memoCards(it.seg.id)}
            </div>
          )
        })}
        <div className="tp-end">{t('tp.end')}</div>
      </div>
    </div>
  )
}
