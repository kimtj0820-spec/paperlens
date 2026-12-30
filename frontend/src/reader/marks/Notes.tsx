// AI 패널 '노트' 탭(논문마다 한 장: 글과 그 논문의 그림·표, AI를 쓰지 않는다)과 번역 칸의 포스트잇 메모 카드
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { cropUrl, fmtDate } from '../../shared/api'
import { copyText } from '../../shared/clipboard'
import { paperFigures } from '../pdf/figmenu'
import { t } from '../../i18n'
import { IconClose, IconDown, IconPlus, IconRegion, IconUp } from '../../shared/icons'
import { MARK_COLORS } from './marks'
import { figName, moveFig, noteAsText, readNote, removeFig, sameFig, setText, type NoteSpot, type SaveState } from './note'
import type { Mark, NoteFig, PaperNote, Structure } from '../../shared/types'

const keep = (e: React.MouseEvent) => e.preventDefault() // 단추를 눌러도 글 칸의 커서를 그대로 둔다

/** 번역 칸에서 문단 아래에 보이는 메모. 누르면 그 자리에서 고친다 */
export function MemoCard(p: { memo: Mark; editing: boolean; onEdit: () => void; onChange: (f: Partial<Mark>) => void; onDone: () => void; onDelete: () => void }) {
  const ta = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    const el = ta.current
    if (!p.editing || !el) return
    el.focus()
    el.setSelectionRange(el.value.length, el.value.length)
  }, [p.editing])
  const m = p.memo
  return (
    <div className={`memo-card c-${m.color}${p.editing ? ' editing' : ''}`}>
      {m.quote ? <div className="memo-quote">“{m.quote.length > 200 ? m.quote.slice(0, 200) + '…' : m.quote}”</div> : null}
      {p.editing ? (
        <>
          <textarea
            ref={ta}
            value={m.note}
            placeholder={t('nt.memoPlaceholder')}
            aria-label={t('nt.memoContent')}
            onChange={(e) => p.onChange({ note: e.target.value })}
            onBlur={(e) => {
              if (!e.currentTarget.parentElement?.contains(e.relatedTarget as Node | null) && document.hasFocus()) p.onDone()
            }}
            onKeyDown={(e) => {
              if (e.key === 'Escape' || (e.key === 'Enter' && (e.ctrlKey || e.metaKey))) {
                e.preventDefault()
                e.stopPropagation()
                p.onDone()
              }
            }}
          />
          <div className="memo-tools">
            {MARK_COLORS.map(([c, n]) => (
              <button key={c} type="button" className={`memo-color c-${c}${m.color === c ? ' on' : ''}`} title={n} aria-label={n} aria-pressed={m.color === c} onMouseDown={keep} onClick={() => p.onChange({ color: c })} />
            ))}
            <span className="grow" />
            <button type="button" className="btn small ghost" onMouseDown={keep} onClick={p.onDelete}>
              {t('c.delete')}
            </button>
            <button type="button" className="btn small" onMouseDown={keep} onClick={p.onDone} title={t('nt.doneTitle')}>
              {t('c.close')}
            </button>
          </div>
        </>
      ) : (
        <button type="button" className="memo-body" onClick={p.onEdit} title={t('nt.editTitle')}>
          {m.note || <span className="muted">{t('nt.emptyMemo')}</span>}
        </button>
      )}
    </div>
  )
}

/** 보여 줄 그림·표(몇 번째). caret이 있으면 그 밑 글 칸의 처음·끝에서 바로 쓴다 */
export type NoteReveal = { index: number; caret?: 'start' | 'end' }

