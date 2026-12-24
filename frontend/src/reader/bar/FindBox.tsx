// 아래 막대의 원문 검색 칸
import { t } from '../../i18n'
import { IconClose, IconDown, IconSearch, IconUp } from '../../shared/icons'

export function FindBox({ findRef, findQ, setFindQ, findStatus, clearFind, runFind, closeFind }: {
  findRef: React.RefObject<HTMLInputElement | null>
  findQ: string
  setFindQ: (q: string) => void
  findStatus: { current: number; total: number; state: string } | null
  clearFind: () => void
  runFind: (previous?: boolean) => void
  closeFind: () => void
}) {
  return (
  <div className="dock-find group find open">
    <IconSearch className="find-icon" />
    <input
      ref={findRef}
      value={findQ}
      placeholder={t('rd.findCtrlF')}
      aria-label={t('rd.find')}
      onChange={(e) => {
        setFindQ(e.target.value)
        if (!e.target.value) clearFind()
      }}
      onKeyDown={(e) => {
        if (e.key === 'Enter') runFind(e.shiftKey)
        if (e.key === 'Escape') {
          e.stopPropagation()
          closeFind()
        }
      }}
    />
    {findStatus && findQ ? <span className="find-count">{findStatus.state === 'notfound' ? t('c.none') : `${findStatus.current}/${findStatus.total}`}</span> : null}
    <button className="dock-icon" onClick={() => runFind(true)} disabled={!findQ.trim()} aria-label={t('rd.findPrev')} title={t('rd.findPrev') + ' (Shift+Enter)'}>
      <IconUp />
    </button>
    <button className="dock-icon" onClick={() => runFind(false)} disabled={!findQ.trim()} aria-label={t('rd.findNext')} title={t('rd.findNext') + ' (Enter)'}>
      <IconDown />
    </button>
    <button className="dock-icon" onClick={closeFind} aria-label={t('rd.findClose')} title={t('rd.findClose') + ' (Esc)'}>
      <IconClose />
    </button>
  </div>
  )
}
