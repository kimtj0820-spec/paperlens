// 웹 체험판(release.ts의 IS_WEB) → GitHub 무료 로컬 설치 / 개발자 후원 전환 UI, 서버 한도 연결, 소개 화면의 광고 칸.
// 로컬 설치판에서는 광고 칸과 체험 제한 UI가 아예 렌더링되지 않는다.
// 광고는 소개 화면(Landing)에만 둔다. 앱 안(서재·읽기 화면·안내 창)에는 광고 없이 설치·후원 단추만 둔다.
import { useEffect, useState } from 'react'
import { get } from '../shared/api'
import { t } from '../i18n'
import { IconClose, IconDownload, IconExternal, IconGitHub, IconHeart, IconSpark } from '../shared/icons'
import { ADS_ENABLED, DEMO_PAPER_LIMIT, GITHUB_RELEASES_URL, GITHUB_URL, IS_WEB, SPONSOR_LABEL, SPONSOR_URL } from '../release'
import { pref, setPref } from '../shared/theme'

// ----- 서버 한도(paperlens/demo.py) -----

type DemoKind = 'upload' | 'translate' | 'summary' | 'ask'
/** 서버 demo.status()와 같은 꼴(GET /api/demo) */
export type DemoStatus = {
  limits: Record<DemoKind, number>
  used: Record<DemoKind, number>
  aiOpen: boolean
  keepHours: number
  maxMb: number
  maxPages: number
}

const KINDS: DemoKind[] = ['upload', 'translate', 'summary', 'ask']
const B = (s: string) => <strong key={s}>{s}</strong>
const C = (s: string) => <code key={s}>{s}</code>

/** 체험판이면 서버의 한도와 쓴 양(한도 안내 창이 뜰 때마다 다시 읽는다). 내 컴퓨터 앱이면 늘 null */
export function useDemoStatus(): DemoStatus | null {
  const [st, setSt] = useState<DemoStatus | null>(null)
  useEffect(() => {
    if (!IS_WEB) return
    const load = () => get<DemoStatus>('/api/demo').then(setSt, () => {})
    load()
    window.addEventListener('pl-demo-limit', load)
    return () => window.removeEventListener('pl-demo-limit', load)
  }, [])
  return st
}

/** '논문 1/1 · 전체 번역 2/3 · …' 남은 양 */
export function demoLeft(st: DemoStatus): string {
  return KINDS.map((k) => `${t(`dm.kind.${k}`)} ${Math.max(0, st.limits[k] - st.used[k])}/${st.limits[k]}`).join(' · ')
}

/** 설치판에만 있는 기능을 눌렀을 때(DemoLimitModal이 연다). feature: 화면 언어로 쓴 기능 이름 */
export function showDemoLocked(feature: string) {
  window.dispatchEvent(new CustomEvent('pl-demo-limit', { detail: { kind: 'locked', message: t('dm.locked')(feature) } }))
}

/** 한도·잠금 안내 창(웹 체험판 App에 하나). api.ts가 서버의 429 demo_limit에서, showDemoLocked가 보내는 'pl-demo-limit' 이벤트로 열린다 */
export function DemoLimitModal({ onOpenSample }: { onOpenSample?: () => void }) {
  const [msg, setMsg] = useState<string | null>(null)
  useEffect(() => {
    const on = (e: Event) => setMsg((e as CustomEvent).detail?.message || t('dm.limitDefault'))
    window.addEventListener('pl-demo-limit', on)
    return () => window.removeEventListener('pl-demo-limit', on)
  }, [])
  if (!IS_WEB || msg === null) return null
  return (
    <LimitModal
      reason="limit"
      message={msg}
      onOpenSample={
        onOpenSample
          ? () => {
              setMsg(null)
              onOpenSample()
            }
          : undefined
      }
      onClose={() => setMsg(null)}
    />
  )
}

// ----- 광고 칸(소개 화면만) -----

export type AdPlacement = 'landing-mid'

// 그릴 때마다 읽는다(화면 언어를 따르게)
const adMeta = (p: AdPlacement): { label: string; title: string; copy: string; size: string } =>
  ({
    'landing-mid': { label: t('dm.ad.label'), title: t('dm.ad.title'), copy: t('dm.ad.copy'), size: t('dm.ad.size') },
  })[p]

