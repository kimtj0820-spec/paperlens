// 대화 아래의 질문 칸
import { useLayoutEffect, useRef } from 'react'
import { t } from '../i18n'
import { IconBulb, IconSend, IconStop } from '../shared/icons'

/** 아래에 붙은 질문 칸(글 길이만큼 늘어남). AI가 연결되지 않았으면 칸 대신 그 까닭과 '설정 열기'. 모델 이름은 마우스를 올릴 때만 */
export function Composer(p: {
  ready: boolean
  text: string
  onText: (t: string) => void
  onSend: () => void
  canSend: boolean
  /** 보낼 수 없는 까닭(빨간 글 대신 옅은 한 줄) */
  why?: string
  placeholder: string
  streaming?: boolean
  onStop?: () => void
  model: string
  engine: string
  onOpenSettings: (tab?: string) => void
  compact?: boolean
}) {
  const ref = useRef<HTMLTextAreaElement>(null)
  useLayoutEffect(() => {
    const ta = ref.current
    if (!ta) return
    ta.style.height = 'auto'
    ta.style.height = Math.min(ta.scrollHeight + 2, 200) + 'px'
  }, [p.text, p.ready])
  if (!p.ready)
    return (
      <div className="mc-cmp-off">
        <IconBulb className="mc-cmp-off-ic" />
        <span>{t('mc.off')}</span>
        <button type="button" className="btn small" onClick={() => p.onOpenSettings('ai')}>
          {t('mc.openSettings')}
        </button>
      </div>
    )
  return (
    <>
      <div className="mc-cmp">
        <textarea
          ref={ref}
          rows={1}
          value={p.text}
          placeholder={p.placeholder}
          aria-label={t('mc.q')}
          onChange={(e) => p.onText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing || e.keyCode === 229) return
            e.preventDefault()
            if (p.canSend) p.onSend()
          }}
        />
        {p.streaming ? (
          <button type="button" className="mc-cmp-send stop" onClick={p.onStop} aria-label={t('c.stop')} title={t('c.stop')}>
            <IconStop />
          </button>
        ) : (
          <button type="button" className="mc-cmp-send" onClick={p.onSend} disabled={!p.canSend} aria-label={t('c.send')} title={t('mc.sendEnter')}>
            <IconSend />
          </button>
        )}
      </div>
      <div className="mc-cmp-hint">
        {p.why ? <span className="mc-cmp-why">{p.why}</span> : null}
        {p.compact ? null : <span className="mc-cmp-keys">{t('mc.keys')}</span>}
        <span className="mc-cmp-privacy" title={t('mc.privacyTitle')(p.model, p.engine === 'api')}>
          {t('mc.privacy')}
        </span>
      </div>
    </>
  )
}
