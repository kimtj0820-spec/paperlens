// 게시판의 몸통: 쓰는 칸, 거르기, 한 줄 목록과 펼친 글. 앱 창(FeedbackDock)과 웹 페이지(FeedbackPage)가 함께 쓴다
import { useCallback, useEffect, useRef, useState } from 'react'
import { t } from '../i18n'
import { get, send } from '../shared/api'
import { IconAlert, IconFeedback, IconSearch } from '../shared/icons'
import type { FeedbackAutoMeta, FeedbackCategory, FeedbackConfig, FeedbackPost, FeedbackStatus } from '../shared/types'
import { Composer, Extra } from './Composer'
import { getDraft, loadContext, setDraft, useDraft } from './draft'
import { CATEGORIES, STATUSES, errorText, similarPosts } from './feedback'
import { PostRow, PostView, StatusBadge, Vote, type Detail } from './PostView'

type Tab = 'all' | 'mine' | FeedbackCategory
type Listed = { posts: FeedbackPost[]; total: number }
const PAGE = 30

type Props = {
  app: boolean
  /** 관리자 키로 보는 중(웹에서만) */
  admin: boolean
  openId: string | null
  onOpen: (id: string | null) => void
  /** 펼친 글(앱 창의 머리줄이 비공개 글인지 본다) */
  onDetail?: (p: FeedbackPost | null) => void
}

