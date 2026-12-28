// 글 하나: 목록의 한 줄과 펼친 내용(공식 답변, 비공개 자료, 댓글, 관리자 도구)
import { useEffect, useState } from 'react'
import { t } from '../i18n'
import { getBlob, send } from '../shared/api'
import { IconChat, IconCheck, IconLock, IconUpvote } from '../shared/icons'
import type { FeedbackAttachment, FeedbackComment, FeedbackPost, FeedbackPrivatePayload, FeedbackStatus } from '../shared/types'
import { setDraft, useDraft } from './draft'
import { STATUSES, errorText, label, metaRows } from './feedback'
import { DeleteButton, WebLink, fmtIso } from './text'

export type Detail = { post: FeedbackPost; comments: FeedbackComment[]; private_payload: FeedbackPrivatePayload | null }

export function Vote({ p, onVote }: { p: FeedbackPost; onVote: (p: FeedbackPost) => void }) {
  return (
    <button type="button" className={'fb-vote' + (p.voted ? ' on' : '')} aria-pressed={!!p.voted} title={t('fb.voteTitle')} aria-label={t('fb.vote')(p.upvote_count)} onClick={() => onVote(p)}>
      <IconUpvote />
      <b>{p.upvote_count}</b>
    </button>
  )
}

export const StatusBadge = ({ s }: { s: FeedbackStatus }) => <span className={'fb-st ' + s}>{t('fb.status')[s] || s}</span>

export function PostRow({ p, open, fresh, onOpen, onVote }: { p: FeedbackPost; open: boolean; fresh: boolean; onOpen: () => void; onVote: (p: FeedbackPost) => void }) {
  return (
    <div className={'fb-row' + (fresh ? ' fresh' : '')}>
      <Vote p={p} onVote={onVote} />
      <span className={'fb-cat ' + p.category}>{t('fb.catsShort')[p.category]}</span>
      <button type="button" className="fb-t" aria-expanded={open} onClick={onOpen}>
        {p.title}
        {p.visibility === 'private' ? (
          <span className="fb-mk">
            <IconLock />
            {t('fb.mk.private')}
          </span>
        ) : null}
        {p.hidden ? <span className="fb-mk">{t('fb.mk.hidden')}</span> : null}
        {p.is_mine ? <span className="fb-mk me">{t('fb.mk.mine')}</span> : null}
      </button>
      <StatusBadge s={p.status} />
      <span className="fb-n" title={t('fb.comments')(p.comment_count)}>
        {p.comment_count ? (
          <>
            <IconChat />
            {p.comment_count}
          </>
        ) : null}
      </span>
      <span className="fb-d">{fmtIso(p.created_at)}</span>
    </div>
  )
}

/** 비공개 그림. 관리자 키는 헤더로만 보내므로 <img>가 아니라 받아서 blob: 주소로 보인다 */
function Shot({ a }: { a: FeedbackAttachment }) {
  const [url, setUrl] = useState('')
  const [err, setErr] = useState(false)
  useEffect(() => {
    let made = ''
    let gone = false
    getBlob(`/api/feedback/attachments/${a.path}`).then(
      (b) => gone || setUrl((made = URL.createObjectURL(b))),
      () => gone || setErr(true),
    )
    return () => {
      gone = true
      if (made) URL.revokeObjectURL(made)
    }
  }, [a.path])
  if (err) return <span className="error-text">{t('fb.priv.shotErr')}</span>
  return url ? (
    <a href={url} target="_blank" rel="noopener noreferrer">
      <img src={url} alt={t('fb.shots.alt')} />
    </a>
  ) : (
    <span className="spinner" />
  )
}

function Private({ d }: { d: Detail }) {
  const x = d.private_payload
  if (!d.post.has_private_data) return null
  if (!x)
    return (
      <p className="fb-locked">
        <IconLock />
        {t('fb.priv.locked')}
      </p>
    )
  const rows: [string, string | null | undefined][] = [
    [t('fb.ex.source'), x.source_text],
    [t('fb.ex.output'), x.model_output],
    [t('fb.priv.fix'), x.user_correction],
    [t('fb.priv.page'), typeof x.layout_payload?.page === 'number' ? String(x.layout_payload.page) : ''],
  ]
  return (
    <section className="fb-priv">
      <h4>
        <IconLock />
        {t('fb.priv.head')}
      </h4>
      <dl>
        {rows.map(([k, v]) =>
          v ? (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ) : null,
        )}
        {x.attachments?.length ? (
          <div>
            <dt>{t('fb.shots')}</dt>
            <dd className="fb-imgs">
              {x.attachments.map((a) => (
                <Shot key={a.path} a={a} />
              ))}
            </dd>
          </div>
        ) : null}
      </dl>
    </section>
  )
}

type Props = {
  d: Detail
  app: boolean
  admin: boolean
  /** 글이나 댓글이 바뀜 */
  onChange: (d: Detail) => void
  onDeleted: () => void
}

