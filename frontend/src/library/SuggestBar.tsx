// 논문 줄 아래의 폴더 제안
import { t } from '../i18n'
import { IconFolder } from '../shared/icons'
import type { Folder } from '../shared/types'

/** 폴더 제안: 묻는 중이거나, 고른 폴더(맞는 폴더가 없으면 null)와 이유, 또는 오류 */
export type Suggestion = { loading: boolean; folder?: number | null; reason?: string; error?: string }

/** 논문 줄 아래의 'PaperLens 제안' 결과: 추천 폴더와 이유, '이 폴더에 넣기'(다른 폴더에서는 빼지 않는다) */
export function SuggestBar({ s, have, folders, onMove, onRetry, onClose }: { s: Suggestion; have: number[]; folders: Folder[]; onMove: (fid: number) => void; onRetry: () => void; onClose: () => void }) {
  const f = folders.find((x) => x.id === s.folder)
  const close = (
    <button className="btn small ghost" onClick={onClose}>
      {t('c.close')}
    </button>
  )
  if (s.loading)
    return (
      <div className="folder-suggest" role="status">
        <span className="spinner" /> {t('lib.sg.loading')}
      </div>
    )
  if (s.error)
    return (
      <div className="folder-suggest error" role="status">
        <span className="suggest-text">{s.error}</span>
        <button className="btn small ghost" onClick={onRetry}>
          {t('lib.sg.retry')}
        </button>
        {close}
      </div>
    )
  return (
    <div className="folder-suggest" role="status">
      <span className="suggest-text">
        <span className="suggest-label">{t('lib.sg.label')}</span>
        {!f ? (
          <b>{t('lib.sg.none')}</b>
        ) : have.includes(f.id) ? (
          <b>{t('lib.sg.already')(f.path)}</b>
        ) : (
          <b className="suggest-folder">
            <IconFolder /> {f.path}
          </b>
        )}
        {s.reason ? <span className="suggest-reason">{s.reason}</span> : null}
      </span>
      {f && !have.includes(f.id) ? (
        <button className="btn small primary" onClick={() => onMove(f.id)}>
          {t('lib.sg.move')}
        </button>
      ) : null}
      {close}
    </div>
  )
}
