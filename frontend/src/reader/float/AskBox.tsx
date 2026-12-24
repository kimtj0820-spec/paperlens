// 고른 글·그림 옆에 뜨는 질문 상자
import { useEffect, useRef, useState } from 'react'
import { t } from '../../i18n'
import { IconClose, QUESTION_SVG } from '../../shared/icons'
import { isTouch } from '../../shared/touch'

/** 고른 글 바로 아래에 뜨는 질문 상자. 원문 위 질문 카드(.pl-ask)와 같은 링크 미리보기 창 모양이고,
 *  보내면 닫히고 그 글 옆에 펼친 질문 카드가 붙어 답이 거기 쓰인다. Enter 보내기, Shift+Enter 줄 바꿈, Esc 닫기.
 *  바깥을 누르면 닫되, 쓰던 질문이 있으면 남긴다 */
export function AskBox({ anchor, quote, what, onSend, onClose }: { anchor: DOMRect; quote: string; what?: string; onSend: (q: string) => boolean; onClose: () => void }) {
  const [q, setQ] = useState('')
  const boxRef = useRef<HTMLDivElement>(null)
  const qRef = useRef(q)
  qRef.current = q
  useEffect(() => {
    const away = (e: PointerEvent) => {
      if (!boxRef.current?.contains(e.target as Node) && !qRef.current.trim()) onClose()
    }
    window.addEventListener('pointerdown', away, true)
    return () => window.removeEventListener('pointerdown', away, true)
  }, [onClose])
  const send = () => {
    const t = q.trim()
    if (t && onSend(t)) setQ('')
  }
  const w = Math.min(560, window.innerWidth - 16)
  const h = 230 // 대략의 높이(아래 자리가 모자라면 글 위로)
  const gap = isTouch() ? 30 : 8
  const left = Math.max(8, Math.min(window.innerWidth - w - 8, anchor.right - w / 2))
  const top = anchor.bottom + gap + h < window.innerHeight ? anchor.bottom + gap : Math.max(8, anchor.top - h - gap)
  const flat = quote.replace(/\s+/g, ' ').trim()
  return (
    <div ref={boxRef} className="pl-link-pop pl-ask-box" style={{ left, top, width: w }} role="dialog" aria-label={t('rd.askBoxAria')}>
      <div className="pl-link-pop-head">
        <span className="pl-ask-title" dangerouslySetInnerHTML={{ __html: QUESTION_SVG + t('rd.ask') }} />
        <button type="button" className="pl-ask-close" title={t('c.close') + ' (Esc)'} aria-label={t('c.close')} onClick={onClose}>
          <IconClose />
        </button>
      </div>
      <div className="pl-ask-quote" title={flat}>
        {flat.length > 160 ? flat.slice(0, 160) + '…' : flat}
      </div>
      <div className="pl-ask-more">
        <textarea
          className="pl-ask-input"
          rows={1}
          autoFocus
          value={q}
          placeholder={t('rd.askPlaceholder')(what)}
          aria-label={t('rd.question')}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault()
              send()
            }
          }}
        />
        <button type="button" className="pl-ask-send" disabled={!q.trim()} onClick={send}>
          {t('c.send')}
        </button>
      </div>
    </div>
  )
}
