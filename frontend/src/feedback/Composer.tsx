// 쓰는 칸(목록의 첫 줄)과, 올린 뒤에 보태는 칸
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { t } from '../i18n'
import { IconAlert, IconCheck, IconImage, IconLock } from '../shared/icons'
import type { FeedbackAutoMeta, FeedbackPost } from '../shared/types'
import { addShots, clearDraft, setDraft, submitExtra, submitPost, useDraft, viewport } from './draft'
import { CATEGORIES, FEATURES, ISSUE_TAGS, SEVERITIES, extraPayload, guessCategory, label, metaRows } from './feedback'
import { MAX_SHOTS } from './image'
import { WebLink } from './text'

function Chips({ name, ids, names, on, pick }: { name: string; ids: string[]; names: Record<string, string>; on: (id: string) => boolean; pick: (id: string) => void }) {
  return (
    <div className="fb-chips" role="group" aria-label={name}>
      {ids.map((id) => (
        <button key={id} type="button" aria-pressed={on(id)} onClick={() => pick(id)}>
          {names[id]}
        </button>
      ))}
    </div>
  )
}

function Failed({ text }: { text: string }) {
  return (
    <div className="fb-err" role="alert">
      <IconAlert />
      <span>
        {text} {t('fb.kept')}
      </span>
    </div>
  )
}

/** 원문·번역 발췌: 체크해야만 보낸다. 읽던 문단을 들고 왔으면 무엇이 갈지 먼저 보인다 */
function Excerpt() {
  const d = useDraft()
  const area = (key: 'sourceText' | 'modelOutput' | 'userCorrection', name: string, ph: string) => (
    <label className={'fb-f' + (key === 'userCorrection' ? ' full' : '')}>
      <span>{name}</span>
      <textarea rows={key === 'userCorrection' ? 2 : 3} maxLength={8000} value={d[key]} placeholder={ph} onChange={(e) => setDraft({ [key]: e.target.value })} />
    </label>
  )
  return (
    <div className="fb-ex">
      {d.segId ? (
        <p className="fb-seg">
          <b>{t('fb.ex.seg')}</b> {d.page ? t('fb.ex.page')(d.page) : ''} <q>{d.modelOutput || d.sourceText}</q>
        </p>
      ) : null}
      <label className="check fb-check">
        <input type="checkbox" checked={d.excerpt} onChange={(e) => setDraft({ excerpt: e.target.checked })} />
        <span>
          {t(d.segId ? 'fb.ex.sendSeg' : 'fb.ex.paste')}
          <small>
            <IconLock /> {t('fb.ex.only')}
          </small>
        </span>
      </label>
      {d.excerpt ? (
        <div className="fb-exf">
          {area('sourceText', t('fb.ex.source'), t('fb.ex.sourcePh'))}
          {area('modelOutput', t('fb.ex.output'), t('fb.ex.outputPh'))}
          {area('userCorrection', t('fb.ex.fix'), t('fb.ex.fixPh'))}
          {d.layout ? <small className="full">{t('fb.ex.layout')}</small> : null}
        </div>
      ) : null}
    </div>
  )
}

/** 사진 붙이기. 붙여넣기와 끌어다 놓기는 바깥 칸(shotInput)이 받는다 */
function Shots() {
  const d = useDraft()
  const file = useRef<HTMLInputElement>(null)
  if (d.shotsSent >= MAX_SHOTS) return null
  return (
    <div className="fb-f">
      <div className="fb-shots">
        {d.shots.map((s) => (
          <span key={s.url} className="fb-shot">
            <img src={s.url} alt={t('fb.shots.alt')} />
            <button type="button" disabled={d.busy} aria-label={t('fb.shots.remove')} title={t('fb.shots.remove')} onClick={() => (URL.revokeObjectURL(s.url), setDraft({ shots: d.shots.filter((x) => x.url !== s.url), shotErr: '' }))}>
              ×
            </button>
          </span>
        ))}
        {d.shots.length + d.shotsSent < MAX_SHOTS ? (
          <button type="button" className="btn small" disabled={d.busy} onClick={() => file.current?.click()}>
            <IconImage />
            {t('fb.shots.pick')}
          </button>
        ) : null}
        <input
          ref={file}
          type="file"
          accept="image/*"
          multiple
          hidden
          onChange={(e) => {
            void addShots([...(e.target.files ?? [])])
            e.target.value = ''
          }}
        />
        <small>
          <IconLock /> {t('fb.shots.note')(MAX_SHOTS)}
        </small>
      </div>
      {d.shotErr ? (
        <span className="error-text" role="alert">
          {d.shotErr}
        </span>
      ) : null}
    </div>
  )
}

