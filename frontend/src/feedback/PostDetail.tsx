// 피드백 글 하나 보기: 내용, 비공개 자료, 댓글
import { categoryLabel, featureLabel, issueTagLabel, langLabel, statusLabel } from './feedback'
import { t } from '../i18n'
import { IconLock, IconUpvote } from '../shared/icons'
import type { FeedbackComment, FeedbackPost, FeedbackPrivatePayload } from '../shared/types'
import { fmtIso } from './text'

type Props = {
  detailLoading: boolean
  detailErr: string | null
  detail: { post: FeedbackPost; comments: FeedbackComment[]; private_payload: FeedbackPrivatePayload | null } | null
  toggleVote: (postId: string) => Promise<void>
  commentText: string
  setCommentText: (v: string) => void
  commentBusy: boolean
  submitComment: () => Promise<void>
}

export function PostDetail({ detailLoading, detailErr, detail, toggleVote, commentText, setCommentText, commentBusy, submitComment }: Props) {
  return (
    <div className="fb-detail">
      {detailLoading ? (
        <div className="fb-empty">{t('fb.loading')}</div>
      ) : detailErr ? (
        <div className="fb-empty err">{detailErr}</div>
      ) : detail ? (
        <>
          <div className="fb-detail-head">
            <div className="fb-card-top">
              <span className={'fb-badge cat-' + detail.post.category}>{categoryLabel(detail.post.category)}</span>
              <span className={'fb-badge st-' + detail.post.status}>{statusLabel(detail.post.status)}</span>
              {detail.post.visibility === 'private' ? (
                <span className="fb-badge priv">
                  <IconLock /> {t('fb.private')}
                </span>
              ) : null}
              {detail.post.rating ? <span className="fb-rating">{'★'.repeat(detail.post.rating)}</span> : null}
            </div>
            <h3>{detail.post.title}</h3>
            <div className="fb-card-foot">
              <span>{detail.post.author_alias}</span>
              <span>·</span>
              <span>{fmtIso(detail.post.created_at)}</span>
              {detail.post.feature_type ? (
                <>
                  <span>·</span>
                  <span>{featureLabel(detail.post.feature_type)}</span>
                </>
              ) : null}
              {detail.post.category === 'translation_ai' ? (
                <>
                  <span>·</span>
                  <span>
                    {langLabel(detail.post.source_lang)} → {langLabel(detail.post.target_lang)}
                  </span>
                </>
              ) : null}
              {detail.post.llm_model ? (
                <>
                  <span>·</span>
                  <span>
                    {detail.post.llm_model}
                    {detail.post.llm_effort ? ` (${detail.post.llm_effort})` : ''}
                  </span>
                </>
              ) : null}
            </div>
          </div>

          <div className="fb-detail-body">
            {detail.post.description ? <p className="fb-detail-desc">{detail.post.description}</p> : <p className="fb-muted">{t('fb.noDesc')}</p>}

            {detail.post.issue_tags?.length ? (
              <div className="fb-chips">
                {detail.post.issue_tags.map((tg) => (
                  <span key={tg} className="fb-tag-sm">
                    #{issueTagLabel(tg)}
                  </span>
                ))}
              </div>
            ) : null}

            <div className="fb-detail-acts">
              <button
                type="button"
                className={'btn small' + (detail.post.voted ? ' primary' : '')}
                onClick={() => void toggleVote(detail.post.id)}
              >
                <IconUpvote /> {t('fb.upvote')(detail.post.upvote_count)}
              </button>
              {detail.post.consent_training ? <span className="fb-muted">{t('fb.consented')}</span> : null}
            </div>
          </div>

          {/* 비공개 첨부 영역 (작성자 본인 & 관리자만 서버에서 반환) */}
          {detail.private_payload ? (
            <section className="fb-priv-box" aria-label={t('fb.priv.aria')}>
              <div className="fb-priv-head">
                <strong>
                  <IconLock /> {t('fb.priv.head')}
                </strong>
              </div>
              {detail.private_payload.source_text ? (
                <div className="fb-priv-item">
                  <div className="fb-priv-label">{t('fb.priv.source')}</div>
                  <pre>{detail.private_payload.source_text}</pre>
                </div>
              ) : null}
              {detail.private_payload.model_output ? (
                <div className="fb-priv-item">
                  <div className="fb-priv-label">{t('fb.priv.output')}</div>
                  <pre>{detail.private_payload.model_output}</pre>
                </div>
              ) : null}
              {detail.private_payload.user_correction ? (
                <div className="fb-priv-item">
                  <div className="fb-priv-label">{t('fb.priv.correction')}</div>
                  <pre>{detail.private_payload.user_correction}</pre>
                </div>
              ) : null}
              {detail.private_payload.attachments?.length ? (
                <div className="fb-priv-item">
                  <div className="fb-priv-label">{t('fb.priv.shots')}</div>
                  <div className="fb-thumbs">
                    {detail.private_payload.attachments.map((a) =>
                      a.signed_url ? (
                        <a key={a.path} href={a.signed_url} target="_blank" rel="noreferrer" className="fb-thumb">
                          <img src={a.signed_url} alt={t('fb.att.alt')} />
                        </a>
                      ) : null,
                    )}
                  </div>
                </div>
              ) : null}
            </section>
          ) : detail.post.has_private_data ? (
            <div className="fb-priv-locked">
              <IconLock /> {t('fb.priv.locked')}
            </div>
          ) : null}

          {/* 댓글 */}
          <section className="fb-comments" aria-label={t('fb.commentsAria')}>
            <h4>{t('fb.comments')(detail.comments.length)}</h4>
            {detail.comments.length ? (
              <ul className="fb-comment-list">
                {detail.comments.map((c) => (
                  <li key={c.id} className={'fb-comment' + (c.is_admin ? ' admin' : '')}>
                    <div className="fb-comment-meta">
                      <strong>{c.author_alias}</strong>
                      {c.is_admin ? <span className="fb-badge admin">{t('fb.admin')}</span> : null}
                      <span>{fmtIso(c.created_at)}</span>
                    </div>
                    <p>{c.body}</p>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="fb-muted">{t('fb.noComments')}</p>
            )}

            <div className="fb-comment-form">
              <textarea
                rows={2}
                maxLength={3000}
                placeholder={t('fb.commentPh')}
                value={commentText}
                onChange={(e) => setCommentText(e.target.value)}
              />
              <button
                type="button"
                className="btn small primary"
                disabled={commentBusy || !commentText.trim()}
                onClick={() => void submitComment()}
              >
                {commentBusy ? t('fb.submitting') : t('fb.commentSubmit')}
              </button>
            </div>
          </section>
        </>
      ) : null}
    </div>
  )
}
