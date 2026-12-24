// 폴더 이름·논문 제목을 고치는 칸
import { useRef, useState } from 'react'
import { t } from '../i18n'

/** 이름 칸(폴더 이름·논문 제목): Enter나 다른 곳을 누르면 저장, Esc는 그만두기 */
export function NameInput({
  initial,
  onDone,
  label = t('lib.folderName'),
  max = 60,
  className = 'folder-name',
}: {
  initial: string
  onDone: (name: string | null) => void
  label?: string
  max?: number
  className?: string
}) {
  const [v, setV] = useState(initial)
  const ended = useRef(false)
  const end = (name: string | null) => {
    if (ended.current) return
    ended.current = true
    onDone(name)
  }
  return (
    <input
      className={className}
      autoFocus
      value={v}
      maxLength={max}
      placeholder={label}
      aria-label={label}
      onChange={(e) => setV(e.target.value)}
      onKeyDown={(e) => {
        if (e.nativeEvent.isComposing || e.keyCode === 229) return // 한글 조합 중의 Enter(마지막 글자가 아직 안 들어옴)
        if (e.key === 'Enter') end(v.trim() || null)
        else if (e.key === 'Escape') end(null)
      }}
      onBlur={() => end(v.trim() || null)}
    />
  )
}
