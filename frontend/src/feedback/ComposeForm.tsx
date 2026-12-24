// 피드백 쓰기 화면
import { useRef, type ClipboardEvent as ReactClipboardEvent, type Dispatch, type SetStateAction } from 'react'
import {
  CATEGORIES,
  DOMAINS,
  domainLabel,
  featureLabel,
  FEATURES,
  ISSUE_TAGS,
  issueTagLabel,
  LANGUAGES,
  langLabel,
  SEVERITIES,
  summarizeAutoMeta,
  URGENCIES,
  type FeedbackDraft,
} from './feedback'
import { t } from '../i18n'
import { IconCheck, IconClose, IconImage, IconLock } from '../shared/icons'
import type { FeedbackAutoMeta, FeedbackCategory } from '../shared/types'
import { MAX_ATTACHMENTS } from './image'
import { C } from './text'

/** 쓰는 글과 펼친 칸은 FeedbackBoard가 갖고 있다(목록에 다녀와도 남게) */
type Props = {
  draft: FeedbackDraft
  setDraft: Dispatch<SetStateAction<FeedbackDraft>>
  autoMeta: FeedbackAutoMeta | null
  langOpen: boolean
  setLangOpen: Dispatch<SetStateAction<boolean>>
  metaOpen: boolean
  setMetaOpen: Dispatch<SetStateAction<boolean>>
  uploadImageFile: (file: File) => Promise<void>
  uploading: boolean
  /** 붙인 그림의 미리보기 주소 */
  previews: Record<string, string>
  formErr: string | null
  setView: (v: 'list') => void
  submitting: boolean
  submitPost: () => Promise<void>
}

