// 서재의 왼쪽 사이드바: 보기(전체·꼭 읽을 논문·폴더 없음), 폴더 나무와 폴더 끌기, 맨 위(로고)와 맨 아래(대화·가이드·설정)
import { useState, type DragEvent, type ReactNode } from 'react'
import { DemoSidebarCard, type LimitReason } from '../welcome/DemoCta'
import { subtree, visibleRows, type Place, type TreeRow, type View } from './folders'
import { t } from '../i18n'
import {
  IconChat,
  IconClose,
  IconDown,
  IconFeedback,
  IconFolder,
  IconHeart,
  IconHelp,
  IconList,
  IconPlus,
  IconSettings,
  IconSidebar,
  IconStarFilled,
  Mark,
} from '../shared/icons'
import { IS_WEB } from '../release'
import { SponsorLink } from '../shared/SponsorLink'
import { isTouch } from '../shared/touch'
import type { Folder, Paper } from '../shared/types'
import { under, type At } from './menu'
import { NameInput } from '../shared/NameInput'
import type { Tab } from './prefs'

/** 사이드바의 폴더를 끌어 차례를 바꿀 때의 자료 종류 */
const FOLDER_DRAG = 'application/x-paperlens-folder'

export function SideTop({ onOpenLanding, narrow, openDrawer, showSide }: { onOpenLanding?: () => void; narrow: boolean; openDrawer: (on: boolean) => void; showSide: (on: boolean) => void }) {
  return (
    <div className="side-top">
      {onOpenLanding ? (
        <button type="button" className="brand brand-btn" onClick={onOpenLanding} title={t('dm.toLanding')}>
          <Mark className="brand-mark" />
          <span className="brand-name">PaperLens</span>
        </button>
      ) : (
        <div className="brand">
          <Mark className="brand-mark" />
          <span className="brand-name">PaperLens</span>
        </div>
      )}
      <button
        type="button"
        className="icon-btn"
        onClick={() => (narrow ? openDrawer(false) : showSide(false))}
        aria-label={narrow ? t('c.close') : t('lib.side.hide')}
        title={narrow ? t('lib.closeEsc') : t('lib.side.hide')}
      >
        {narrow ? <IconClose /> : <IconSidebar />}
      </button>
    </div>
  )
}

type BottomProps = {
  tab: Tab
  openChats: () => void
  onOpenFeedback: () => void
  onOpenGuide?: () => void
  setDrawer: (on: boolean) => void
  upUsed: number
  upLimit: number
  setLimitModal: (m: { reason: LimitReason }) => void
  onOpenSettings: () => void
}

export function SideBottom({ tab, openChats, onOpenFeedback, onOpenGuide, setDrawer, upUsed, upLimit, setLimitModal, onOpenSettings }: BottomProps) {
  return (
    <div className="side-bottom">
      <button type="button" className={'nav-item' + (tab === 'chats' ? ' on' : '')} aria-current={tab === 'chats' ? 'page' : undefined} onClick={openChats}>
        <IconChat />
        <span className="nm">{t('lib.multiChat')}</span>
        {IS_WEB ? <span className="nav-tag">{t('lib.localTag')}</span> : null}
      </button>
      <button
        type="button"
        className="nav-item"
        onClick={() => {
          setDrawer(false)
          onOpenFeedback()
        }}
      >
        <IconFeedback />
        <span className="nm">{t('lib.feedback')}</span>
      </button>
      {/* 체험판은 아래 카드(DemoSidebarCard)에 있다 */}
      {IS_WEB ? null : (
        <SponsorLink className="nav-item">
          <IconHeart />
          <span className="nm">{t('c.sponsor')}</span>
        </SponsorLink>
      )}
      {onOpenGuide ? (
        <button
          type="button"
          className="nav-item"
          onClick={() => {
            setDrawer(false)
            onOpenGuide()
          }}
          title={t('lib.guideTitle')}
        >
          <IconHelp />
          <span className="nm">{t('lib.guide')}</span>
        </button>
      ) : null}
      <DemoSidebarCard used={upUsed} limit={upLimit} onMore={() => setLimitModal({ reason: 'info' })} />
      <button type="button" className="nav-item" onClick={() => onOpenSettings()}>
        <IconSettings />
        <span className="nm">{t('c.settings')}</span>
      </button>
    </div>
  )
}