type NoteProps = {
  pid: string
  title: string
  structure: Structure | null
  /** null이면 아직 읽지 못했다(빈 칸에 쓰면 저장된 글을 덮으므로 칸을 열지 않는다) */
  note: PaperNote | null
  failed: boolean
  onRetry: () => void
  save: SaveState
  onNote: (content: string) => void
  /** at이 없으면 맨 끝에 */
  onAdd: (fig: NoteFig, at?: NoteSpot) => void
  /** 원문에 네모를 그려 넣기 시작(at: 넣을 자리) */
  onDraw: (at?: NoteSpot) => void
  /** 다른 창·기기의 글과 갈렸을 때: 두 글 모두 남기기 */
  onJoin: () => void
  reveal: NoteReveal | null
  onReveal: (r: NoteReveal | null) => void
  /** 논문의 그 자리로 */
  onJump: (fig: NoteFig) => void
  onCopyFail: () => void
}

const figUrl = (pid: string, f: NoteFig, dpi: number) => cropUrl(pid, f.page, f.bbox, dpi) + (f.exact ? '' : '&fit=1') // 그린 영역은 넓히지 않는다

/** 글과 그림·표가 번갈아 오는 노트 한 장: 그림마다 바로 밑에 글 칸 */
export function NoteTab(p: NoteProps) {
  const [picking, setPicking] = useState(false)
  const [copied, setCopied] = useState(false)
  const [zoom, setZoom] = useState<NoteFig | null>(null)
  const root = useRef<HTMLDivElement>(null)
  // 글 칸에서 마지막으로 커서가 있던 자리(content: 그때의 노트, el·value: 그 칸과 글). 그 뒤로 노트가 바뀌었으면 넣을 자리로 쓰지 않는다
  const spot = useRef<(NoteSpot & { content: string; el: HTMLTextAreaElement; value: string }) | null>(null)
  const content = p.note?.content ?? ''
  const { texts, figs } = useMemo(() => readNote(content), [content])
  const choices = useMemo(() => (picking && p.structure ? paperFigures(p.structure) : []), [picking, p.structure])
  const at = () => (spot.current?.content === content ? spot.current : undefined)
  const mark = (text: number, el: HTMLTextAreaElement, now: string) => (spot.current = { text, pos: el.selectionEnd, content: now, el, value: el.value })

  // 커서를 둔 채 다른 기기의 글로 바뀌면(저장 안 된 글이 없을 때만 바뀐다) 커서가 끝으로 튄다: 앞 글이 그대로면 그 자리,
  // 앞 글이 바뀌었으면 끝에서 센 자리로(칸에서 빼면 이어 치던 글자가 어디에도 안 들어간다)
  useLayoutEffect(() => {
    const s = spot.current
    if (!s || s.content === content || document.activeElement !== s.el || s.el.value === s.value) return
    const v = s.el.value
    const pos = v.startsWith(s.value.slice(0, s.pos)) ? s.pos : Math.max(0, v.length - (s.value.length - s.pos))
    s.el.setSelectionRange(pos, pos)
    Object.assign(s, { value: v, pos })
  }, [content])

  useEffect(() => {
    if (!p.reveal) return
    const sec = root.current?.querySelectorAll<HTMLElement>('.note-sec')[p.reveal.index]
    const ta = sec?.querySelector('textarea')
    if (ta && p.reveal.caret) {
      const n = p.reveal.caret === 'end' ? ta.value.length : 0
      ta.focus({ preventScroll: true })
      ta.setSelectionRange(n, n)
    } else if (document.activeElement === document.body || (document.activeElement as HTMLButtonElement | null)?.disabled) {
      // 누른 단추가 없어졌거나 꺼졌으면(빼기, 맨 위로) 키보드가 길을 잃지 않게
      ;(sec ?? root.current)?.querySelector<HTMLElement>('button:not(:disabled)')?.focus({ preventScroll: true })
    }
    sec?.scrollIntoView({ block: 'nearest' })
    p.onReveal(null)
  }, [p.reveal])

  if (!p.note)
    return (
      <div className="empty" role="status">
        <p>{p.failed ? t('nt.loadFailed') : t('nt.loading')}</p>
        {p.failed ? (
          <button className="btn small" onClick={p.onRetry}>
            {t('nt.reload')}
          </button>
        ) : null}
      </div>
    )

  const copyAll = () => {
    copyText(`# ${p.title}\n\n${noteAsText(content)}`).then((ok) => {
      setCopied(ok)
      if (ok) setTimeout(() => setCopied(false), 2000)
      else p.onCopyFail()
    })
  }
  const move = (k: number, by: -1 | 1) => {
    p.onNote(moveFig(content, k, by))
    p.onReveal({ index: k + by })
  }

  // 칸의 열쇠는 앞뒤 그림으로: 그림을 넣고 빼고 옮겨 글이 바뀐 칸은 새로 만든다(되돌리기(Ctrl+Z)가 옆 칸으로 간 글을 되살리지 않게)
  const ids = figs.map((f, k) => `${f.label}|${f.page}|${f.bbox}|${f.exact ?? ''}|${figs.slice(0, k).filter((g) => sameFig(f, g)).length}`)
  const textBox = (k: number) => (
    <textarea
      key={ids[k] ?? 'end'}
      className={'note-text' + (figs.length ? '' : ' alone')}
      rows={texts[k].split('\n').length}
      value={texts[k]}
      onChange={(e) => {
        const next = setText(content, k, e.target.value)
        mark(k, e.target, next)
        p.onNote(next)
      }}
      onSelect={(e) => mark(k, e.currentTarget, content)}
      onBlur={(e) => mark(k, e.currentTarget, content)}
      placeholder={
        k
          ? t('nt.figThoughts')(figName(figs[k - 1].label))
          : figs.length
            ? t('nt.firstText')
            : t('nt.placeholder')
      }
      aria-label={k ? t('nt.figTextAria')(figName(figs[k - 1].label)) : t('nt.noteAria')}
    />
  )

  const { save } = p
  return (
    <div className="notes" ref={root}>
      <div
        className="note-bar"
        onKeyDown={(e) => {
          if (e.key !== 'Escape' || !picking) return
          e.stopPropagation() // 목록만 닫는다('읽던 곳으로'는 그대로)
          setPicking(false)
        }}
      >
        <div className="note-tools">
          <button className={'btn small' + (picking ? ' on' : '')} aria-expanded={picking} onClick={() => setPicking(!picking)} title={t('nt.addFigTitle')}>
            <IconPlus /> {t('nt.addFig')}
          </button>
          <button className="btn small ghost" onClick={copyAll} disabled={!content.trim()} title={t('nt.copyAllTitle')}>
            {copied ? t('c.copied') : t('nt.copyAll')}
          </button>
        </div>
        {picking ? (
          <div className="note-pick" role="group" aria-label={t('nt.pickAria')}>
            <p className="muted">
              {!p.structure
                ? t('nt.pickWait')
                : !choices.length
                  ? t('nt.pickNone')
                  : t('nt.pickHint')}
            </p>
            <button
              className="btn small note-draw"
              onClick={() => {
                setPicking(false)
                p.onDraw(at())
              }}
              title={t('nt.drawTitle')}
            >
              <IconRegion /> {t('nt.draw')}
            </button>
            <div className="note-choices">
              {choices.map(({ fig, caption }, i) => (
                <button
                  key={i}
                  className="note-choice"
                  title={caption}
                  onClick={() => {
                    setPicking(false)
                    p.onAdd(fig, at())
                  }}
                >
                  <img src={figUrl(p.pid, fig, 60)} alt="" loading="lazy" />
                  <span>
                    <b>{figName(fig.label)}</b> · p.{fig.page}
                    {figs.some((f) => sameFig(f, fig)) ? <em> · {t('nt.added')}</em> : null}
                  </span>
                  <small>{caption}</small>
                </button>
              ))}
            </div>
          </div>
        ) : null}
        {save.state === 'clash' ? (
          <div className="note-clash" role="alert">
            {t('nt.clash')}
            <button className="btn small" onClick={p.onJoin} title={t('nt.joinTitle')}>
              {t('nt.join')}
            </button>
          </div>
        ) : null}
        <p className={'note-save ' + (save.state === 'error' ? 'error-text' : 'muted')} role="status">
          {save.state === 'clash'
            ? t('nt.savePaused')
            : save.state === 'saving'
            ? t('c.saving')
            : save.state === 'error'
              ? save.why
                ? t('nt.saveFailedWhy')(save.why)
                : t('nt.saveFailed')
              : p.note.updatedAt
                ? t('nt.savedAt')(fmtDate(p.note.updatedAt))
                : ''}
        </p>
      </div>

      {textBox(0)}
      {figs.map((f, k) => {
        const dims = p.structure?.pages[f.page - 1]
        const name = `${figName(f.label)} (p.${f.page})`
        return (
          <section key={ids[k]} className="note-sec" aria-label={name}>
            <div className="note-fig-head">
              <b>{figName(f.label)}</b>
              <button className="note-go" onClick={() => p.onJump(f)} title={t('nt.goTitle')}>
                {t('nt.goPage')(f.page)}
              </button>
              <span className="grow" />
              <button className="x" onClick={() => move(k, -1)} disabled={!k} aria-label={t('nt.upAria')(name)} title={t('nt.upTitle')}>
                <IconUp />
              </button>
              <button className="x" onClick={() => move(k, 1)} disabled={k === figs.length - 1} aria-label={t('nt.downAria')(name)} title={t('nt.downTitle')}>
                <IconDown />
              </button>
              <button
                className="x"
                onClick={() => {
                  if (!confirm(t('nt.removeConfirm')(name))) return
                  p.onNote(removeFig(content, k))
                  p.onReveal({ index: k })
                }}
                aria-label={t('nt.removeAria')(name)}
                title={t('nt.removeTitle')}
              >
                <IconClose />
              </button>
            </div>
            <button className="note-fig" onClick={() => setZoom(f)} title={t('nt.zoomTitle')}>
              {/* width·height: 그림이 오기 전에도 그 높이만큼 자리를 잡는다 */}
              <img
                src={figUrl(p.pid, f, 200)}
                alt={name}
                width={dims ? Math.round((f.bbox[2] - f.bbox[0]) * dims.w * 2) : undefined}
                height={dims ? Math.round((f.bbox[3] - f.bbox[1]) * dims.h * 2) : undefined}
              />
            </button>
            {textBox(k + 1)}
          </section>
        )
      })}

      {zoom ? (
        <FigZoom
          src={figUrl(p.pid, zoom, 300)}
          fig={zoom}
          onGo={() => {
            setZoom(null)
            p.onJump(zoom)
          }}
          onClose={() => setZoom(null)}
        />
      ) : null}
    </div>
  )
}

