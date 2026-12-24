// 고른 글·그림 옆에 뜨는 막대의 틀(자리 잡기). 그 안의 단추는 이 폴더의 다른 파일에
import { t } from '../../i18n'
import { isTouch } from '../../shared/touch'

export function FloatingBar({ anchor, children, width = 440 }: { anchor: DOMRect; children: React.ReactNode; width?: number }) {
  // 형광펜 색 동그라미와 '메모'가 붙어 막대가 넓어졌다(좁은 화면에서는 두 줄로 접힌다). 단추가 적은 막대는 width를 좁혀 고른 글 끝 가까이에
  const w = Math.min(width, window.innerWidth - 16)
  // 손가락으로 고를 때는 선택 손잡이와 iOS 선택 메뉴(보통 선택 위쪽)에 겹치지 않게 아래로 더 띄운다
  const gap = isTouch() ? 30 : 8
  const left = Math.max(8, Math.min(window.innerWidth - w - 8, anchor.right - w / 2))
  const below = anchor.bottom + gap + 44 < window.innerHeight
  const top = below ? anchor.bottom + gap : Math.max(8, anchor.top - 44 - gap)
  return (
    // data-anchor-top: 아래 막대와 겹치면 bar/bottombar.ts의 avoid가 고른 글 위로 올린다
    <div className="floatbar" style={{ left, top }} data-anchor-top={anchor.top} role="toolbar" aria-label={t('rd.floatbar')}>
      {children}
    </div>
  )
}