/** CLS=0 고정 높이 비침해 스폰서/광고 슬롯. 로컬 모드 또는 ADS_ENABLED=false에서는 렌더링하지 않는다. */
export function AdSlot({ placement, className = '' }: { placement: AdPlacement; className?: string }) {
  if (!ADS_ENABLED) return null
  const m = adMeta(placement)
  return (
    <aside className={`ad-slot ad-${placement}${className ? ' ' + className : ''}`} aria-label={t('dm.ad.aria')} data-ad-slot={placement}>
      <div className="ad-inner">
        <div className="ad-head">
          <span className="ad-badge">{m.label}</span>
          <span className="ad-size">{m.size}</span>
        </div>
        <div className="ad-body">
          <div className="ad-copy">
            <strong>{m.title}</strong>
            <span>{m.copy}</span>
          </div>
          <a className="ad-noad" href={GITHUB_RELEASES_URL} target="_blank" rel="noopener noreferrer">
            {t('dm.ad.noAd')}
          </a>
        </div>
      </div>
    </aside>
  )
}

/** 웹 체험판 쿼터 배지(서재·리더 상단). 클릭하면 무료 설치·비교 모달을 연다. limit: 서버 한도(useDemoStatus), 받기 전에는 DEMO_PAPER_LIMIT */
export function DemoQuotaBadge({ used, limit = DEMO_PAPER_LIMIT, onClick }: { used: number; limit?: number; onClick: () => void }) {
  if (!IS_WEB) return null
  const full = used >= limit
  return (
    <button
      type="button"
      className={'demo-pill' + (full ? ' full' : '')}
      onClick={onClick}
      title={t('dm.badge.title')(limit)}
    >
      <IconSpark />
      <span>{t('dm.badge.label')(Math.min(used, limit), limit)}</span>
    </button>
  )
}

/** 서재 사이드바 하단 컴팩트 설치·후원 카드(웹 모드 전용). */
export function DemoSidebarCard({ used, limit = DEMO_PAPER_LIMIT, onMore }: { used: number; limit?: number; onMore: () => void }) {
  if (!IS_WEB) return null
  return (
    <div className="demo-side-card" role="region" aria-label={t('dm.side.aria')}>
      <div className="dsc-top">
        <span className="dsc-tag">{t('dm.side.tag')(Math.min(used, limit), limit)}</span>
        <button type="button" className="dsc-info" onClick={onMore} title={t('dm.side.compareTitle')}>
          {t('dm.side.compare')}
        </button>
      </div>
      <p className="dsc-desc">{t('dm.side.desc')}</p>
      <a className="btn small primary dsc-btn" href={GITHUB_RELEASES_URL} target="_blank" rel="noopener noreferrer">
        <IconGitHub />
        <span>{t('dm.ghInstall')}</span>
      </a>
      {SPONSOR_URL && (
        <a className="btn small ghost dsc-btn dsc-sponsor" href={SPONSOR_URL} target="_blank" rel="noopener noreferrer">
          <IconHeart />
          <span>{SPONSOR_LABEL || t('c.sponsor')}</span>
        </a>
      )}
    </div>
  )
}

/** limit: 서버가 막은 한도·잠금(DemoLimitModal, message에 서버 문구) */
export type LimitReason = 'upload' | 'multichat' | 'info' | 'limit'

