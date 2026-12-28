// '개발자 응원하기' 링크: 후원 페이지(리틀리·GitHub Sponsors)를 새 탭으로 연다. 주소가 없으면 아무것도 그리지 않는다
import type { ReactNode } from 'react'
import { getLang, t } from '../i18n'
import { answerSponsor } from '../library/sponsor'
import { sponsorUrlFor } from '../release'
import { IconHeart } from './icons'

/** 지금 화면 언어의 후원 주소(없으면 빈 글). 언어가 바뀌므로 그릴 때마다 부른다 */
export const sponsorUrl = () => sponsorUrlFor(getLang())

/** children이 없으면 하트와 이름. 어디서 열든 후원 안내에 답한 것으로 친다(가운데 단추는 click이 아니라 auxclick으로 온다) */
export function SponsorLink({ className, children }: { className?: string; children?: ReactNode }) {
  const url = sponsorUrl()
  if (!url) return null
  return (
    <a className={className} href={url} target="_blank" rel="noopener noreferrer" onClick={answerSponsor} onAuxClick={(e) => e.button === 1 && answerSponsor()}>
      {children ?? (
        <>
          <IconHeart />
          <span>{t('c.sponsor')}</span>
        </>
      )}
    </a>
  )
}
