// 대화 지우기 확인 창
import { t } from '../i18n'
import { IconTrash } from '../shared/icons'
import { ModalDialog } from '../shared/ModalDialog'
import type { Chat } from '../shared/types'

/** 대화 지우기 확인(되돌릴 수 없음). 열리면 '그대로 두기'에 초점, Esc나 바깥을 누르면 그대로 둔다 */
export function DeleteDialog({ chat, onDone }: { chat: Chat; onDone: (yes: boolean) => void }) {
  return (
    <ModalDialog className="mc-dlg-back" role="alertdialog" labelledBy="mc-dlg-h" describedBy="mc-dlg-p" onClose={() => onDone(false)}>
      <div className="mc-dlg">
        <h3 id="mc-dlg-h">{t('mc.del.title')}</h3>
        <p id="mc-dlg-p">{t('mc.del.body')(chat.title, chat.questions)}</p>
        <div className="mc-dlg-acts">
          <button type="button" className="btn small" onClick={() => onDone(false)}>
            {t('mc.del.keep')}
          </button>
          <button type="button" className="btn small fill-danger" onClick={() => onDone(true)}>
            <IconTrash /> {t('c.delete')}
          </button>
        </div>
      </div>
    </ModalDialog>
  )
}
