// 논문 한 줄의 안쪽: 고르기 칸, 제목·저자·방법, 폴더·읽음·별 단추. 줄의 틀(끌기·오른쪽 클릭·폴더 제안)은 Library의 row
import type { ReactNode } from 'react'
import { t } from '../i18n'
import { IconDown, IconFolder, IconStar, IconStarFilled } from '../shared/icons'
import { IS_WEB } from '../release'
import type { Folder, Paper } from '../shared/types'
import { READ_ICON, readName } from './labels'
import type { Menu } from './menu'
import { NameInput } from '../shared/NameInput'

/** 찾은 낱말에 형광펜(대소문자 무시).
 *  shortcut: 검색이 무시하는 줄표·마침표·합자 차이로 맞은 곳은 칠하지 못한다, 그런 낱말을 칠해 달라고 하면 search.ts의 norm과 같은 자리 맞추기로 */
function hl(text: string, words: string[]): ReactNode {
  if (!words.length || !text) return text
  const re = new RegExp(`(${words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`, 'gi')
  return text.split(re).map((s, i) => (i % 2 ? <mark key={i} className="hl">{s}</mark> : s))
}

type Props = {
  p: Paper
  folders: Folder[]
  /** 보는 폴더, 그 폴더와 하위 폴더 */
  viewFolder?: Folder
  viewSub: Set<number> | null
  /** 찾는 낱말, 논문마다 맞은 곳 */
  words: string[]
  hitsOf: Map<string, [string, string][]>
  sel: boolean
  selecting: boolean
  pick: (id: string, range: boolean) => void
  onOpen: (id: string) => void
  /** 제목을 고치는 논문 */
  retitle: string | null
  saveTitle: (p: Paper, title: string | null) => void
  menu: Menu | null
  toggleMenu: (key: string, open: () => void) => void
  openFolderPick: (p: Paper, el: HTMLElement) => void
  openReadPick: (ps: Paper[], el: HTMLElement, key: string) => void
  star: (ps: Paper[], on: boolean) => void
}

