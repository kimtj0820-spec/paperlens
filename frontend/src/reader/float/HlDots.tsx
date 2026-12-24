// 고른 글 막대의 형광펜 색 동그라미와 밑줄 단추
import { useEffect, useRef, useState } from 'react'
import { t } from '../../i18n'
import { scHint } from '../../shared/shortcuts'
import type { MarkColor } from '../../shared/types'
import { MARK_COLORS, type PaintKind } from '../marks/marks'

/** 고른 글 막대의 형광펜 색 동그라미. 동그라미에 마우스를 잠시 올려 두면(손가락은 길게 누르면) 그 아래에 같은 색 '밑줄' 단추가 뜬다
 *  (밑줄 단추 4개를 막대에 늘 두니 막대가 너무 길다고 해서 숨겼다. 사용자 요청 2026-11-20) */
const PEEK_MS = 450
export function HlDots({ last, onPick }: { last: MarkColor; onPick: (c: MarkColor, kind: PaintKind) => void }) {
  // up: 막대가 화면 아래 끝 가까이면 밑줄 단추를 동그라미 위에
  const [peek, setPeek] = useState<{ c: MarkColor; up: boolean } | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const hide = useRef<ReturnType<typeof setTimeout>>(undefined)
  const byTouch = useRef(false) // 길게 눌러 띄운 뒤 손을 떼면 오는 click은 형광펜으로 치지 않는다
  useEffect(
    () => () => {
      clearTimeout(timer.current)
      clearTimeout(hide.current)
    },
    [],
  )
  const show = (c: MarkColor, el: HTMLElement) => setPeek({ c, up: el.getBoundingClientRect().bottom + 48 > window.innerHeight })
  return (
    <span
      className="fb-dots"
      role="group"
      aria-label={t('rd.highlight')}
      onMouseLeave={() => {
        clearTimeout(timer.current)
        hide.current = setTimeout(() => setPeek(null), 350)
      }}
      onMouseEnter={() => clearTimeout(hide.current)}
    >
      {MARK_COLORS.map(([c, n]) => (
        <span key={c} className="hl-wrap">
          <button
            className={`hl-dot c-${c}${last === c ? ' last' : ''}`}
            title={t('rd.hlTitle')(n) + scHint(`sel-hl-${c}`)}
            aria-label={t('rd.hlAria')(n)}
            onMouseDown={(e) => e.preventDefault()}
            onMouseEnter={(e) => {
              const el = e.currentTarget
              clearTimeout(timer.current)
              if (peek) show(c, el) // 밑줄 단추가 떠 있으면 옆 색으로 옮길 때 바로 바꾼다
              else timer.current = setTimeout(() => show(c, el), PEEK_MS)
            }}
            onTouchStart={(e) => {
              const el = e.currentTarget
              byTouch.current = false
              clearTimeout(timer.current)
              timer.current = setTimeout(() => {
                byTouch.current = true
                show(c, el)
              }, 500)
            }}
            onTouchMove={() => clearTimeout(timer.current)}
            onTouchEnd={() => clearTimeout(timer.current)}
            onContextMenu={(e) => e.preventDefault()}
            onClick={() => {
              if (byTouch.current) {
                byTouch.current = false
                return
              }
              onPick(c, 'hl')
            }}
          />
          {peek?.c === c ? (
            <button
              className={`ul-peek c-${c}${peek.up ? ' up' : ''}`}
              title={t('rd.ulTitle')(n) + scHint(`sel-ul-${c}`)}
              aria-label={t('rd.ulAria')(n)}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => onPick(c, 'ul')}
            >
              {t('rd.underline')}
            </button>
          ) : null}
        </span>
      ))}
    </span>
  )
}
