// 아래 막대 위로 여는 메뉴(⋯, 확대·축소)의 열고 닫기와 키보드 움직임
import { useEffect, useRef, useState } from 'react'

export function useBarMenu() {
  const menuRef = useRef<HTMLDivElement>(null)
  // ⋯ 메뉴(막대에서 접힌 단추) · % 메뉴(좁을 때의 확대·축소). 막대 위로 연다
  const [barMenu, setBarMenu] = useState<{ kind: 'more' | 'zoom'; style: React.CSSProperties; opener: HTMLElement; kb: boolean } | null>(null)
  const openBarMenu = (kind: 'more' | 'zoom', e: React.MouseEvent<HTMLElement>) => {
    if (barMenu?.kind === kind) return setBarMenu(null)
    const r = e.currentTarget.getBoundingClientRect()
    const bottom = window.innerHeight - r.top + 8
    setBarMenu({ kind, opener: e.currentTarget, kb: e.detail === 0, style: kind === 'more' ? { right: window.innerWidth - r.right, bottom } : { left: r.left, bottom } })
  }
  useEffect(() => {
    if (!barMenu) return
    if (barMenu.kb) menuRef.current?.querySelector<HTMLElement>('button')?.focus()
    const away = (e: PointerEvent) => {
      if (!menuRef.current?.contains(e.target as Node) && !barMenu.opener.contains(e.target as Node)) setBarMenu(null)
    }
    // Esc는 메뉴만 닫는다(고른 글 막대·'읽던 곳으로'는 그대로)
    const esc = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.stopPropagation()
      setBarMenu(null)
      barMenu.opener.focus()
    }
    const close = () => setBarMenu(null)
    document.addEventListener('pointerdown', away, true)
    document.addEventListener('keydown', esc, true)
    window.addEventListener('resize', close)
    return () => {
      document.removeEventListener('pointerdown', away, true)
      document.removeEventListener('keydown', esc, true)
      window.removeEventListener('resize', close)
    }
  }, [barMenu])
  const menuKeys = (e: React.KeyboardEvent) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
    e.preventDefault()
    const items = [...(menuRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled)') || [])]
    const i = items.indexOf(document.activeElement as HTMLElement)
    items[(i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]?.focus()
  }
  return { menuRef, barMenu, setBarMenu, openBarMenu, menuKeys }
}