export function ComposeForm(props: Props) {
  const { draft, setDraft, autoMeta, langOpen, setLangOpen, metaOpen, setMetaOpen } = props
  const { uploadImageFile, uploading, previews, formErr, setView, submitting, submitPost } = props
  const fileRef = useRef<HTMLInputElement>(null)

  const onPaste = (e: ReactClipboardEvent) => {
    const items = e.clipboardData?.items
    if (!items) return
    for (const it of items) {
      if (it.type.startsWith('image/')) {
        const f = it.getAsFile()
        if (f) {
          e.preventDefault()
          void uploadImageFile(f)
          return
        }
      }
    }
  }

  const toggleTag = (tag: string) => {
    setDraft((d) => ({
      ...d,
      issueTags: d.issueTags.includes(tag) ? d.issueTags.filter((x) => x !== tag) : [...d.issueTags, tag],
    }))
  }

  const switchCategory = (cat: FeedbackCategory) => {
    setDraft((d) => ({
      ...d,
      category: cat,
      issueTags: [],
      featureType: FEATURES.some((f) => f.id === d.featureType && f.cats.includes(cat))
        ? d.featureType
        : FEATURES.find((f) => f.cats.includes(cat))?.id || 'other',
      consentTraining: cat === 'translation_ai' || cat === 'layout' ? true : d.consentTraining,
      includeDiagnostics: cat === 'bug' ? true : d.includeDiagnostics,
    }))
  }

  const metaRows = summarizeAutoMeta(autoMeta)
  const filteredFeatures = FEATURES.filter((f) => f.cats.includes(draft.category))
  const tagList = draft.category === 'translation_ai' || draft.category === 'layout' ? ISSUE_TAGS[draft.category] : []

  return (
    <div className="fb-compose" onPaste={onPaste}>
      {/* 카테고리 선택 */}
      <div className="fb-cat-grid" role="radiogroup" aria-label={t('fb.typeAria')}>
        {CATEGORIES.map((id) => (
          <button
            key={id}
            type="button"
            role="radio"
            aria-checked={draft.category === id}
            className={'fb-cat-btn' + (draft.category === id ? ' on' : '')}
            onClick={() => switchCategory(id)}
          >
            <strong>{t('fb.cats')[id].label}</strong>
            <span>{t('fb.cats')[id].hint}</span>
          </button>
        ))}
      </div>

      {/* 공통 필수/기본 필드 */}
      <div className="fb-sec">
        <label className="fb-field">
          <span>{t('fb.f.title')}</span>
          <input
            type="text"
            maxLength={150}
            placeholder={t('fb.titlePh')[draft.category]}
            value={draft.title}
            onChange={(e) => setDraft({ ...draft, title: e.target.value })}
          />
        </label>

        <div className="fb-row-2">
          <label className="fb-field">
            <span>{t('fb.f.feature')}</span>
            <select value={draft.featureType} onChange={(e) => setDraft({ ...draft, featureType: e.target.value })}>
              {filteredFeatures.map((f) => (
                <option key={f.id} value={f.id}>
                  {featureLabel(f.id)}
                </option>
              ))}
            </select>
          </label>

          {draft.category === 'bug' ? (
            <div className="fb-field">
              <span>{t('fb.f.severity')}</span>
              <div className="fb-chips">
                {SEVERITIES.map((s) => (
                  <button
                    key={s}
                    type="button"
                    className={'fb-chip-btn' + (draft.severity === s ? ' on' : '')}
                    onClick={() => setDraft({ ...draft, severity: s })}
                  >
                    {t('fb.sev')[s]}
                  </button>
                ))}
              </div>
            </div>
          ) : draft.category === 'feature' ? (
            <div className="fb-field">
              <span>{t('fb.f.urgency')}</span>
              <div className="fb-chips">
                {URGENCIES.map((u) => (
                  <button
                    key={u}
                    type="button"
                    className={'fb-chip-btn' + (draft.urgency === u ? ' on' : '')}
                    onClick={() => setDraft({ ...draft, urgency: u })}
                  >
                    {t('fb.urg')[u]}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <label className="fb-field">
              <span>{t('fb.f.domain')}</span>
              <select value={draft.academicDomain} onChange={(e) => setDraft({ ...draft, academicDomain: e.target.value })}>
                {DOMAINS.map((dm) => (
                  <option key={dm} value={dm}>
                    {domainLabel(dm)}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>

        {/* 번역·AI 전용: 만족도 평점 + 언어 쌍(기본 en -> ko 접힘, 필요 시 변경) */}
        {draft.category === 'translation_ai' ? (
          <div className="fb-tr-box">
            <div className="fb-tr-row">
              <div className="fb-field">
                <span>{t('fb.f.rating')}</span>
                <div className="fb-stars" role="radiogroup" aria-label={t('fb.f.rating')}>
                  {[1, 2, 3, 4, 5].map((n) => (
                    <button
                      key={n}
                      type="button"
                      className={'fb-star' + (draft.rating != null && n <= draft.rating ? ' on' : '')}
                      onClick={() => setDraft({ ...draft, rating: draft.rating === n ? null : n })}
                      aria-label={t('fb.ratingN')(n)}
                    >
                      ★
                    </button>
                  ))}
                  <span className="fb-muted">
                    {draft.rating ? t('fb.ratingOf')(draft.rating) : t('fb.ratingNone')}
                  </span>
                </div>
              </div>

              <div className="fb-field">
                <span>{t('fb.f.langPair')}</span>
                <div className="fb-lang-summary">
                  <span>
                    {langLabel(draft.sourceLang)} → {langLabel(draft.targetLang)}
                  </span>
                  <button type="button" className="btn small" onClick={() => setLangOpen((v) => !v)}>
                    {langOpen ? t('fb.collapse') : t('fb.change')}
                  </button>
                </div>
              </div>
            </div>

            {langOpen ? (
              <div className="fb-row-2 fb-lang-pick">
                <label className="fb-field">
                  <span>{t('fb.f.srcLang')}</span>
                  <select value={draft.sourceLang} onChange={(e) => setDraft({ ...draft, sourceLang: e.target.value })}>
                    {LANGUAGES.map((code) => (
                      <option key={code} value={code}>
                        {langLabel(code)} ({code})
                      </option>
                    ))}
                  </select>
                </label>
                <label className="fb-field">
                  <span>{t('fb.f.tgtLang')}</span>
                  <select value={draft.targetLang} onChange={(e) => setDraft({ ...draft, targetLang: e.target.value })}>
                    {LANGUAGES.filter((code) => code !== 'auto').map((code) => (
                      <option key={code} value={code}>
                        {langLabel(code)} ({code})
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            ) : null}
          </div>
        ) : null}

        {/* 번역·AI / 레이아웃 문제 유형 태그 다중 선택 */}
        {tagList.length ? (
          <div className="fb-field">
            <span>{t('fb.f.tags')}</span>
            <div className="fb-chips">
              {tagList.map((tg) => (
                <button
                  key={tg}
                  type="button"
                  className={'fb-chip-btn' + (draft.issueTags.includes(tg) ? ' on' : '')}
                  onClick={() => toggleTag(tg)}
                  aria-pressed={draft.issueTags.includes(tg)}
                >
                  {draft.issueTags.includes(tg) ? <IconCheck /> : null}
                  {issueTagLabel(tg)}
                </button>
              ))}
            </div>
          </div>
        ) : null}

        <label className="fb-field">
          <span>{t('fb.f.desc')}</span>
          <textarea
            rows={4}
            maxLength={4000}
            placeholder={t('fb.descPh')[draft.category === 'bug' || draft.category === 'feature' ? draft.category : 'other']}
            value={draft.description}
            onChange={(e) => setDraft({ ...draft, description: e.target.value })}
          />
        </label>
      </div>

      {/* 비공개 발췌 영역 (원문·출력·개선안 / 레이아웃 블록) — 모델 강화 핵심 */}
      {draft.category === 'translation_ai' || draft.category === 'layout' ? (
        <div className="fb-priv-box">
          <div className="fb-priv-head">
            <label className="check">
              <input
                type="checkbox"
                checked={draft.includeExcerpt}
                onChange={(e) => setDraft({ ...draft, includeExcerpt: e.target.checked })}
              />
              <strong>
                <IconLock /> {t('fb.ex.attach')}
              </strong>
            </label>
            <span className="fb-muted">{t('fb.ex.note')}</span>
          </div>

          {draft.includeExcerpt ? (
            <div className="fb-excerpt-grid">
              <label className="fb-field">
                <span>{t('fb.ex.source')}</span>
                <textarea
                  rows={3}
                  placeholder={t('fb.ex.sourcePh')}
                  value={draft.sourceText}
                  onChange={(e) => setDraft({ ...draft, sourceText: e.target.value })}
                />
              </label>
              <label className="fb-field">
                <span>{t('fb.ex.output')}</span>
                <textarea
                  rows={3}
                  placeholder={t('fb.ex.outputPh')}
                  value={draft.modelOutput}
                  onChange={(e) => setDraft({ ...draft, modelOutput: e.target.value })}
                />
              </label>
              {draft.category === 'translation_ai' ? (
                <label className="fb-field fb-span-2">
                  <span>{t('fb.ex.correction')}</span>
                  <textarea
                    rows={2}
                    placeholder={t('fb.ex.correctionPh')}
                    value={draft.userCorrection}
                    onChange={(e) => setDraft({ ...draft, userCorrection: e.target.value })}
                  />
                </label>
              ) : null}
            </div>
          ) : null}

          {draft.category === 'layout' ? (
            <div className="fb-layout-opt">
              <label className="check">
                <input
                  type="checkbox"
                  checked={draft.includeLayout}
                  onChange={(e) => setDraft({ ...draft, includeLayout: e.target.checked })}
                />
                <span>{t('fb.ex.layout')}</span>
              </label>
              <label className="fb-inline-page">
                <span>{t('fb.ex.page')}</span>
                <input
                  type="number"
                  min={1}
                  max={9999}
                  placeholder={t('fb.ex.pagePh')}
                  value={draft.page}
                  onChange={(e) => setDraft({ ...draft, page: e.target.value })}
                />
              </label>
            </div>
          ) : null}
        </div>
      ) : null}

      {/* 스크린샷 첨부 (비공개 Storage) */}
      <div className="fb-attach-box">
        <div className="fb-attach-top">
          <span>
            <IconImage /> {t('fb.att.label')(MAX_ATTACHMENTS, C)}
          </span>
          <input
            ref={fileRef}
            type="file"
            accept="image/png,image/jpeg,image/webp"
            hidden
            onChange={(e) => {
              const f = e.target.files?.[0]
              if (f) void uploadImageFile(f)
              e.target.value = ''
            }}
          />
          <button
            type="button"
            className="btn small"
            disabled={uploading || draft.attachments.length >= MAX_ATTACHMENTS}
            onClick={() => fileRef.current?.click()}
          >
            {uploading ? t('fb.att.uploading') : t('fb.att.pick')}
          </button>
        </div>
        {draft.attachments.length ? (
          <div className="fb-thumbs">
            {draft.attachments.map((a) => (
              <div key={a.path} className="fb-thumb">
                {previews[a.path] ? <img src={previews[a.path]} alt={t('fb.att.alt')} /> : <span>{t('fb.att.attached')}</span>}
                <button
                  type="button"
                  className="fb-thumb-x"
                  aria-label={t('fb.att.remove')}
                  onClick={() => setDraft((d) => ({ ...d, attachments: d.attachments.filter((x) => x.path !== a.path) }))}
                >
                  <IconClose />
                </button>
              </div>
            ))}
          </div>
        ) : null}
      </div>

      {/* 작성자 · 공개 범위 · 동의 · 자동 수집 메타데이터 미리보기 */}
      <div className="fb-sec fb-meta-sec">
        <div className="fb-row-2">
          <label className="fb-field">
            <span>{t('fb.f.alias')}</span>
            <input
              type="text"
              maxLength={40}
              placeholder={t('fb.anon')}
              value={draft.authorAlias}
              onChange={(e) => setDraft({ ...draft, authorAlias: e.target.value })}
            />
          </label>
          <div className="fb-field">
            <span>{t('fb.f.visibility')}</span>
            <div className="fb-chips">
              <button
                type="button"
                className={'fb-chip-btn' + (draft.visibility === 'public' ? ' on' : '')}
                onClick={() => setDraft({ ...draft, visibility: 'public' })}
              >
                {t('fb.vis.public')}
              </button>
              <button
                type="button"
                className={'fb-chip-btn' + (draft.visibility === 'private' ? ' on' : '')}
                onClick={() => setDraft({ ...draft, visibility: 'private' })}
              >
                <IconLock /> {t('fb.vis.private')}
              </button>
            </div>
          </div>
        </div>

        <label className="check fb-consent">
          <input
            type="checkbox"
            checked={draft.consentTraining}
            onChange={(e) => setDraft({ ...draft, consentTraining: e.target.checked })}
          />
          <span>{t('fb.consent')}</span>
        </label>

        <div className="fb-auto-meta">
          <button type="button" className="fb-link-btn" onClick={() => setMetaOpen((v) => !v)}>
            {metaOpen ? '▾' : '▸'} {t('fb.metaPreview')(metaRows.length)}
          </button>
          {metaOpen ? (
            <dl className="fb-meta-dl">
              {metaRows.map(([k, v]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd>{v}</dd>
                </div>
              ))}
            </dl>
          ) : null}
        </div>
      </div>

      {formErr ? <div className="fb-form-err">{formErr}</div> : null}

      <div className="fb-compose-foot">
        <button type="button" className="btn" onClick={() => setView('list')}>
          {t('fb.cancel')}
        </button>
        <button type="button" className="btn primary" disabled={submitting || uploading} onClick={() => void submitPost()}>
          {submitting ? t('fb.submitting') : t('fb.submit')}
        </button>
      </div>
    </div>
  )
}
