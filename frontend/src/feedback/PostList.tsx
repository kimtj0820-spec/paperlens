// 피드백 글 목록: 거르기·찾기·정렬과 글 카드
import { categoryLabel, featureLabel, issueTagLabel, STATUSES, statusLabel } from './feedback'
import { t } from '../i18n'
import { IconLock, IconPlus, IconSearch, IconUpvote } from '../shared/icons'
import type { FeedbackCategory, FeedbackConfig, FeedbackPost, FeedbackStatus } from '../shared/types'
import { B, fmtIso } from './text'

export type FilterTab = 'all' | FeedbackCategory | 'mine'

const FILTER_TABS: FilterTab[] = ['all', 'bug', 'translation_ai', 'layout', 'feature', 'mine']

type Props = {
  tab: FilterTab
  setTab: (v: FilterTab) => void
  query: string
  setQuery: (v: string) => void
  statusFilter: '' | FeedbackStatus
  setStatusFilter: (v: '' | FeedbackStatus) => void
  sort: 'latest' | 'upvotes'
  setSort: (v: 'latest' | 'upvotes') => void
  cfg: FeedbackConfig | null
  listErr: string | null
  loadPosts: () => Promise<void>
  loading: boolean
  posts: FeedbackPost[]
  total: number
  setView: (v: 'compose') => void
  openDetail: (id: string) => Promise<void>
  toggleVote: (postId: string, e?: React.MouseEvent) => Promise<void>
}

export function PostList(props: Props) {
  const { tab, setTab, query, setQuery, statusFilter, setStatusFilter, sort, setSort } = props
  const { cfg, listErr, loadPosts, loading, posts, total, setView, openDetail, toggleVote } = props
  return (
    <div className="fb-list-wrap">
      <div className="fb-filters">
        <div className="fb-tabs" role="tablist" aria-label={t('fb.tabsAria')}>
          {FILTER_TABS.map((id) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={tab === id}
              className={'fb-tab' + (tab === id ? ' on' : '')}
              onClick={() => setTab(id)}
            >
              {t('fb.tabs')[id]}
            </button>
          ))}
        </div>
        <div className="fb-controls">
          <div className="fb-search">
            <IconSearch />
            <input
              type="search"
              placeholder={t('fb.searchPh')}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              aria-label={t('fb.searchAria')}
            />
          </div>
          <select
            aria-label={t('fb.statusAria')}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as '' | FeedbackStatus)}
          >
            <option value="">{t('fb.allStatus')}</option>
            {STATUSES.map((st) => (
              <option key={st} value={st}>
                {statusLabel(st)}
              </option>
            ))}
          </select>
          <select aria-label={t('fb.sortAria')} value={sort} onChange={(e) => setSort(e.target.value as 'latest' | 'upvotes')}>
            <option value="latest">{t('fb.sort.latest')}</option>
            <option value="upvotes">{t('fb.sort.upvotes')}</option>
          </select>
        </div>
      </div>

      {!cfg?.configured ? (
        <div className="fb-empty">
          <p>
            <strong>{t('fb.empty.noConn')}</strong>
          </p>
          <p className="fb-muted">
            {t('fb.empty.noConnHint')(B)}
          </p>
        </div>
      ) : listErr ? (
        <div className="fb-empty err">
          <p>{listErr}</p>
          <button type="button" className="btn small" onClick={() => void loadPosts()}>
            {t('fb.reload')}
          </button>
        </div>
      ) : loading && !posts.length ? (
        <div className="fb-empty">{t('fb.loading')}</div>
      ) : !posts.length ? (
        <div className="fb-empty">
          <p>{t('fb.empty.none')}</p>
          <button type="button" className="btn small primary" onClick={() => setView('compose')}>
            <IconPlus /> {t('fb.empty.first')}
          </button>
        </div>
      ) : (
        <>
          <div className="fb-list-meta">{t('fb.listMeta')(total)}</div>
          <ul className="fb-cards">
            {posts.map((p) => (
              <li key={p.id} className="fb-card" onClick={() => void openDetail(p.id)}>
                <button
                  type="button"
                  className={'fb-vote' + (p.voted ? ' on' : '')}
                  onClick={(e) => void toggleVote(p.id, e)}
                  aria-pressed={p.voted}
                  title={t('fb.voteTitle')}
                >
                  <IconUpvote />
                  <span>{p.upvote_count}</span>
                </button>
                <div className="fb-card-main">
                  <div className="fb-card-top">
                    <span className={'fb-badge cat-' + p.category}>{categoryLabel(p.category)}</span>
                    <span className={'fb-badge st-' + p.status}>{statusLabel(p.status)}</span>
                    {p.visibility === 'private' ? (
                      <span className="fb-badge priv" title={t('fb.privTitle')}>
                        <IconLock /> {t('fb.private')}
                      </span>
                    ) : null}
                    {p.rating ? <span className="fb-rating">{'★'.repeat(p.rating)}</span> : null}
                    {p.feature_type ? <span className="fb-chip">{featureLabel(p.feature_type)}</span> : null}
                    {p.llm_model ? <span className="fb-chip">{p.llm_model}</span> : null}
                  </div>
                  <div className="fb-card-title">{p.title}</div>
                  {p.description ? <div className="fb-card-desc">{p.description}</div> : null}
                  <div className="fb-card-foot">
                    <span>{p.author_alias}</span>
                    <span>·</span>
                    <span>{fmtIso(p.created_at)}</span>
                    {p.comment_count > 0 ? (
                      <>
                        <span>·</span>
                        <span>{t('fb.comments')(p.comment_count)}</span>
                      </>
                    ) : null}
                    {p.issue_tags?.slice(0, 3).map((tg) => (
                      <span key={tg} className="fb-tag-sm">
                        #{issueTagLabel(tg)}
                      </span>
                    ))}
                  </div>
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  )
}
