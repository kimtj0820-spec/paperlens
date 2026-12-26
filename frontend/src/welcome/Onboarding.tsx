// 신규 사용자를 위한 3단계 점진적 온보딩:
// 1) ReaderTour: 읽기 화면 첫 진입 시 4스텝 스포트라이트 투어(건너뛰기 가능, 투어 중 하단 툴바 고정)
// 2) GuideModal: 서재·리더·'?' 키로 언제든 여는 인앱 기능 가이드 + 단축키 치트시트 + 로컬 설치 안내
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import {
  IconBookOpen,
  IconBulb,
  IconChat,
  IconClose,
  IconDownload,
  IconExternal,
  IconGitHub,
  IconHeart,
  IconHelp,
  IconNote,
  IconRegion,
  IconSide,
  IconSpark,
} from '../shared/icons'
import { GITHUB_RELEASES_URL, GITHUB_URL, IS_WEB, SPONSOR_LABEL, SPONSOR_URL } from '../release'
import { t } from '../i18n'
import { SC_ACTIONS, SC_GROUPS, scGroupLabel, scKey } from '../shared/shortcuts'
import { pref, setPref } from '../shared/theme'

export const ONBOARD_KEY = 'pl.onboarded.v1'

export type TourStepId = 'overlay' | 'select' | 'region' | 'ai'

type TourStep = {
  id: TourStepId
  /** 강조할 요소. 없으면 ReaderTour의 locate가 자리를 준다(지금 열린 논문의 실제 문장) */
  selector?: string
  /** 'bottom': 아래에 자리가 없으면 위로(강조한 곳을 가리지 않게) */
  prefer: 'top' | 'bottom' | 'left'
}

// 글(제목·설명·팁)은 그릴 때 화면 언어로 읽는다: t(`gd.tour.${id}`)
const TOUR_STEPS: TourStep[] = [
  { id: 'overlay', selector: '[data-sc="view-overlay"]', prefer: 'top' },
  { id: 'select', prefer: 'bottom' },
  { id: 'region', selector: '[data-sc="region"]', prefer: 'top' },
  { id: 'ai', selector: '.col-ai:not(.away), [data-sc="ai"]', prefer: 'left' },
]

const sameRect = (a: DOMRect | null, b: DOMRect | null) =>
  a === b || (!!a && !!b && Math.abs(a.left - b.left) < 0.5 && Math.abs(a.top - b.top) < 0.5 && Math.abs(a.width - b.width) < 0.5 && Math.abs(a.height - b.height) < 0.5)

export function hasCompletedTour(): boolean {
  return pref(ONBOARD_KEY, '') === '1'
}

export function resetTourFlag(): void {
  setPref(ONBOARD_KEY, '')
}