export function Board({ app, admin, openId, onOpen, onDetail }: Props) {
  const d = useDraft()
  const [tab, setTab] = useState<Tab>('all')
  const [status, setStatus] = useState<'' | FeedbackStatus>('')
  const [sort, setSort] = useState<'latest' | 'upvotes'>('latest')
  const [query, setQuery] = useState('')
  const [again, setAgain] = useState(0)
  const [list, setList] = useState<Listed | null>(null)
  const [listErr, setListErr] = useState('')
  const [loading, setLoading] = useState(true)
  const [detail, setDetail] = useState<Detail | null>(null)
  const [detailErr, setDetailErr] = useState('')
  const [voteErr, setVoteErr] = useState('')
  const [pool, setPool] = useState<FeedbackPost[]>([]) // 비슷한 글을 찾을 글들
  const [meta, setMeta] = useState<FeedbackAutoMeta | null>(null)
  const asked = useRef(0) // 늦게 온 옛 목록은 버린다
  const voting = useRef(new Set<string>())

  // 목록. 찾는 말은 다 칠 때까지 기다린다
  const load = useCallback(
    async (offset: number) => {
      const n = ++asked.current
      setLoading(true)
      setListErr('')
      const qs = new URLSearchParams({ sort, limit: String(PAGE), offset: String(offset) })
      if (tab === 'mine') qs.set('mine', '1')
      else if (tab !== 'all') qs.set('category', tab)
      if (status) qs.set('status', status)
      if (query.trim()) qs.set('q', query.trim())
      try {
        const r = await get<Listed>(`/api/feedback/posts?${qs}`)
        if (n !== asked.current) return
        // 이어 받는 사이 새 글이 올라오면 한 칸씩 밀려 겹친다: 번호로 거른다
        setList((old) => (offset && old ? { total: r.total, posts: [...old.posts, ...r.posts.filter((p) => !old.posts.some((o) => o.id === p.id))] } : r))
      } catch (e) {
        if (n !== asked.current) return
        setListErr(errorText(e))
        if (!offset) setList(null)
      }
      setLoading(false)
    },
    [tab, status, sort, query, admin],
  )
  const typed = useRef('')
  useEffect(() => {
    const wait = query !== typed.current ? 300 : 0
    typed.current = query
    const timer = window.setTimeout(() => void load(0), wait)
    return () => window.clearTimeout(timer)
  }, [load, again, query])

  // 함께 갈 정보. 웹의 config에는 앱 버전뿐이고 context 길은 없다
  useEffect(() => {
    if (app) void loadContext().then(setMeta, () => {})
  }, [app, d.paperId, d.segId, d.viewMode])
  useEffect(() => {
    get<FeedbackConfig>('/api/feedback/config').then(
      (c) => {
        if (!app) setMeta(c.context)
        else if (getDraft().alias === null && c.alias) setDraft({ alias: c.alias })
      },
      () => {},
    )
  }, [app])

  // 비슷한 글: 제목을 쓰기 시작할 때 한 번만 받아 두고 이 화면에서 견준다(글자마다 묻지 않는다)
  // shortcut: 새 글 50개와 공감 많은 글 50개만 본다, 글이 수백 개가 되면 서버에 낱말 찾기를 만든다
  const writing = !d.posted && d.title.trim().length > 1
  useEffect(() => {
    if (!writing) return
    Promise.all(['latest', 'upvotes'].map((s) => get<Listed>(`/api/feedback/posts?sort=${s}&limit=50`))).then(
      (rs) => setPool([...new Map(rs.flatMap((r) => r.posts).map((p) => [p.id, p])).values()]),
      () => {}, // 못 받으면 비슷한 글만 안 보인다. 쓰는 데는 지장이 없다
    )
  }, [writing])

  const put = (p: FeedbackPost) => {
    const swap = (ps: FeedbackPost[]) => ps.map((o) => (o.id === p.id ? p : o))
    setList((l) => l && { ...l, posts: swap(l.posts) })
    setPool(swap)
    setDetail((x) => (x?.post.id === p.id ? { ...x, post: p } : x))
  }
  // 펼친 글
  useEffect(() => {
    setDetailErr('')
    setDetail((x) => (x?.post.id === openId ? x : null))
    if (!openId) return
    let gone = false
    get<Detail>(`/api/feedback/posts/${openId}`).then(
      (r) => {
        if (gone) return
        setDetail(r)
        put(r.post) // 목록을 받은 뒤에 바뀐 상태·공감 수를 줄에도
      },
      (e) => gone || setDetailErr(errorText(e)),
    )
    return () => {
      gone = true
    }
  }, [openId, admin, again])
  const shown = detail?.post.id === openId ? detail : null
  useEffect(() => onDetail?.(shown?.post ?? null), [shown?.post.id])
  useEffect(() => {
    if (shown) document.querySelector('.fb-item.open')?.scrollIntoView({ block: 'nearest' })
  }, [shown?.post.id])

  const vote = async (p: FeedbackPost) => {
    if (voting.current.has(p.id)) return
    voting.current.add(p.id)
    setVoteErr('')
    try {
      put({ ...p, ...(await send<{ voted: boolean; upvote_count: number }>('POST', `/api/feedback/posts/${p.id}/vote`)) })
    } catch (e) {
      setVoteErr(errorText(e))
    }
    voting.current.delete(p.id)
  }
  const everything = () => {
    setTab('all')
    setStatus('')
    setQuery('')
  }
  const refresh = () => setAgain((n) => n + 1)

  const alike = writing ? similarPosts(d.title, pool) : []
  const similar = alike.length ? (
    <div className="fb-sim">
      <p>
        <b>{t('fb.similar')}</b> {t(alike.some((p) => p.voted) ? 'fb.similarVoted' : 'fb.similarHint')}
      </p>
      {alike.map((p) => (
        <div key={p.id} className="fb-sim-row">
          <button type="button" className="fb-t" onClick={() => (everything(), onOpen(p.id)) /* 거른 목록에 없는 글일 수 있다 */}>
            {p.title}
          </button>
          <StatusBadge s={p.status} />
          <Vote p={p} onVote={vote} />
        </div>
      ))}
    </div>
  ) : null

  // 주소로 바로 열었거나 비슷한 글에서 연 글이 지금 목록에 없으면 맨 위에 보인다
  const posts = list?.posts ?? []
  const filtered = tab !== 'all' || status || query.trim()
  const rows = shown && !filtered && !posts.some((p) => p.id === shown.post.id) ? [shown.post, ...posts] : posts
  const catNames = t('fb.cats')
  return (
    <>
      {d.posted ? (
        <Extra
          app={app}
          onDone={(p) => {
            put(p)
            onOpen(p.id)
            refresh()
          }}
        />
      ) : (
        <Composer
          app={app}
          similar={similar}
          meta={meta}
          onPosted={(p) => {
            everything()
            setSort('latest')
            onOpen(null)
            setList((l) => ({ total: (l?.total ?? 0) + 1, posts: [p, ...(l?.posts ?? [])] }))
            refresh()
          }}
          onFailed={refresh /* 답이 늦었을 뿐 올라갔을 수도 있다 */}
        />
      )}
      <div className="fb-bar">
        {app ? (
          <select value={tab} aria-label={t('fb.tabsAria')} onChange={(e) => setTab(e.target.value as Tab)}>
            <option value="all">{t('fb.allPosts')}</option>
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {catNames[c]}
              </option>
            ))}
            <option value="mine">{t('fb.mine')}</option>
          </select>
        ) : (
          <>
            <div className="fb-tabs" role="group" aria-label={t('fb.tabsAria')}>
              {(['all', ...CATEGORIES, 'mine'] as Tab[]).map((c) => (
                <button key={c} type="button" aria-pressed={tab === c} onClick={() => setTab(c)}>
                  {c === 'all' ? t('fb.all') : c === 'mine' ? t('fb.mine') : catNames[c]}
                </button>
              ))}
            </div>
            <label className="fb-search">
              <IconSearch />
              <input type="search" maxLength={80} value={query} placeholder={t('fb.searchPh')} aria-label={t('fb.searchPh')} onChange={(e) => setQuery(e.target.value)} />
            </label>
            <select value={status} aria-label={t('fb.statusAria')} onChange={(e) => setStatus(e.target.value as '' | FeedbackStatus)}>
              <option value="">{t('fb.allStatus')}</option>
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {t('fb.status')[s]}
                </option>
              ))}
            </select>
          </>
        )}
        <select value={sort} aria-label={t('fb.sortAria')} onChange={(e) => setSort(e.target.value as 'latest' | 'upvotes')}>
          <option value="latest">{t('fb.sort.latest')}</option>
          <option value="upvotes">{t('fb.sort.upvotes')}</option>
        </select>
      </div>
      {voteErr ? (
        <div className="fb-err fb-strip" role="alert">
          <IconAlert />
          <span>{voteErr}</span>
        </div>
      ) : null}
      {detailErr ? (
        <div className="fb-err fb-strip" role="alert">
          <IconAlert />
          <span>{detailErr}</span>
          <button type="button" className="btn small" onClick={() => onOpen(null)}>
            {t('fb.closePost')}
          </button>
        </div>
      ) : null}
      <div className="fb-list" aria-busy={loading}>
        {rows.map((p) => {
          const open = p.id === openId
          return (
            <article key={p.id} className={'fb-item' + (open ? ' open' : '')}>
              <PostRow p={p} open={open} fresh={d.posted?.id === p.id} onOpen={() => onOpen(open ? null : p.id)} onVote={vote} />
              {open && shown ? (
                <PostView
                  d={shown}
                  app={app}
                  admin={admin}
                  onChange={(x) => {
                    setDetail(x)
                    put(x.post)
                  }}
                  onDeleted={() => {
                    onOpen(null)
                    if (d.posted?.id === p.id) setDraft({ posted: null })
                    setList((l) => l && { total: l.total - 1, posts: l.posts.filter((o) => o.id !== p.id) })
                    setPool((ps) => ps.filter((o) => o.id !== p.id))
                  }}
                />
              ) : open && !detailErr ? (
                <p className="fb-wait">
                  <span className="spinner" /> {t('fb.loading')}
                </p>
              ) : null}
            </article>
          )
        })}
        {listErr ? (
          <div className="fb-none" role="alert">
            <IconAlert />
            <p>
              <b>{t('fb.listErr')}</b>
              <br />
              {listErr}
            </p>
            <button type="button" className="btn small" onClick={refresh}>
              {t('fb.reload')}
            </button>
          </div>
        ) : !list ? (
          <p className="fb-wait">
            <span className="spinner" /> {t('fb.loading')}
          </p>
        ) : !rows.length ? (
          <div className="fb-none">
            {filtered ? null : <IconFeedback />}
            <p>{filtered ? t(tab === 'mine' && !query && !status ? (app ? 'fb.noneMineApp' : 'fb.noneMine') : 'fb.noneFound') : t('fb.none')}</p>
            {filtered ? (
              <button type="button" className="btn small" onClick={everything}>
                {t('fb.showAll')}
              </button>
            ) : null}
          </div>
        ) : posts.length < list.total ? (
          <button type="button" className="btn small ghost fb-next" disabled={loading} onClick={() => void load(posts.length)}>
            {t('fb.more')(list.total - posts.length)}
          </button>
        ) : null}
      </div>
    </>
  )
}
