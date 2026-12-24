// 대화 지우기 확인 창
import { useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'
import { t } from '../i18n'
import { IconTrash } from '../shared/icons'
import type { Chat } from '../shared/types'

/** 대화 지우기 확인(되돌릴 수 없음). 열리면 '그대로 두기'에 초점, Esc나 바깥을 누르면 그대로 둔다 */
export function DeleteDialog({ chat, onDone }: { chat: Chat; onDone: (yes: boolean) => void }) {
  const no = useRef<HTMLButtonElement>(null)
  useEffect(() => no.current?.focus(), [])
  return createPortal(
    <div
      className="mc-dlg-back"
      onPointerDown={(e) => e.target === e.currentTarget && onDone(false)}
      onKeyDown={(e) => {
        if (e.key !== 'Escape') return
        e.stopPropagation()
        onDone(false)
      }}
    >
      <div className="mc-dlg" role="alertdialog" aria-modal="true" aria-labelledby="mc-dlg-h" aria-describedby="mc-dlg-p">
        <h3 id="mc-dlg-h">{t('mc.del.title')}</h3>
        <p id="mc-dlg-p">{t('mc.del.body')(chat.title, chat.questions)}</p>
        <div className="mc-dlg-acts">
          <button ref={no} type="button" className="btn small" onClick={() => onDone(false)}>
            {t('mc.del.keep')}
          </button>
          <button type="button" className="btn small fill-danger" onClick={() => onDone(true)}>
            <IconTrash /> {t('c.delete')}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  )
}