/** 읽기 화면 첫 진입 4스텝 스포트라이트 투어. */
export function ReaderTour({
  open,
  onDone,
  onStepChange,
  locate,
  reveal,
}: {
  open: boolean
  onDone: () => void
  onStepChange?: (stepId: string | null) => void
  /** selector가 없는 단계의 강조 자리(화면 좌표). 아직 못 찾으면 null(강조 없이 안내만) */
  locate?: (stepId: TourStepId) => DOMRect | null
  /** 단계가 열릴 때 한 번: 강조할 곳이 화면 밖이면 옮겨 둔다 */
  reveal?: (stepId: TourStepId) => void
}) {
  const [step, setStep] = useState(0)
  const [rect, setRect] = useState<DOMRect | null>(null)
  const [cardH, setCardH] = useState(220)
  const cardRef = useRef<HTMLDivElement>(null)
  const locateRef = useRef(locate)
  locateRef.current = locate
  const revealRef = useRef(reveal)
  revealRef.current = reveal

  const finish = useCallback(() => {
    setPref(ONBOARD_KEY, '1')
    onStepChange?.(null)
    onDone()
  }, [onDone, onStepChange])

  useEffect(() => {
    if (!open) return
    setStep(0)
  }, [open])

  useEffect(() => {
    if (!open) {
      onStepChange?.(null)
      return
    }
    onStepChange?.(TOUR_STEPS[step]?.id || null)
  }, [open, step, onStepChange])

  // onStepChange는 부른 쪽이 그릴 때마다 새로 만들어 자주 다시 불린다: 옮기기는 단계가 바뀔 때만
  useEffect(() => {
    const id = TOUR_STEPS[step]?.id
    if (open && id) revealRef.current?.(id)
  }, [open, step])

  const measure = useCallback(() => {
    if (!open) return
    const cur = TOUR_STEPS[step]
    if (!cur) return
    let r: DOMRect | null = null
    if (cur.selector) r = (document.querySelector(cur.selector) as HTMLElement | null)?.getBoundingClientRect() || null
    else r = locateRef.current?.(cur.id) || null
    if (r && !r.width && !r.height) r = null
    setRect((prev) => (sameRect(prev, r) ? prev : r))
  }, [open, step])

  useLayoutEffect(() => {
    if (!open) return
    measure()
    // 논문이 늦게 그려지거나(쪽·번역 상자) 칸이 열리며 움직이는 것을 따라간다. 스크롤은 바로 따라간다
    const iv = setInterval(measure, 300)
    let raf = 0
    const onMove = () => {
      cancelAnimationFrame(raf)
      raf = requestAnimationFrame(measure)
    }
    window.addEventListener('resize', onMove)
    window.addEventListener('scroll', onMove, true)
    return () => {
      clearInterval(iv)
      cancelAnimationFrame(raf)
      window.removeEventListener('resize', onMove)
      window.removeEventListener('scroll', onMove, true)
    }
  }, [open, measure])

  // 말풍선 실제 높이(단계마다 글 길이가 달라 위·아래 자리를 정확히 고르려고)
  useLayoutEffect(() => {
    const h = cardRef.current?.offsetHeight
    if (h && Math.abs(h - cardH) > 1) setCardH(h)
  })

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        finish()
      } else if (e.key === 'ArrowRight' || e.key === 'Enter') {
        e.preventDefault()
        if (step + 1 < TOUR_STEPS.length) setStep((s) => s + 1)
        else finish()
      } else if (e.key === 'ArrowLeft' && step > 0) {
        e.preventDefault()
        setStep((s) => s - 1)
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [open, step, finish])

  if (!open) return null
  const cur = TOUR_STEPS[step]
  const txt = t(`gd.tour.${cur.id}`)
  const vw = window.innerWidth
  const vh = window.innerHeight
  const cardW = Math.min(352, vw - 24)
  // 문장 강조(selector 없는 단계)는 줄 사이가 좁아 여백을 줄인다(위·아래 줄 글자에 테두리가 걸치지 않게)
  const pad = cur.selector ? 6 : 3

  let left = Math.round((vw - cardW) / 2)
  let top = Math.round((vh - cardH) / 2)
  if (rect) {
    if (cur.prefer === 'top') {
      left = Math.max(12, Math.min(vw - cardW - 12, rect.left + rect.width / 2 - cardW / 2))
      top = Math.max(54, rect.top - cardH - 18)
    } else if (cur.prefer === 'left' && rect.left > cardW + 24) {
      left = Math.max(12, rect.left - cardW - 18)
      top = Math.max(58, Math.min(vh - cardH - 80, rect.top + 48))
    } else {
      // 아래에 자리가 있으면 아래, 없으면 위. 둘 다 없으면 넓은 쪽 끝에 붙인다
      left = Math.max(12, Math.min(vw - cardW - 12, rect.left + rect.width / 2 - cardW / 2))
      const below = rect.bottom + 14
      const above = rect.top - cardH - 14
      if (below + cardH <= vh - 12) top = below
      else if (above >= 54) top = above
      else top = vh - rect.bottom >= rect.top ? Math.max(12, vh - cardH - 12) : 54
    }
  }

  return (
    <div className="tour-layer" role="dialog" aria-modal="false" aria-label={t('gd.tour.aria')}>
      <div className="tour-scrim" onClick={finish} />
      {rect ? (
        <div
          className="tour-spot"
          style={{
            left: Math.max(4, rect.left - pad),
            top: Math.max(4, rect.top - pad),
            width: Math.min(vw - 8, rect.width + pad * 2),
            height: Math.min(vh - 8, rect.height + pad * 2),
            borderRadius: cur.selector ? undefined : 6,
          }}
        />
      ) : null}
      <div ref={cardRef} className="tour-card" style={{ left, top, width: cardW }}>
        <div className="tour-head">
          <span className="tour-step">
            <IconSpark /> {t('gd.tour.step')(step + 1, TOUR_STEPS.length)}
          </span>
          <button type="button" className="icon-btn tiny" onClick={finish} aria-label={t('gd.tour.closeAria')} title={t('gd.tour.skipTitle')}>
            <IconClose />
          </button>
        </div>
        <h3>{txt.title}</h3>
        <p className="tour-body">{txt.body}</p>
        <p className="tour-tip">{txt.tip}</p>
        <div className="tour-foot">
          <button type="button" className="btn small ghost" onClick={finish}>
            {t('gd.tour.skip')}
          </button>
          <div className="tour-nav">
            {step > 0 ? (
              <button type="button" className="btn small" onClick={() => setStep((s) => s - 1)}>
                {t('gd.tour.prev')}
              </button>
            ) : null}
            <button
              type="button"
              className="btn small primary"
              onClick={() => (step + 1 < TOUR_STEPS.length ? setStep((s) => s + 1) : finish())}
            >
              {step + 1 < TOUR_STEPS.length ? t('gd.tour.next') : t('gd.tour.start')}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

export type GuideTab = 'features' | 'shortcuts' | 'install'

const FEATURE_CARDS = [
  [<IconSide />, 'gd.card.overlay'],
  [<IconBulb />, 'gd.card.select'],
  [<IconRegion />, 'gd.card.region'],
  [<IconNote />, 'gd.card.notes'],
  [<IconBookOpen />, 'gd.card.library'],
  [<IconChat />, 'gd.card.multi'],
] as const

const B = (s: string) => <strong key={s}>{s}</strong>
const C = (s: string) => <code key={s}>{s}</code>

/** 상시 재진입 가능한 인앱 사용 가이드 & 단축키 치트시트 모달. */
export function GuideModal({
  open,
  initialTab = 'features',
  canReplayTour,
  onReplayTour,
  onOpenSample,
  onOpenSettings,
  onClose,
}: {
  open: boolean
  initialTab?: GuideTab
  canReplayTour?: boolean
  onReplayTour?: () => void
  onOpenSample?: () => void
  onOpenSettings?: (tab?: string) => void
  onClose: () => void
}) {
  const [tab, setTab] = useState<GuideTab>(initialTab)

  useEffect(() => {
    if (open) setTab(initialTab)
  }, [open, initialTab])

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        onClose()
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [open, onClose])

  if (!open) return null

  return (
    <div className="pl-modal-backdrop" role="presentation" onClick={onClose}>
      <div className="pl-modal guide-modal" role="dialog" aria-modal="true" aria-labelledby="guide-modal-title" onClick={(e) => e.stopPropagation()}>
        <div className="pl-modal-head">
          <div className="pl-modal-title-wrap">
            <h2 id="guide-modal-title">
              <IconHelp /> {t('gd.title')}
            </h2>
            <span className="muted small">{t('gd.reopenHint')}</span>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label={t('c.close')} title={t('gd.closeTitle')}>
            <IconClose />
          </button>
        </div>

        <div className="guide-tabs" role="tablist" aria-label={t('gd.tabsAria')}>
          <button type="button" role="tab" aria-selected={tab === 'features'} className={'guide-tab' + (tab === 'features' ? ' on' : '')} onClick={() => setTab('features')}>
            {t('gd.tab.features')}
          </button>
          <button type="button" role="tab" aria-selected={tab === 'shortcuts'} className={'guide-tab' + (tab === 'shortcuts' ? ' on' : '')} onClick={() => setTab('shortcuts')}>
            {t('gd.tab.shortcuts')}
          </button>
          <button type="button" role="tab" aria-selected={tab === 'install'} className={'guide-tab' + (tab === 'install' ? ' on' : '')} onClick={() => setTab('install')}>
            {IS_WEB ? t('gd.tab.installWeb') : t(SPONSOR_URL ? 'gd.tab.install' : 'gd.tab.installNoSponsor')}
          </button>
        </div>

        <div className="guide-body">
          {tab === 'features' ? (
            <>
              <div className="guide-grid">
                {FEATURE_CARDS.map(([icon, key]) => {
                  const c = t(key)
                  return (
                    <div key={key} className="guide-card">
                      <div className="gc-head">
                        <span className="gc-ic">{icon}</span>
                        <h3>{c.title}</h3>
                      </div>
                      <p>{c.desc}</p>
                    </div>
                  )
                })}
              </div>
              <div className="guide-foot-bar">
                {canReplayTour && onReplayTour ? (
                  <button
                    type="button"
                    className="btn small primary"
                    onClick={() => {
                      onClose()
                      onReplayTour()
                    }}
                  >
                    <IconSpark /> {t('gd.replayTour')}
                  </button>
                ) : onOpenSample ? (
                  <button
                    type="button"
                    className="btn small primary"
                    onClick={() => {
                      onClose()
                      onOpenSample()
                    }}
                  >
                    <IconSpark /> {t('gd.trySample')}
                  </button>
                ) : null}
                <span className="muted small">{t('gd.toolbarHint')}</span>
              </div>
            </>
          ) : tab === 'shortcuts' ? (
            <div className="guide-sc">
              <div className="guide-sc-grid">
                {SC_GROUPS.map((gid) => {
                  const items = SC_ACTIONS.filter((a) => a.group === gid)
                  return (
                    <section key={gid} className="guide-sc-group">
                      <h4>{scGroupLabel(gid)}</h4>
                      <ul>
                        {items.map((a) => {
                          const k = scKey(a.id)
                          return (
                            <li key={a.id}>
                              <span>{a.label}</span>
                              {k ? <kbd>{k}</kbd> : <span className="muted tiny">{t('gd.sc.off')}</span>}
                            </li>
                          )
                        })}
                        {gid === 'reader' ? (
                          <>
                            <li>
                              <span>{t('rd.find')}</span>
                              <kbd>Ctrl+F</kbd>
                            </li>
                            <li>
                              <span>{t('gd.sc.openGuide')}</span>
                              <kbd>?</kbd>
                            </li>
                          </>
                        ) : null}
                      </ul>
                    </section>
                  )
                })}
              </div>
              {onOpenSettings ? (
                <div className="guide-foot-bar">
                  <button
                    type="button"
                    className="btn small"
                    onClick={() => {
                      onClose()
                      onOpenSettings('shortcuts')
                    }}
                  >
                    {t('gd.sc.edit')}
                  </button>
                </div>
              ) : null}
            </div>
          ) : (
            <div className="guide-install">
              <p className="guide-install-lead">{t('gd.install.lead')(B)}</p>
              <ol className="guide-steps">
                <li>
                  <strong>{t('gd.install.s1t')}</strong>
                  <span>{t('gd.install.s1')}</span>
                </li>
                <li>
                  <strong>{t('gd.install.s2t')}</strong>
                  <span>{t('gd.install.s2')(C)}</span>
                </li>
                <li>
                  <strong>{t('gd.install.s3t')}</strong>
                  <span>{t('gd.install.s3')}</span>
                </li>
              </ol>
              <div className="limit-actions">
                <a className="btn primary" href={GITHUB_RELEASES_URL} target="_blank" rel="noopener noreferrer">
                  <IconDownload />
                  <span>{t('gd.install.get')}</span>
                  <IconExternal />
                </a>
                <a className="btn ghost" href={GITHUB_URL} target="_blank" rel="noopener noreferrer">
                  <IconGitHub />
                  <span>{t('gd.install.repo')}</span>
                </a>
                {SPONSOR_URL && (
                  <a className="btn ghost sponsor-link" href={SPONSOR_URL} target="_blank" rel="noopener noreferrer">
                    <IconHeart />
                    <span>{SPONSOR_LABEL || t('c.sponsor')}</span>
                  </a>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
