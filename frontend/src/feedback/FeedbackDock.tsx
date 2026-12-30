// 앱 안의 피드백 창(#/feedback). 설정 창처럼 지금 화면 위 가운데에 뜬다(모양도 styles/settings.css의 .dlg를 함께 쓴다)
import { useEffect, useRef, useState } from 'react'
import { t } from '../i18n'
import { IconClose } from '../shared/icons'
import { ModalDialog } from '../shared/ModalDialog'
import type { FeedbackPost, FeedbackPrefill } from '../shared/types'
import { Board } from './Board'
import { beginDraft, shotInput, useDraft } from './draft'
import { WebLink } from './text'

export function FeedbackDock({ prefill, onClose }: { prefill: FeedbackPrefill | null; onClose: () => void }) {
  const box = useRef<HTMLElement>(null)
  const [openId, setOpenId] = useState<string | null>(null)
  const [reading, setReading] = useState<FeedbackPost | null>(null)
  const { posted } = useDraft()

  useEffect(() => {
    if (prefill) beginDraft(prefill)
    // 터치 화면에서는 자판이 창을 가리므로 창에만 초점을 둔다
    const input = matchMedia('(pointer: coarse)').matches ? null : box.current?.querySelector<HTMLElement>('.fb-title')
    ;(input ?? box.current)?.focus()
  }, [prefill])

  const secret = (reading ?? posted)?.visibility === 'private'
  return (
    <ModalDialog className="dlg-scrim" labelledBy="fb-h" onClose={onClose}>
      <section className="dlg fb fb-dock" ref={box} tabIndex={-1} {...shotInput}>
        <header className="fb-head">
          <h2 id="fb-h">{t('fb.name')}</h2>
          {secret ? null : <WebLink />}
          <button type="button" className="icon-btn" onClick={onClose} aria-label={t('fb.close')} title={t('fb.closeEsc')}>
            <IconClose />
          </button>
        </header>
        <div className="fb-scroll">
          <Board app admin={false} openId={openId} onOpen={setOpenId} onDetail={setReading} />
        </div>
      </section>
    </ModalDialog>
  )
}
