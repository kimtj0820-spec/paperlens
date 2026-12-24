// 서재의 메뉴(단추 메뉴, 오른쪽 클릭 메뉴). 항목은 Library가 만들고, 자리 잡기·닫기·화살표도 Library의 효과가 한다
import type { ReactNode, RefObject } from 'react'
import { IconCheck } from '../shared/icons'

/** 메뉴 항목(null은 구분선). checked가 있으면 켜고 끄는 항목, keep이면 누른 뒤에도 메뉴가 남는다(run이 메뉴를 새로 연다). depth: 폴더 나무의 들여쓰기 */
export type MenuItem = { name: string; run: () => void; icon?: ReactNode; tone?: string; hint?: string; checked?: boolean; disabled?: boolean; danger?: boolean; keep?: boolean; depth?: number } | null
/** 메뉴를 열 자리: (x, y)에서 아래로(end면 x가 오른쪽 끝), 아래가 모자라면 above에서 위로. anchor·key는 메뉴를 연 단추 */
export type At = { x: number; y: number; above?: number; end?: boolean; anchor?: HTMLElement; key?: string }
export type Menu = At & { label: string; head?: string; items: MenuItem[]; focus?: number }

/** 단추 바로 아래(end면 오른쪽 끝을 맞춤). 아래가 모자라면 단추 위로 */
export function under(el: HTMLElement, key: string, end = false): At {
  const r = el.getBoundingClientRect()
  return { x: end ? r.right : r.left, y: r.bottom + 4, above: r.top - 4, end, anchor: el, key }
}

export function LibraryMenu({ menu, setMenu, menuRef }: { menu: Menu; setMenu: (m: Menu | null) => void; menuRef: RefObject<HTMLDivElement | null> }) {
  return (
    <div className="ctx-menu" role="menu" aria-label={menu.label} ref={menuRef} style={{ left: menu.x, top: menu.y }}>
      {menu.head ? (
        <div className="head" title={menu.head}>
          {menu.head}
        </div>
      ) : null}
      {menu.items.map((it, i) =>
        it ? (
          <button
            key={i}
            type="button"
            role={it.checked !== undefined ? 'menuitemcheckbox' : 'menuitem'}
            aria-checked={it.checked}
            data-i={i}
            disabled={it.disabled}
            className={it.danger ? 'danger' : undefined}
            style={it.depth ? { paddingLeft: 12 + it.depth * 16 } : undefined}
            onClick={() => {
              if (!it.keep) {
                setMenu(null)
                menu.anchor?.focus({ preventScroll: true })
              }
              it.run()
            }}
          >
            {it.icon ? <span className={'mi-ic' + (it.tone ? ' ' + it.tone : '')}>{it.icon}</span> : null}
            <span className="mi-label">{it.name}</span>
            {it.hint ? <span className="mi-hint">{it.hint}</span> : null}
            {it.checked !== undefined ? <span className="mi-check">{it.checked ? <IconCheck /> : null}</span> : null}
          </button>
        ) : (
          <div key={i} className="sep" role="separator" />
        ),
      )}
    </div>
  )
}