/** 그림·표 크게 보기: 바깥이나 ×, Esc로 닫는다 */
function FigZoom({ src, fig, onGo, onClose }: { src: string; fig: NoteFig; onGo: () => void; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    if (!ref.current?.open) ref.current?.showModal()
  }, [])
  return (
    <dialog
      ref={ref}
      className="note-zoom"
      aria-label={t('nt.zoomAria')(`${figName(fig.label)} (p.${fig.page})`)}
      onClose={onClose}
      onClick={(e) => e.target === e.currentTarget && ref.current?.close()}
      onKeyDown={(e) => e.stopPropagation()} // Esc가 읽기 화면의 '읽던 곳으로'까지 닫지 않게
    >
      <div className="note-zoom-head">
        <b>{figName(fig.label)}</b>
        <span className="muted">p.{fig.page}</span>
        <span className="grow" />
        <button className="btn small" onClick={onGo}>
          {t('nt.viewInPaper')}
        </button>
        <button className="btn icon small ghost" onClick={() => ref.current?.close()} aria-label={t('c.close')} title={t('c.close') + ' (Esc)'}>
          <IconClose />
        </button>
      </div>
      <div className="note-zoom-body">
        <img src={src} alt={`${figName(fig.label)} (p.${fig.page})`} />
      </div>
    </dialog>
  )
}