export function PostView({ d, app, admin, onChange, onDeleted }: Props) {
  const { comments: texts, alias } = useDraft()
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const p = d.post
  const text = texts[p.id] ?? ''
  /** 실패하면 까닭을 보이고 쓰던 것은 그대로 둔다 */
  const run = async (f: () => Promise<void>) => {
    setBusy(true)
    setErr('')
    await f().catch((e) => setErr(errorText(e)))
    setBusy(false)
  }
  const comment = () =>
    run(async () => {
      const { comment: c } = await send<{ comment: FeedbackComment }>('POST', `/api/feedback/posts/${p.id}/comments`, { body: text.trim(), author_alias: admin ? '' : alias?.trim() || t('fb.anon') })
      setDraft({ comments: { ...texts, [p.id]: '' } })
      onChange({ ...d, comments: [...d.comments, c], post: { ...p, comment_count: p.comment_count + 1 } })
    })
  const patch = (body: { status?: string; hidden?: boolean }) =>
    run(async () => onChange({ ...d, post: (await send<{ post: FeedbackPost }>('PATCH', `/api/feedback/posts/${p.id}`, body)).post }))
  const removePost = () =>
    run(async () => {
      await send('DELETE', `/api/feedback/posts/${p.id}`)
      onDeleted()
    })
  const removeComment = (c: FeedbackComment) =>
    run(async () => {
      await send('DELETE', `/api/feedback/comments/${c.id}`)
      onChange({ ...d, comments: d.comments.filter((x) => x.id !== c.id), post: { ...p, comment_count: p.comment_count - 1 } })
    })
  const official = d.comments.filter((c) => c.is_admin)
  const others = d.comments.filter((c) => !c.is_admin)
  return (
    <div className="fb-body">
      <div className="fb-meta">
        <span>{p.author_alias}</span>
        <span>{fmtIso(p.created_at)}</span>
        {p.feature_type ? <span>{label(t('fb.features'), p.feature_type)}</span> : null}
        {p.severity ? <span>{t('fb.sev')[p.severity]}</span> : null}
      </div>
      {admin ? (
        <div className="fb-tools">
          <span>{t('fb.admin.tools')}</span>
          <select value={p.status} disabled={busy} aria-label={t('fb.admin.status')} onChange={(e) => void patch({ status: e.target.value })}>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {t('fb.status')[s]}
              </option>
            ))}
          </select>
          <button type="button" className="btn small" disabled={busy} onClick={() => void patch({ hidden: !p.hidden })}>
            {t(p.hidden ? 'fb.admin.show' : 'fb.admin.hide')}
          </button>
          <DeleteButton onYes={removePost} />
        </div>
      ) : null}
      <p className="fb-desc">{p.description || <span className="muted">{t('fb.noDesc')}</span>}</p>
      {p.issue_tags.length ? (
        <p className="fb-tags">
          {p.issue_tags.map((x) => (
            <span key={x}>{label(t('fb.tags'), x)}</span>
          ))}
        </p>
      ) : null}
      {official.map((c) => (
        <section key={c.id} className="fb-off">
          <h4>
            <IconCheck />
            {t('fb.official')} <span>{fmtIso(c.created_at)}</span>
            {admin ? <DeleteButton onYes={() => removeComment(c)} /> : null}
          </h4>
          <p>{c.body}</p>
        </section>
      ))}
      <Private d={d} />
      {p.app_version ? (
        <details className="fb-sent">
          <summary>{t('fb.sentWith')}</summary>
          <dl>
            {metaRows(p).map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
        </details>
      ) : null}
      <section className="fb-cms">
        <h4>{t('fb.comments')(others.length)}</h4>
        <ul>
          {others.map((c) => (
            <li key={c.id}>
              <b>{c.author_alias}</b>
              <span>{fmtIso(c.created_at)}</span>
              {c.is_mine || admin ? <DeleteButton onYes={() => removeComment(c)} /> : null}
              <p>{c.body}</p>
            </li>
          ))}
        </ul>
        <div className="fb-cform">
          <textarea
            rows={1}
            maxLength={3000}
            value={text}
            placeholder={t(p.visibility === 'private' ? 'fb.commentPhPrivate' : 'fb.commentPh')}
            aria-label={t('fb.commentAria')}
            onChange={(e) => setDraft({ comments: { ...texts, [p.id]: e.target.value } })}
          />
          <button type="button" className="btn small" disabled={busy || !text.trim()} onClick={() => void comment()}>
            {t(admin ? 'fb.official.add' : 'fb.comment.add')}
          </button>
        </div>
        {err ? (
          <p className="error-text" role="alert">
            {err}
          </p>
        ) : null}
      </section>
      {(p.is_mine && !admin) || (app && p.visibility === 'public') ? (
        <div className="fb-go">
          {app && p.visibility === 'public' ? <WebLink id={p.id} /> : null}
          {p.is_mine && !admin ? <DeleteButton onYes={removePost} /> : null}
        </div>
      ) : null}
    </div>
  )
}
