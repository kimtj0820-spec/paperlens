// 앱 안의 피드백 창(#/feedback). 뒤 화면을 막지 않는 왼쪽 아래 작은 창이라 원문·번역을 보면서 쓴다
import { useEffect, useRef, useState } from 'react'
import { t } from '../i18n'
import { IconClose } from '../shared/icons'
import type { FeedbackPost, FeedbackPrefill } from '../shared/types'
import { Board } from './Board'
import { beginDraft, useDraft } from './draft'
import { WebLink } from './text'

export function FeedbackDock({ prefill, onClose }: { prefill: FeedbackPrefill | null; onClose: () => void }) {
  const box = useRef<HTMLElement>(null)
  const close = useRef(onClose)
  close.current = onClose
  const [openId, setOpenId] = useState<string | null>(null)
  const [reading, setReading] = useState<FeedbackPost | null>(null)
  const { posted } = useDraft()

  useEffect(() => {
    if (prefill) beginDraft(prefill)
    // 터치 화면에서는 자판이 창을 가리므로 창에만 초점을 둔다
    const input = matchMedia('(pointer: coarse)').matches ? null : box.current?.querySelector<HTMLElement>('.fb-title')
    ;(input ?? box.current)?.focus()
  }, [prefill])
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null
    const el = box.current!
    // 창 안에서 누른 글쇠는 뒤 화면(읽기 단축키)으로 넘기지 않는다. 창 밖의 Esc는 뒤 화면의 것
    const key = (e: KeyboardEvent) => {
      e.stopPropagation()
      if (e.key === 'Escape' && !e.isComposing) close.current()
    }
    el.addEventListener('keydown', key)
    return () => {
      el.removeEventListener('keydown', key)
      if (el.contains(document.activeElement) || document.activeElement === document.body) opener?.focus?.()
    }
  }, [])

  const secret = (reading ?? posted)?.visibility === 'private'
  return (
    <section className="fb fb-dock" ref={box} tabIndex={-1} role="dialog" aria-label={t('fb.name')}>
      <header className="fb-head">
        <h2>{t('fb.name')}</h2>
        {secret ? null : <WebLink />}
        <button type="button" className="x" onClick={onClose} aria-label={t('fb.close')} title={t('fb.closeEsc')}>
          <IconClose />
        </button>
      </header>
      <div className="fb-scroll">
        <Board app admin={false} openId={openId} onOpen={setOpenId} onDetail={setReading} />
      </div>
    </section>
  )
}
