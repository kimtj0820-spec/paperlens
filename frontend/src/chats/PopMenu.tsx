// 여러 논문 대화의 작은 메뉴(대화 줄의 ⋯, 폴더 거르기)
import { useEffect, useLayoutEffect, useRef, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { IconCheck } from '../shared/icons'

/** 메뉴 한 줄(null은 구분선). on이 있으면 고른 것에 체크, depth는 폴더 나무 들여쓰기 */
type MenuItem = { label: string; run: () => void; icon?: ReactNode; hint?: string; on?: boolean; danger?: boolean; disabled?: boolean; depth?: number } | null

/** 단추에 붙어 뜨는 작은 메뉴(서재 메뉴와 같은 모양). 바깥을 누르거나 Esc·굴리기·창 크기 바꾸기로 닫는다. 위아래 화살표로 옮겨 다닌다 */
export function PopMenu({ anchor, label, items, onClose, left }: { anchor: HTMLElement; label: string; items: MenuItem[]; onClose: () => void; left?: boolean }) {
  const ref = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = ref.current!
    const r = anchor.getBoundingClientRect()
    const w = el.offsetWidth
    const h = el.offsetHeight
    const y = r.bottom + 4 + h > innerHeight - 8 ? r.top - 4 - h : r.bottom + 4
    el.style.left = `${Math.max(8, Math.min(left ? r.left : r.right - w, innerWidth - w - 8))}px`
    el.style.top = `${Math.max(8, y)}px`
    el.querySelector<HTMLElement>('[aria-checked="true"], button:not(:disabled)')?.focus({ preventScroll: true })
  }, [])
  useEffect(() => {
    const out = (e: Event) => !ref.current?.contains(e.target as Node) && !anchor.contains(e.target as Node) && onClose()
    const close = () => onClose()
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        onClose()
        anchor.focus({ preventScroll: true })
      } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault()
        const bs = [...(ref.current?.querySelectorAll<HTMLElement>('button:not(:disabled)') || [])]
        const i = bs.indexOf(document.activeElement as HTMLElement)
        bs[(i + (e.key === 'ArrowDown' ? 1 : bs.length - 1) + bs.length) % bs.length]?.focus()
      }
    }
    document.addEventListener('pointerdown', out)
    document.addEventListener('keydown', key, true)
    window.addEventListener('scroll', out, true)
    window.addEventListener('resize', close)
    return () => {
      document.removeEventListener('pointerdown', out)
      document.removeEventListener('keydown', key, true)
      window.removeEventListener('scroll', out, true)
      window.removeEventListener('resize', close)
    }
  }, [])
  return createPortal(
    <div className="ctx-menu" role="menu" aria-label={label} ref={ref}>
      {items.map((it, i) =>
        it ? (
          <button
            key={i}
            type="button"
            role={it.on !== undefined ? 'menuitemradio' : 'menuitem'}
            aria-checked={it.on}
            disabled={it.disabled}
            className={it.danger ? 'danger' : undefined}
            style={it.depth ? { paddingLeft: 12 + it.depth * 16 } : undefined}
            onClick={() => {
              onClose()
              anchor.focus({ preventScroll: true })
              it.run()
            }}
          >
            {it.icon ? <span className="mi-ic">{it.icon}</span> : null}
            <span className="mi-label">{it.label}</span>
            {it.hint ? <span className="mi-hint">{it.hint}</span> : null}
            {it.on !== undefined ? <span className="mi-check">{it.on ? <IconCheck /> : null}</span> : null}
          </button>
        ) : (
          <div key={i} className="sep" role="separator" />
        ),
      )}
    </div>,
    document.body,
  )
}
