// 여러 논문 대화의 왼쪽 사이드바: 날짜로 묶은 대화 목록
import type { ReactNode } from 'react'
import { locale, t } from '../i18n'
import { IconBack, IconMore, IconPlus } from '../shared/icons'
import type { Chat } from '../shared/types'

/** 마지막으로 바뀐 때로 묶음: 오늘 / 어제 / 지난 7일 / 지난 30일 / 더 이전(사전 'mc.groups'의 차례) */
function groupOf(t: number) {
  const d = new Date()
  d.setHours(0, 0, 0, 0)
  const day = d.getTime() / 1000
  return t >= day ? 0 : t >= day - 86400 ? 1 : t >= day - 6 * 86400 ? 2 : t >= day - 29 * 86400 ? 3 : 4
}
/** 목록 줄의 날짜: 오늘은 시각, 올해는 '11월 23일', 그 앞은 해까지(화면 언어의 꼴로) */
function dateLabel(t: number) {
  const d = new Date(t * 1000)
  const now = new Date()
  if (d.toDateString() === now.toDateString()) return d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
  return d.toLocaleDateString(locale(), { year: d.getFullYear() === now.getFullYear() ? undefined : 'numeric', month: 'short', day: 'numeric' })
}

type Props = {
  /** 서재 사이드바와 같은 맨 위·맨 아래, '‹ 서재' */
  sideTop: ReactNode
  sideBottom: ReactNode
  /** 휴대폰에서 목록을 볼 때의 진행·오류·알림 줄 */
  status: ReactNode
  onLibrary: () => void
  phone: 'list' | 'chat'
  chats: Chat[] | null
  cid: number | null
  open: (id: number | null) => void
  busy: boolean
  error: string | null
  /** 목록을 다시 읽는다 */
  reread: () => void
  /** 줄의 ⋯ 메뉴를 연 대화(메뉴는 MultiChat이 띄운다) */
  rowMenu: { chat: Chat; el: HTMLElement } | null
  setRowMenu: (m: { chat: Chat; el: HTMLElement } | null) => void
}

export function ChatList(p: Props) {
  const { phone, chats, cid, open, busy, error, rowMenu, setRowMenu } = p
  // 대화 목록의 날짜 묶음 이름은 사전의 'mc.groups'(groupOf가 돌려주는 차례)
  const groupNames = t('mc.groups')
  const groups = groupNames.map(() => [] as Chat[])
  for (const c of [...(chats || [])].sort((a, b) => b.updatedAt - a.updatedAt)) groups[groupOf(c.updatedAt)].push(c)
  return (
    <aside className={'lib-side mc-side' + (phone === 'chat' ? ' ph-off' : '')} aria-label={t('mc.list')}>
      {p.sideTop}
      <div className="mc-side-head">
        <button type="button" className="nav-item mc-lib-back" onClick={p.onLibrary} title={t('mc.backTitle')}>
          <IconBack />
          <span className="nm">{t('c.library')}</span>
        </button>
        <button type="button" className={'nav-item mc-new' + (cid == null ? ' on' : '')} aria-current={cid == null ? 'page' : undefined} onClick={() => open(null)} disabled={busy}>
          <IconPlus />
          <span className="nm">{t('mc.new')}</span>
        </button>
      </div>
      {p.status}
      <nav className="side-scroll mc-side-scroll" aria-label={t('mc.past')}>
        {error ? (
          <p className="side-hint error-text" role="alert">
            {error}
          </p>
        ) : null}
        {chats === null ? (
          error ? (
            <p className="side-hint">
              <button type="button" className="btn small" onClick={p.reread}>
                {t('set.reread')}
              </button>
            </p>
          ) : (
            <p className="side-hint">{t('c.loading')}</p>
          )
        ) : !chats.length ? (
          <p className="side-hint">{t('mc.noChats')}</p>
        ) : null}
        {groups.map((g, gi) =>
          g.length ? (
            <div className="side-group" key={gi}>
              <div className="side-label">
                <span>{groupNames[gi]}</span>
              </div>
              <ul className="folder-list">
                {g.map((c) => {
                  const on = c.id === cid
                  const off = busy && !on
                  return (
                    <li key={c.id} className="mc-ci">
                      <button
                        type="button"
                        className={'nav-item mc-ci-open' + (on ? ' on' : '')}
                        aria-current={on ? 'page' : undefined}
                        onClick={() => open(c.id)}
                        disabled={off}
                        title={off ? t('mc.busyTitle') : c.title}
                      >
                        <span className="mc-ci-txt">
                          <span className="nm">{c.title}</span>
                          <span className="mc-ci-sub">
                            {t('mc.ciSub')(c.papers.filter((x) => !x.removed).length, c.questions, dateLabel(c.updatedAt))}
                          </span>
                        </span>
                        {on && busy ? <span className="spinner mc-ci-spin" title={t('mc.writing')} /> : null}
                      </button>
                      <button
                        type="button"
                        className="icon-btn tiny mc-ci-more"
                        aria-haspopup="menu"
                        aria-expanded={rowMenu?.chat.id === c.id}
                        aria-label={t('mc.rowMenuAria')(c.title)}
                        title={t('mc.rowMenuTitle')}
                        disabled={off}
                        onClick={(e) => setRowMenu(rowMenu?.chat.id === c.id ? null : { chat: c, el: e.currentTarget })}
                      >
                        <IconMore />
                      </button>
                    </li>
                  )
                })}
              </ul>
            </div>
          ) : null,
        )}
      </nav>
      {p.sideBottom}
    </aside>
  )
}
