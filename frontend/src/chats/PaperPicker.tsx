// 논문 고르기 목록(찾기, 폴더로 거르기)
import { useState } from 'react'
import { folderCounts, folderTree, inView } from '../library/folders'
import { t } from '../i18n'
import { IconDown, IconFolder, IconSearch } from '../shared/icons'
import { matchPaper, searchWords } from '../library/search'
import type { Folder, Paper } from '../shared/types'
import type { Filter } from './common'
import { PopMenu } from './PopMenu'

/** 논문 고르기(새 대화의 '논문 골라서', 대화의 '논문 더하기'): 서재 줄처럼 두 줄. 제목·저자·학술지·방법·키워드로 찾고(서재 검색과 같음) 폴더로 거른다.
 *  고른 차례를 지킨다(대화의 논문 번호가 그 차례) */
export function PaperPicker({
  papers,
  folders,
  picked,
  onPick,
  filter,
  onFilter,
  exclude,
}: {
  papers: Paper[]
  folders: Folder[]
  picked: string[]
  onPick: (ids: string[]) => void
  filter: Filter
  onFilter: (f: Filter) => void
  exclude?: Set<string>
}) {
  const [q, setQ] = useState('')
  const [menu, setMenu] = useState<HTMLElement | null>(null)
  const words = searchWords(q)
  const pool = papers.filter((p) => !exclude?.has(p.id) && p.status !== 'error')
  const shown = pool.filter((p) => inView(p, filter, folders) && (!words.length || matchPaper(p, words)))
  const all = shown.length > 0 && shown.every((p) => picked.includes(p.id))
  const toggle = (id: string) => onPick(picked.includes(id) ? picked.filter((x) => x !== id) : [...picked, id])
  const fname = new Map(folders.map((f) => [f.id, f.name]))
  const counts = folderCounts(pool, folders)
  const unfiled = pool.filter((p) => !p.folderIds.length).length
  const label = filter === 'all' ? t('mc.allFolders') : filter === 'none' ? t('lib.noFolder') : fname.get(filter) || t('mc.allFolders')
  return (
    <>
      <div className="mc-pk-tools">
        <label className="mc-pk-search">
          <IconSearch className="mc-pk-search-ic" />
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('mc.pk.ph')} aria-label={t('mc.pk.aria')} autoComplete="off" spellCheck={false} />
        </label>
        <button
          type="button"
          className={'btn small mc-pk-filter' + (filter === 'all' ? '' : ' on')}
          aria-haspopup="menu"
          aria-expanded={!!menu}
          title={t('mc.pk.filter')}
          onClick={(e) => setMenu(menu ? null : e.currentTarget)}
        >
          <IconFolder />
          <span>{label}</span>
          <IconDown className="chev" />
        </button>
        <button
          type="button"
          className="btn small ghost"
          disabled={!shown.length}
          onClick={() => onPick(all ? picked.filter((id) => !shown.some((p) => p.id === id)) : [...picked, ...shown.map((p) => p.id).filter((id) => !picked.includes(id))])}
        >
          {all ? t('mc.pk.none') : t('mc.pk.all')}
        </button>
      </div>
      <ul className="mc-pk-list" aria-label={t('mc.pk.list')}>
        {shown.map((p) => {
          const on = picked.includes(p.id)
          const fn = p.folderIds.map((id) => fname.get(id)).filter(Boolean)
          return (
            <li key={p.id}>
              <label className={'mc-pk-row' + (on ? ' on' : '')}>
                <input type="checkbox" checked={on} onChange={() => toggle(p.id)} />
                <span className="mc-pk-txt">
                  <span className="mc-pk-title" title={p.title}>
                    {p.title}
                  </span>
                  <span className="mc-pk-sub">
                    {p.authors ? <span className="mc-pk-who">{p.authors}</span> : null}
                    {p.year ? <span>{p.year}</span> : null}
                    {fn.length ? (
                      <span className="mc-pk-folder">
                        <IconFolder />
                        <span className="mc-pk-fn">{fn.join(', ')}</span>
                      </span>
                    ) : null}
                    {p.status === 'analyzing' ? (
                      <span className="mc-warn">{t('lib.analyzing')}</span>
                    ) : !p.hasSummary ? (
                      <span className="mc-warn" title={t('mc.noSumTip')}>
                        {t('mc.noSum')}
                      </span>
                    ) : null}
                  </span>
                </span>
              </label>
            </li>
          )
        })}
        {!shown.length ? <li className="mc-pk-none">{t('mc.pk.empty')}</li> : null}
      </ul>
      {menu ? (
        <PopMenu
          anchor={menu}
          left
          label={t('mc.pk.filter')}
          onClose={() => setMenu(null)}
          items={[
            { label: t('mc.allFolders'), hint: t('c.papers')(pool.length), on: filter === 'all', run: () => onFilter('all') },
            ...folderTree(folders).map((r) => ({ label: r.f.name, icon: <IconFolder />, depth: r.depth, hint: t('c.papers')(counts.get(r.f.id) || 0), on: filter === r.f.id, run: () => onFilter(r.f.id) })),
            ...(unfiled ? [{ label: t('lib.noFolder'), hint: t('c.papers')(unfiled), on: filter === 'none', run: () => onFilter('none') }] : []),
          ]}
        />
      ) : null}
    </>
  )
}
