// 대화 이름을 고치는 칸
import { useRef, useState } from 'react'
import { t } from '../i18n'

/** 이름 칸: Enter나 다른 곳을 누르면 저장, Esc는 그만두기(한글 조합 중 Enter는 무시) */
export function NameInput({ initial, onDone }: { initial: string; onDone: (name: string | null) => void }) {
  const [v, setV] = useState(initial)
  const ended = useRef(false)
  const end = (name: string | null) => {
    if (ended.current) return
    ended.current = true
    onDone(name)
  }
  return (
    <input
      className="mc-name"
      autoFocus
      value={v}
      maxLength={80}
      placeholder={t('mc.namePh')}
      spellCheck={false}
      aria-label={t('mc.nameAria')}
      onChange={(e) => setV(e.target.value)}
      onKeyDown={(e) => {
        if (e.nativeEvent.isComposing || e.keyCode === 229) return
        if (e.key === 'Enter') end(v.trim())
        else if (e.key === 'Escape') end(null)
      }}
      onBlur={() => end(v.trim())}
    />
  )
}