/** 발췌나 사진을 붙였을 때만 묻는다 */
function Consent() {
  const d = useDraft()
  if (!d.excerpt && !d.shots.length) return null
  return (
    <label className="check fb-check">
      <input type="checkbox" checked={d.consent} onChange={(e) => setDraft({ consent: e.target.checked })} />
      <span>{t('fb.consent')}</span>
    </label>
  )
}

/** similar: 비슷한 글(제목 바로 아래). meta: 함께 갈 정보 */
export function Composer({ app, similar, meta, onPosted, onFailed }: { app: boolean; similar: ReactNode; meta: FeedbackAutoMeta | null; onPosted: (p: FeedbackPost) => void; onFailed: () => void }) {
  const d = useDraft()
  const [touched, setTouched] = useState(false)
  const on = touched || Boolean(d.title || d.segId || d.error || d.shots.length || d.shotErr)
  const go = async () => {
    const p = await submitPost()
    if (p) onPosted(p)
    else onFailed()
  }
  const submit = (cls: string) => (
    <button type="button" className={'btn primary ' + cls} disabled={d.busy || d.title.trim().length < 2} onClick={() => void go()}>
      {t(d.busy ? 'fb.sending' : d.error ? 'fb.sendAgain' : 'fb.send')}
    </button>
  )
  return (
    <div className={'fb-cmp' + (on ? ' on' : '')} onFocus={() => setTouched(true)}>
      <div className="fb-line">
        <input
          type="text"
          className="fb-title"
          maxLength={150}
          value={d.title}
          placeholder={t(d.segId ? 'fb.titlePhSeg' : 'fb.titlePh')}
          aria-label={t('fb.title')}
          onChange={(e) => {
            const title = e.target.value
            setDraft({ title, ...(d.picked || d.segId ? {} : { category: title.trim().length > 3 ? guessCategory(title) : '' }) })
          }}
        />
        {submit('fb-send-top')}
      </div>
      {on ? (
        <div className="fb-more">
          {similar}
          {d.error ? <Failed text={d.error} /> : null}
          {d.segId ? <Excerpt /> : null}
          <textarea rows={2} maxLength={4000} value={d.description} placeholder={t('fb.descPh')} aria-label={t('fb.desc')} onChange={(e) => setDraft({ description: e.target.value })} />
          <Shots />
          <Consent />
          <div className="fb-kind">
            <Chips name={t('fb.kind')} ids={CATEGORIES} names={t('fb.cats')} on={(id) => d.category === id} pick={(id) => setDraft({ category: id as FeedbackPost['category'], picked: true })} />
            {d.picked || d.segId ? null : <small>{t('fb.kindHint')}</small>}
          </div>
          <div className="fb-go">
            <label className="fb-nick">
              <span>{t('fb.nick')}</span>
              <input type="text" maxLength={40} value={d.alias ?? ''} placeholder={t('fb.anon')} onChange={(e) => setDraft({ alias: e.target.value })} />
            </label>
            <details className="fb-sent">
              <summary>{t('fb.sent')}</summary>
              <dl>
                {metaRows({ ...meta, view_mode: d.viewMode || null, llm_model: d.llmModel || meta?.llm_model, viewport: on ? viewport() : '' }).map(([k, v]) => (
                  <div key={k}>
                    <dt>{k}</dt>
                    <dd>{v}</dd>
                  </div>
                ))}
              </dl>
              <p>{t(d.paperId ? 'fb.sentPaper' : 'fb.sentNone')}</p>
            </details>
          </div>
          <div className="fb-go fb-pub">
            <label className="check">
              <input type="checkbox" checked={d.secret} onChange={(e) => setDraft({ secret: e.target.checked })} />
              <IconLock />
              {t('fb.secret')}
            </label>
            <span className="fb-vis">
              {t(d.secret ? 'fb.visSecret' : 'fb.visPublic')}
              {d.secret && !app ? ' ' + t('fb.visDays') : ''}
            </span>
            {submit('fb-send-end')}
          </div>
        </div>
      ) : null}
    </div>
  )
}

