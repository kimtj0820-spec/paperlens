// 뒤 화면을 막는 안내 창의 틀: 초점 가두기·Esc는 브라우저의 <dialog>가 하고, 바깥 누르기와 초점 돌려주기를 더한다.
// className은 화면 전체를 덮는 바탕(.pl-modal-backdrop 등), children이 그 가운데의 창
import { useLayoutEffect, useRef, type ReactNode } from 'react'

// 창이 떠 있으면 키를 뒤 화면에 넘기지 않는다(Esc·Tab·Enter의 브라우저 기본 동작은 그대로).
// 파일을 읽을 때 거는 까닭: 읽기 화면·막대도 window·document에서 키를 들어, 그보다 먼저 걸려 있어야 막힌다.
// '?'만은 가이드가 떠 있을 때 넘긴다: 읽기 화면이 듣고 단축키 탭으로 바꾼다
if (typeof window !== 'undefined')
  window.addEventListener(
    'keydown',
    (e) => {
      const top = document.querySelector('.modal-dialog[open]')
      if (top && !(e.key === '?' && top.querySelector('.guide-modal'))) e.stopImmediatePropagation()
    },
    true,
  )

type Props = { className: string; role?: 'alertdialog'; labelledBy: string; describedBy?: string; onClose: () => void; children: ReactNode }

/** 떠 있는 동안만 그린다(닫으려면 부르는 쪽이 그리지 않는다). 열면 첫 단추에 초점 */
export function ModalDialog({ className, role, labelledBy, describedBy, onClose, children }: Props) {
  const ref = useRef<HTMLDialogElement>(null)
  const pressed = useRef(false) // 바깥에서 누르기 시작했다. 창 안의 글을 끌어 고르다 바깥에서 놓은 것은 닫기가 아니다
  // useEffect가 아닌 까닭: 닫을 때 창이 문서에서 빠지기 전에 닫아야 초점을 돌려줄 수 있다
  useLayoutEffect(() => {
    const el = ref.current!
    const opener = document.activeElement as HTMLElement | null
    el.showModal()
    el.querySelector('button')?.focus() // 좁은 화면에서는 크롬이 굴러가는 창 자체에 초점을 주어 테두리가 생긴다
    return () => {
      el.close()
      opener?.focus({ preventScroll: true }) // 사파리는 스스로 돌려주지 못할 때가 있다
    }
  }, [])
  return (
    <dialog
      ref={ref}
      className={'modal-dialog ' + className}
      role={role}
      aria-labelledby={labelledBy}
      aria-describedby={describedBy}
      // 안에서 연 후원 창이 닫힌 것도 React로는 여기까지 올라온다: 이 창이 정말 닫혔을 때만
      onClose={(e) => !e.currentTarget.open && onClose()}
      onPointerDown={(e) => (pressed.current = e.target === e.currentTarget)}
      onClick={(e) => e.target === e.currentTarget && pressed.current && onClose()}
    >
      {children}
    </dialog>
  )
}