/** 웹 체험판 1편 제한 / 여러 논문 대화 클릭 / 서버 한도에 닿았을 때 표시되는 Soft Limit & GitHub 설치 유도 모달. 광고는 넣지 않는다 */
export function LimitModal({
  reason,
  message,
  limit = DEMO_PAPER_LIMIT,
  existingTitle,
  pendingFileName,
  onReplace,
  onOpenSample,
  onClose,
}: {
  reason: LimitReason
  message?: string
  limit?: number
  existingTitle?: string
  pendingFileName?: string
  onReplace?: () => void
  onOpenSample?: () => void
  onClose: () => void
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const heading =
    reason === 'multichat'
      ? t('dm.lm.multichat')
      : reason === 'upload'
        ? t('dm.lm.upload')(limit)
        : reason === 'limit'
          ? t('dm.lm.limit')
          : t('dm.lm.info')

  return (
    <div className="pl-modal-backdrop" role="presentation" onClick={onClose}>
      <div className="pl-modal limit-modal" role="dialog" aria-modal="true" aria-labelledby="limit-modal-title" onClick={(e) => e.stopPropagation()}>
        <div className="pl-modal-head">
          <div className="pl-modal-title-wrap">
            <span className="demo-badge-inline">{t('dm.lm.badge')}</span>
            <h2 id="limit-modal-title">{heading}</h2>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label={t('c.close')} title={t('dm.closeEsc')}>
            <IconClose />
          </button>
        </div>

        {message ? (
          <p className="pl-modal-lead">
            <strong>{message}</strong>
          </p>
        ) : null}
        <p className="pl-modal-lead">{t('dm.lm.lead')(B)}</p>

        <ul className="limit-perks">
          <li>{t('dm.lm.perk1')(B)}</li>
          <li>{t('dm.lm.perk2')(B)}</li>
          <li>{t('dm.lm.perk3')(B, C)}</li>
        </ul>

        <div className="limit-actions">
          <a className="btn primary" href={GITHUB_RELEASES_URL} target="_blank" rel="noopener noreferrer">
            <IconDownload />
            <span>{t('dm.lm.install')}</span>
            <IconExternal />
          </a>
          <a className="btn ghost" href={GITHUB_URL} target="_blank" rel="noopener noreferrer">
            <IconGitHub />
            <span>{t('dm.lm.repo')}</span>
          </a>
          {SPONSOR_URL && (
            <a className="btn ghost sponsor-link" href={SPONSOR_URL} target="_blank" rel="noopener noreferrer">
              <IconHeart />
              <span>{SPONSOR_LABEL || t('c.sponsor')}</span>
            </a>
          )}
        </div>

        {reason === 'upload' && onReplace && existingTitle ? (
          <div className="limit-replace">
            <span>{t('dm.lm.replaceText')((s) => <b key="t">{s}</b>, existingTitle.slice(0, 42) + (existingTitle.length > 42 ? '…' : ''))}</span>
            <button type="button" className="btn small" onClick={onReplace}>
              {pendingFileName ? t('dm.lm.replaceWith')(pendingFileName.slice(0, 24)) : t('dm.lm.replace')}
            </button>
          </div>
        ) : null}

        {(reason === 'info' || reason === 'limit') && onOpenSample ? (
          <div className="limit-replace">
            <span>{t('dm.lm.sampleText')}</span>
            <button type="button" className="btn small" onClick={onOpenSample}>
              <IconSpark /> {t('dm.lm.sample')}
            </button>
          </div>
        ) : null}
      </div>
    </div>
  )
}

const AHA_KEY = 'pl.aha.dismissed.v1'

/** 아하 모멘트(첫 번역 완료·PDF 저장·샘플 탐색) 직후 1회만 노출되는 비침해 설치·후원 제안 카드. */
export function PostAhaBanner({ message, onClose }: { message: string; onClose: () => void }) {
  const [hidden, setHidden] = useState(() => !IS_WEB || pref(AHA_KEY, '') === '1')
  if (hidden) return null
  const dismiss = () => {
    setPref(AHA_KEY, '1')
    setHidden(true)
    onClose()
  }
  return (
    <div className="aha-card" role="status" aria-live="polite">
      <div className="aha-head">
        <span className="aha-tag">
          <IconSpark /> {t('dm.aha.tag')}
        </span>
        <button type="button" className="icon-btn tiny" onClick={dismiss} aria-label={t('c.close')} title={t('c.close')}>
          <IconClose />
        </button>
      </div>
      <p className="aha-msg">{message}</p>
      <div className="aha-actions">
        <a className="btn small primary" href={GITHUB_RELEASES_URL} target="_blank" rel="noopener noreferrer">
          <IconGitHub />
          <span>{t('dm.ghInstall')}</span>
        </a>
        {SPONSOR_URL && (
          <a className="btn small ghost" href={SPONSOR_URL} target="_blank" rel="noopener noreferrer">
            <IconHeart />
            <span>{t('dm.sponsorShort')}</span>
          </a>
        )}
      </div>
    </div>
  )
}