export function PaperRow({ p, folders, viewFolder, viewSub, words, hitsOf, sel, selecting, pick, onOpen, retitle, saveTitle, menu, toggleMenu, openFolderPick, openReadPick, star }: Props) {
  // Vision 모드 작업은 그 안에서 분석 작업도 돌리므로 먼저 보인다
  const running = p.jobs?.filter((j) => j.status === 'running')
  const job = running?.find((j) => j.kind === 'vision') || running?.[0]
  const rs = p.readState || 'unread'
  const ReadIcon = READ_ICON[rs]
  // 폴더는 폴더 차례로, 보고 있는 폴더가 맨 앞, 그다음 그 하위 폴더. 그 폴더에만 든 논문은 이름을 숨긴다(줄마다 같은 이름이 되풀이되지 않게)
  const fl = folders.filter((f) => p.folderIds.includes(f.id))
  const rank = (f: Folder) => (f === viewFolder ? 0 : viewSub?.has(f.id) ? 1 : 2)
  const shown = fl.slice().sort((a, b) => rank(a) - rank(b))
  const names = shown.map((f) => f.name) // 이름은 마지막 폴더 이름만, 마우스를 올리면 '부모 / 자식'
  const paths = shown.map((f) => f.path)
  const quiet = !fl.length || (fl.length === 1 && fl[0] === viewFolder)
  const byline = (cls: string, hidden?: boolean) =>
    p.authors || p.year ? (
      <span className={cls} title={[p.authors, p.year].filter(Boolean).join(' · ')} aria-hidden={hidden} onClick={hidden ? (e) => (selecting ? pick(p.id, e.shiftKey) : onOpen(p.id)) : undefined}>
        {p.authors ? <span className="authors">{hl(p.authors, words)}</span> : null}
        {p.year ? <span className="year">{hl(p.year, words)}</span> : null}
      </span>
    ) : null
  // 검색어가 제목·저자·연도 밖(학술지·방법·키워드)에서 맞았으면 칩 대신 어디서 맞았는지(칸 이름은 search.ts가 화면 언어로 준다)
  const hits = (hitsOf.get(p.id) || []).filter(([k]) => k !== t('sr.authors') && k !== t('sr.year')).slice(0, 2)
  const kws = (p.topKeywords ?? (p.keywords || []).filter((k) => k.toLowerCase() !== p.method?.toLowerCase())).slice(0, 2)
  return (
    <>
      <span className="row-check">
        <input type="checkbox" className="paper-check" checked={sel} readOnly onClick={(e) => pick(p.id, e.shiftKey)} aria-label={t('lib.pickAria')(p.title)} title={t('lib.pickTitle')} />
      </span>
      {retitle === p.id ? (
        <div className="paper-open editing">
          <NameInput initial={p.title} label={t('lib.paperTitle')} max={300} className="paper-title-input" onDone={(t) => saveTitle(p, t)} />
          <span className="edit-hint">{t('lib.editHint')}</span>
        </div>
      ) : (
        <button type="button" className="paper-open" onClick={(e) => (selecting ? pick(p.id, e.shiftKey) : onOpen(p.id))}>
          <span className="paper-title" title={p.title}>
            {hl(p.title, words)}
          </span>
          <span className="l2">
            {job?.kind === 'vision' ? (
              <span className="paper-work">
                <span className="spinner" />
                {job.message || t('lib.visionRunning')}
              </span>
            ) : p.status === 'analyzing' ? (
              <span className="paper-work">
                <span className="spinner" />
                {job?.message || t('lib.analyzing')}
              </span>
            ) : p.status === 'error' ? (
              <span className="paper-work error" title={p.error || ''}>
                {t('lib.analyzeFailed')}
              </span>
            ) : job?.kind === 'summary' ? (
              <span className="paper-work">
                <span className="spinner" />
                {t('lib.summarizing')}
              </span>
            ) : p.vision === 'ask' ? (
              <span className="paper-work error">{t('lib.visionAsk')}</span>
            ) : null}
            {byline('paper-byline')}
            {hits.length ? (
              <span className="paper-hits" title={hits.map(([k, v]) => `${k}: ${v}`).join('\n')}>
                {hits.map(([k, v]) => (
                  <span key={k + v}>
                    <b>{k}</b> {hl(v, words)}
                  </span>
                ))}
              </span>
            ) : p.method || kws.length ? (
              <span className="l2-tags" title={p.keywords?.length ? t('lib.kwTitle')(p.keywordsFrom === 'summary', p.keywords.join(', ')) : undefined}>
                {p.method ? (
                  <span className="keyword method" title={t('lib.methodTitle')(p.method)}>
                    {p.method}
                  </span>
                ) : null}
                {kws.map((k) => (
                  <span key={k} className="keyword">
                    {k}
                  </span>
                ))}
              </span>
            ) : null}
          </span>
        </button>
      )}
      <div className="r-meta">
        {/* 좁은 화면: 저자·연도를 폴더·읽음·별과 같은 줄에(넓은 화면에서는 숨김) */}
        {byline('m-byline paper-byline', true)}
        <button
          type="button"
          hidden={IS_WEB}
          className={'r-folder' + (quiet ? ' quiet' : '')}
          aria-haspopup="menu"
          aria-expanded={menu?.key === 'fold-' + p.id}
          aria-label={t('lib.folderAria')(paths.join(', ') || t('c.none'))}
          title={paths.length ? t('lib.folderBtnTitle')(paths.join(', ')) : t('lib.addToFolder')}
          onClick={(e) => {
            const el = e.currentTarget
            toggleMenu('fold-' + p.id, () => openFolderPick(p, el))
          }}
        >
          <IconFolder />
          <span className="nm">{names[0] || t('lib.addToFolder')}</span>
          {names.length > 1 ? <span className="plus">+{names.length - 1}</span> : null}
          <span className="chev">
            <IconDown />
          </span>
        </button>
        <button
          type="button"
          className={'r-read ' + rs}
          aria-haspopup="menu"
          aria-expanded={menu?.key === 'read-' + p.id}
          aria-label={t('lib.readAria')(readName(rs))}
          title={t('lib.readTitle')(readName(rs))}
          onClick={(e) => {
            const el = e.currentTarget
            toggleMenu('read-' + p.id, () => openReadPick([p], el, 'read-' + p.id))
          }}
        >
          <ReadIcon />
          <span className="chev">
            <IconDown />
          </span>
        </button>
        <button
          type="button"
          className={'r-star' + (p.mustRead ? ' on' : '')}
          aria-pressed={p.mustRead}
          aria-label={t('lib.mustRead')}
          title={p.mustRead ? t('lib.unstar') : t('lib.markStar')}
          onClick={() => star([p], !p.mustRead)}
        >
          {p.mustRead ? <IconStarFilled /> : <IconStar />}
        </button>
      </div>
    </>
  )
}
