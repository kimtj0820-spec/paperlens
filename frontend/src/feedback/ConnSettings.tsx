// 피드백 서버 연결 설정 칸(주소, 베타 코드, 닉네임)
import { t } from '../i18n'
import type { FeedbackConfig } from '../shared/types'
import { C } from './text'

/** 쓰던 값은 FeedbackBoard가 갖고 있다(칸을 닫았다 열어도 남게) */
type Props = {
  cfg: FeedbackConfig | null
  connUrl: string
  setConnUrl: (v: string) => void
  connCode: string
  setConnCode: (v: string) => void
  connAlias: string
  setConnAlias: (v: string) => void
  connMsg: { ok: boolean; text: string } | null
  connBusy: boolean
  saveConn: () => void
}

export function ConnSettings({ cfg, connUrl, setConnUrl, connCode, setConnCode, connAlias, setConnAlias, connMsg, connBusy, saveConn }: Props) {
  return (
    <section className="fb-conn" aria-label={t('fb.conn.aria')}>
      <div className="fb-conn-grid">
        <label className="fb-field">
          <span>{t('fb.conn.url')}</span>
          <input
            type="url"
            placeholder="https://<project-ref>.supabase.co/functions/v1/feedback-api"
            value={connUrl}
            onChange={(e) => setConnUrl(e.target.value)}
          />
        </label>
        <label className="fb-field">
          <span>{t('fb.conn.code')(Boolean(cfg?.hasBetaCode))}</span>
          <input
            type="password"
            placeholder={t('fb.conn.codePh')}
            value={connCode}
            onChange={(e) => setConnCode(e.target.value)}
          />
        </label>
        <label className="fb-field">
          <span>{t('fb.conn.alias')}</span>
          <input
            type="text"
            maxLength={40}
            placeholder={t('fb.conn.aliasPh')}
            value={connAlias}
            onChange={(e) => setConnAlias(e.target.value)}
          />
        </label>
      </div>
      <div className="fb-conn-foot">
        <span className="fb-muted">
          {t('fb.conn.anonId')(cfg?.testerId?.slice(0, 8) || '…', C)}
        </span>
        <div className="fb-conn-acts">
          {connMsg ? <span className={connMsg.ok ? 'fb-msg ok' : 'fb-msg err'}>{connMsg.text}</span> : null}
          <button type="button" className="btn small primary" disabled={connBusy} onClick={saveConn}>
            {connBusy ? t('fb.conn.checking') : t('fb.conn.save')}
          </button>
        </div>
      </div>
    </section>
  )
}
