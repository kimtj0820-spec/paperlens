// '개발자 응원하기' 링크: 후원 페이지(리틀리·Ko-fi·GitHub Sponsors)를 새 탭으로 연다. 후원할 곳이 둘이면 고르는 창을 먼저 띄운다. 주소가 없으면 아무것도 그리지 않는다
import { useEffect, useRef, useState, type MouseEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { getLang, t } from '../i18n'
import { answerSponsor } from '../library/sponsor'
import { sponsorsFor, type SponsorPlace } from '../release'
import { IconClose, IconCup, IconGitHub, IconHeart } from './icons'

/** 지금 화면 언어의 첫 후원 주소(없으면 빈 글). 언어가 바뀌므로 그릴 때마다 부른다 */
export const sponsorUrl = () => sponsorsFor(getLang())[0]?.url || ''

// 고르는 창이 떠 있으면 키를 뒤 화면에 넘기지 않는다(Esc·Tab·Enter의 브라우저 기본 동작은 그대로).
// 파일을 읽을 때 거는 까닭: 사용법 창도 window의 capture로 Esc를 들어, 그보다 먼저 걸려 있어야 막힌다
if (typeof window !== 'undefined') window.addEventListener('keydown', (e) => document.querySelector('.sponsor-pick[open]') && e.stopImmediatePropagation(), true)

/** children이 없으면 하트와 이름. 어디서든 후원 페이지를 열면 후원 안내에 답한 것으로 친다(가운데 단추는 click이 아니라 auxclick으로 온다) */
export function SponsorLink({ className, children }: { className?: string; children?: ReactNode }) {
  const link = useRef<HTMLAnchorElement>(null)
  const [picking, setPicking] = useState(false)
  const places = sponsorsFor(getLang())
  if (!places.length) return null
  const many = places.length > 1
  const onClick = (e: MouseEvent) => {
    if (!many || e.ctrlKey || e.shiftKey || e.metaKey) return answerSponsor()
    e.preventDefault()
    setPicking(true)
  }
  return (
    <>
      <a
        ref={link}
        className={className}
        href={places[0].url}
        target="_blank"
        rel="noopener noreferrer"
        aria-haspopup={many ? 'dialog' : undefined}
        onClick={onClick}
        onAuxClick={(e) => e.button === 1 && answerSponsor()}
      >
        {children ?? (
          <>
            <IconHeart />
            <span>{t('c.sponsor')}</span>
          </>
        )}
      </a>
      {picking ? (
        <SponsorPick
          places={places}
          onClose={() => {
            setPicking(false)
            link.current?.focus({ preventScroll: true }) // 사파리는 누른 링크에 초점을 주지 않아 창이 스스로 돌려주지 못한다
          }}
        />
      ) : null}
    </>
  )
}

/** 후원할 곳 고르기: 바깥이나 ×, Esc로 닫는다. 고르면 새 탭으로 열고 닫힌다 */
function SponsorPick({ places, onClose }: { places: SponsorPlace[]; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    if (!ref.current?.open) ref.current?.showModal()
  }, [])
  const close = () => ref.current?.close()
  const pick = () => {
    close()
    answerSponsor()
  }
  return createPortal(
    <dialog
      ref={ref}
      className="sponsor-pick"
      aria-label={t('c.sponsor')}
      onClose={onClose}
      onClick={(e) => {
        e.stopPropagation() // React 이벤트는 포털을 넘어 뒤 창까지 올라간다
        if (e.target === e.currentTarget) close()
      }}
    >
      <div className="sponsor-pick-in">
        <div className="sponsor-pick-head">
          <h2>{t('c.sponsor')}</h2>
          <button type="button" className="btn icon small ghost" onClick={close} aria-label={t('c.close')} title={t('c.close') + ' (Esc)'}>
            <IconClose />
          </button>
        </div>
        <p>{t('c.sponsorWhere')}</p>
        <div className="sponsor-pick-places">
          {places.map(({ id, url }) => (
            <a key={id} href={url} target="_blank" rel="noopener noreferrer" onClick={pick} onAuxClick={(e) => e.button === 1 && pick()}>
              {id === 'kofi' ? <IconCup /> : <IconGitHub />}
              <b>{id === 'kofi' ? 'Ko-fi' : 'GitHub Sponsors'}</b>
              <span>{t(id === 'kofi' ? 'c.sponsorKofi' : 'c.sponsorGithub')}</span>
            </a>
          ))}
        </div>
        <p>{t('c.sponsorSame')}</p>
      </div>
    </dialog>,
    document.body,
  )
}