type Props = {
  /** 대화 목록에서 돌아와 밀려 들어오는 중 */
  swapIn: boolean
  sideTop: ReactNode
  sideBottom: ReactNode
  papers: Paper[] | null
  /** '폴더 없음'을 보일지 */
  unfiled: boolean
  folders: Folder[]
  tree: TreeRow[]
  counts: Map<number, number>
  folded: Set<number>
  fold: (id: number, on: boolean) => void
  tab: Tab
  view: View
  setFilter: (v: View) => void
  /** 끄는 논문이 위에 와 있는 보기, 논문을 받는 손잡이 */
  dropOn: View | null
  dropInto: (v: View) => object
  openFolderMenu: (f: Folder, at: At) => void
  longPress: (open: (x: number, y: number) => void) => object
  naming: 'new' | number | null
  newIn: number | null
  startNaming: (target: 'new' | number) => void
  saveName: (name: string | null) => void
  placeAt: (id: number, target: number | null, place: Place) => void
}

export function LibrarySidebar(props: Props) {
  const { swapIn, sideTop, sideBottom, papers, unfiled, folders, tree, counts, folded, fold, tab, view } = props
  const { setFilter, dropOn, dropInto, openFolderMenu, longPress, naming, newIn, startNaming, saveName, placeAt } = props
  const [movingFolder, setMovingFolder] = useState<number | null>(null) // 차례를 바꾸거나 다른 폴더에 넣으려고 끄는 폴더
  const [ins, setIns] = useState<{ id: number; place: Place } | null>(null) // 끄는 폴더가 놓일 자리(이 폴더 앞·뒤·안)
  const isOn = (v: View) => tab === 'shelf' && view === v
  /** 사이드바 한 줄: 그림, 이름, 편수. 전체가 아니면 논문 줄을 놓을 수 있다 */
  const navItem = (v: View, icon: ReactNode, name: string, n: number, extra = '', props: object = {}) => (
    <button
      type="button"
      className={'nav-item' + extra + (isOn(v) ? ' on' : '') + (dropOn === v ? ' drop' : '')}
      aria-current={isOn(v) ? 'page' : undefined}
      data-drop={v === 'all' ? undefined : String(v)}
      onClick={() => setFilter(v)}
      {...(v === 'all' ? {} : dropInto(v))}
      {...props}
    >
      {icon}
      <span className="nm">{name}</span>
      <span className="n">{n}</span>
    </button>
  )
  /** 사이드바 폴더: 누르면 보기, 오른쪽 클릭·길게 누르기(손가락은 고른 폴더를 한 번 더 눌러도) 메뉴, 마우스로 끌어 차례 바꾸기·다른 폴더 안에 넣기 */
  const folderItem = (f: Folder) =>
    navItem(f.id, <IconFolder />, f.name, counts.get(f.id) || 0, '', {
      title: t('lib.folderTip')(f.path),
      'aria-haspopup': 'menu',
      draggable: !isTouch(),
      onClick: (e: React.MouseEvent<HTMLElement>) => (isTouch() && isOn(f.id) ? openFolderMenu(f, under(e.currentTarget, 'side-' + f.id)) : setFilter(f.id)),
      onContextMenu: (e: React.MouseEvent<HTMLElement>) => {
        e.preventDefault()
        openFolderMenu(f, e.clientX || e.clientY ? { x: e.clientX, y: e.clientY } : under(e.currentTarget, 'side-' + f.id)) // 키보드 메뉴 키는 (0, 0)
      },
      ...longPress((x, y) => openFolderMenu(f, { x, y })),
      onDragStart: (e: DragEvent) => {
        e.dataTransfer.setData(FOLDER_DRAG, String(f.id))
        e.dataTransfer.effectAllowed = 'move'
        setMovingFolder(f.id)
      },
      onDragEnd: () => {
        setMovingFolder(null)
        setIns(null)
      },
    })
  /** 폴더를 끄는 동안 놓일 자리: 줄의 위 1/4은 앞, 아래 1/4은 뒤, 가운데는 그 폴더 안(펼친 하위 폴더가 있으면 아래도 안).
   *  자기나 자기 하위 폴더 위는 null(놓을 수 없음) */
  const insAt = (e: DragEvent<HTMLElement>, row: TreeRow): { id: number; place: Place } | null => {
    if (movingFolder == null || subtree(folders, movingFolder).has(row.f.id)) return null
    const r = e.currentTarget.getBoundingClientRect()
    const y = (e.clientY - r.top) / r.height
    const open = row.kids > 0 && !folded.has(row.f.id)
    return { id: row.f.id, place: y < 0.25 ? 'before' : y > 0.75 && !open ? 'after' : 'into' }
  }
  const isFolderDrag = (e: DragEvent) => movingFolder != null && Array.from(e.dataTransfer.types || []).includes(FOLDER_DRAG)
  const nameEdit = (initial: string) => (
    <div className="nav-edit">
      <IconFolder />
      <NameInput initial={initial} onDone={saveName} />
    </div>
  )
  return (
    <aside className={'lib-side' + (swapIn ? ' swap-r' : '')} aria-label={t('lib.side.aria')}>
      {sideTop}
      <nav className="side-scroll" aria-label={t('lib.side.views')}>
        <div className="side-group">
          {navItem('all', <IconList />, t('lib.all'), papers?.length || 0)}
          {navItem('star', <IconStarFilled />, t('lib.mustRead'), papers?.filter((p) => p.mustRead).length || 0, ' must')}
          {unfiled ? navItem('none', <IconFolder />, t('lib.noFolder'), papers?.filter((p) => !p.folderIds.length).length || 0, ' nofolder') : null}
        </div>
        {/* 체험판: 폴더는 설치판에서(서버가 폴더 API를 막는다) */}
        <div className="side-group" hidden={IS_WEB}>
          <div className="side-label">
            <span>{t('lib.folders')}</span>
            {folders.length ? (
              <button type="button" className="icon-btn tiny" onClick={() => startNaming('new')} aria-label={t('lib.newFolder')} title={t('lib.newFolder')}>
                <IconPlus />
              </button>
            ) : null}
          </div>
          <ul className="folder-list">
            {visibleRows(tree, folded).flatMap((row) => {
              const f = row.f
              const shut = folded.has(f.id)
              return [
                <li
                  key={f.id}
                  className={'fl-item' + (row.kids ? ' has-kids' : '') + (ins?.id === f.id ? ' ins-' + ins.place : '') + (movingFolder === f.id ? ' lifted' : '')}
                  style={{ '--depth': row.depth } as React.CSSProperties}
                  onDragOver={(e) => {
                    if (!isFolderDrag(e)) return
                    const at = insAt(e, row)
                    if (at) {
                      e.preventDefault()
                      e.dataTransfer.dropEffect = 'move'
                    }
                    if (ins?.id !== at?.id || ins?.place !== at?.place) setIns(at)
                  }}
                  onDrop={(e) => {
                    if (!isFolderDrag(e)) return
                    const at = insAt(e, row)
                    e.preventDefault()
                    setMovingFolder(null)
                    setIns(null)
                    if (at) placeAt(movingFolder!, f.id, at.place)
                  }}
                >
                  {naming === f.id ? nameEdit(f.name) : folderItem(f)}
                  {row.kids && naming !== f.id ? (
                    <button
                      type="button"
                      className={'fl-twist' + (shut ? ' shut' : '')}
                      aria-expanded={!shut}
                      aria-label={t('lib.twistAria')(f.name, shut)}
                      title={t('lib.twistTitle')(row.kids, shut)}
                      onClick={() => fold(f.id, !shut)}
                    >
                      <IconDown />
                    </button>
                  ) : null}
                </li>,
                naming === 'new' && newIn === f.id ? (
                  <li key={'new-' + f.id} className="fl-item" style={{ '--depth': row.depth + 1 } as React.CSSProperties}>
                    {nameEdit('')}
                  </li>
                ) : null,
              ]
            })}
          </ul>
          {naming === 'new' && newIn == null ? (
            nameEdit('')
          ) : (
            <button type="button" className="nav-item add" onClick={() => startNaming('new')}>
              <IconPlus />
              <span className="nm">{t('lib.newFolder')}</span>
            </button>
          )}
          {!folders.length ? <p className="side-hint">{t('lib.side.hint')}</p> : null}
        </div>
      </nav>
      {sideBottom}
    </aside>
  )
}
