// 이름을 그 자리에서 고치는 칸(폴더 이름·논문 제목·대화 이름)
import { useRef, useState } from 'react'
import { t } from '../i18n'

/** 이름 칸: Enter나 다른 곳을 누르면 앞뒤 빈칸을 뺀 글을, Esc는 null을 onDone에 준다. 빈 글('')을 어떻게 할지는 부르는 쪽이 정한다 */
export function NameInput({
  initial,
  onDone,
  label = t('lib.folderName'),
  max = 60,
  className = 'folder-name',
  placeholder = label,
  spellCheck,
}: {
  initial: string
  onDone: (name: string | null) => void
  label?: string
  max?: number
  className?: string
  placeholder?: string
  spellCheck?: boolean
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
      placeholder={placeholder}
      spellCheck={spellCheck}
      aria-label={label}
      onChange={(e) => setV(e.target.value)}
      onKeyDown={(e) => {
        if (e.nativeEvent.isComposing || e.keyCode === 229) return // 한글 조합 중의 Enter(마지막 글자가 아직 안 들어옴)
        if (e.key === 'Enter') end(v.trim())
        else if (e.key === 'Escape') end(null)
      }}
      onBlur={() => end(v.trim())}
    />
  )
}