/** 올린 뒤. 안 써도 글은 이미 올라가 있다 */
export function Extra({ app, onDone }: { app: boolean; onDone: (p: FeedbackPost) => void }) {
  const d = useDraft()
  const box = useRef<HTMLDivElement>(null)
  const post = d.posted!
  useEffect(() => box.current?.focus({ preventScroll: true }), [post.id])

  const tags = ISSUE_TAGS[post.category]
  const flip = (id: string) => setDraft({ issueTags: d.issueTags.includes(id) ? d.issueTags.filter((x) => x !== id) : [...d.issueTags, id] })
  return (
    <div className="fb-add" ref={box} tabIndex={-1}>
      <div className="fb-done" role="status">
        <IconCheck />
        <span>
          <b>{t('fb.posted')}</b> {t(post.visibility === 'private' ? 'fb.visSecret' : 'fb.postedPublic')} {t('fb.postedMore')}
        </span>
      </div>
      {post.description ? null : (
        <label className="fb-f">
          <span>{t('fb.desc')}</span>
          <textarea rows={2} maxLength={4000} value={d.description} placeholder={t('fb.descPhs')[post.category]} onChange={(e) => setDraft({ description: e.target.value })} />
        </label>
      )}
      <div className="fb-two">
        <label className="fb-f">
          <span>{t('fb.feature')}</span>
          <select value={d.featureType} onChange={(e) => setDraft({ featureType: e.target.value })}>
            <option value="">{t('fb.featureNone')}</option>
            {FEATURES.map((id) => (
              <option key={id} value={id}>
                {label(t('fb.features'), id)}
              </option>
            ))}
          </select>
        </label>
        {tags ? (
          <div className="fb-f">
            <span>{t('fb.tagsAsk')}</span>
            <Chips name={t('fb.tagsAsk')} ids={tags} names={t('fb.tags')} on={(id) => d.issueTags.includes(id)} pick={flip} />
          </div>
        ) : post.category === 'bug' ? (
          <div className="fb-f">
            <span>{t('fb.sevAsk')}</span>
            <Chips name={t('fb.sevAsk')} ids={SEVERITIES} names={t('fb.sev')} on={(id) => d.severity === id} pick={(id) => setDraft({ severity: d.severity === id ? '' : (id as FeedbackPost['severity'] & string) })} />
          </div>
        ) : null}
      </div>
      {post.category === 'feature' || d.excerptSent ? null : <Excerpt />}
      <Shots />
      <Consent />
      {d.error ? <Failed text={d.error} /> : null}
      <div className="fb-go">
        <button
          type="button"
          className="btn primary"
          disabled={d.busy || !extraPayload(d)}
          onClick={async () => {
            const p = await submitExtra()
            if (p) onDone(p)
          }}
        >
          {t(d.busy ? 'fb.sending' : d.error ? 'fb.addAgain' : 'fb.add')}
        </button>
        <button type="button" className="btn" disabled={d.busy} onClick={clearDraft}>
          {t('fb.addSkip')}
        </button>
        {app && post.visibility === 'public' ? <WebLink id={post.id} /> : null}
      </div>
    </div>
  )
}
