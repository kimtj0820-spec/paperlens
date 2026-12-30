// 여러 편 고르기의 아래 막대: 고른 수, 모두 고르기, 요약·번역, 폴더·읽음·내보내기·지우기
import type { ReactNode } from 'react'
import { t } from '../i18n'
import { IconBookOpen, IconClose, IconExport, IconFolder, IconSpark } from '../shared/icons'
import type { Paper } from '../shared/types'
import { rich } from './labels'
import { under, type At, type Menu, type MenuItem } from './menu'

type Props = {
  /** 지금 보이는 논문, 고른 것, 보이는 것 가운데 고른 것 */
  rest: Paper[]
  picked: Set<string>
  chosen: Paper[]
  pickAllShown: () => void
  clearPicks: () => void
  /** 고른 논문의 요약과 전체 번역(없으면 단추가 없다: 웹 체험판). batchRunning: 다른 묶음이 도는 중이라 못 누른다 */
  summarizeTranslate?: (ps: Paper[]) => void
  batchRunning: boolean
  menu: Menu | null
  toggleMenu: (key: string, open: () => void) => void
  openMenu: (at: At, label: string, items: MenuItem[], head?: string) => void
  openBulkFolders: (el: HTMLElement) => void
  openReadPick: (ps: Paper[], el: HTMLElement, key: string) => void
  exportItems: (ps: Paper[], done?: () => void) => MenuItem[]
  remove: (ps: Paper[]) => void
}

export function BulkBar({ rest, picked, chosen, pickAllShown, clearPicks, summarizeTranslate, batchRunning, menu, toggleMenu, openMenu, openBulkFolders, openReadPick, exportItems, remove }: Props) {
  const allShown = rest.length > 0 && rest.every((p) => picked.has(p.id))
  /** 아래 막대의 메뉴 단추 */
  const bulkBtn = (key: string, icon: ReactNode, name: string, open: (el: HTMLElement) => void) => (
    <button
      type="button"
      className="btn small"
      disabled={!chosen.length}
      aria-haspopup="menu"
      aria-expanded={menu?.key === key}
      title={name}
      onClick={(e) => {
        const el = e.currentTarget
        toggleMenu(key, () => open(el))
      }}
    >
      {icon}
      <span className="b-lbl">{name}</span>
    </button>
  )
  return (
    <div className="bulk-bar" role="region" aria-label={t('lib.bulk.aria')}>
      <span className="bulk-count">
        {chosen.length ? rich(t('lib.pickedN')(chosen.length)) : t('lib.bulk.none')}
      </span>
      <button type="button" className="btn small ghost" onClick={pickAllShown} disabled={!rest.length}>
        {allShown ? t('lib.bulk.unpickShown') : t('lib.bulk.pickShown')(rest.length)}
      </button>
      <span className="bulk-sep" aria-hidden="true" />
      <span className="bulk-acts">
        {summarizeTranslate ? (
          <button
            type="button"
            className="btn small primary bulk-ai"
            disabled={!chosen.length || batchRunning}
            onClick={() => summarizeTranslate(chosen)}
            title={batchRunning ? t('lib.bulk.aiBusy') : t('lib.auto.go')}
          >
            <IconSpark />
            <span className="b-lbl">{t('lib.bulk.ai')}</span>
          </button>
        ) : null}
        {bulkBtn('bulk-folder', <IconFolder />, t('lib.addToFolder'), openBulkFolders)}
        {bulkBtn('bulk-read', <IconBookOpen />, t('lib.readState'), (el) => openReadPick(chosen, el, 'bulk-read'))}
        {bulkBtn('bulk-export', <IconExport />, t('lib.export'), (el) => openMenu(under(el, 'bulk-export'), t('lib.export'), exportItems(chosen, clearPicks), t('lib.bulk.exportHead')(chosen.length)))}
        <button type="button" className="btn small danger" disabled={!chosen.length} onClick={() => remove(chosen)} title={t('lib.delete')}>
          <IconClose />
          <span className="b-lbl">{t('lib.delete')}</span>
        </button>
      </span>
      <button type="button" className="icon-btn bulk-close" onClick={clearPicks} aria-label={t('lib.bulk.end')} title={t('lib.bulk.endEsc')}>
        <IconClose />
      </button>
    </div>
  )
}
