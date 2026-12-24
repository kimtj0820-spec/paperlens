// 대화창 오른쪽의 '관련 논문' 칸: 서재에서 찾은 것, 바깥에서 찾아 가져오기
import { locale, t } from '../i18n'
import { IconClose, IconPlus, IconSearch } from '../shared/icons'
import type { FoundPaper, RelatedPaper } from '../shared/types'

/** 찾은 것과 찾는 말은 ChatRoom이 갖고 있다(칸을 닫았다 열어도 남게) */
type Props = {
  setRelOpen: (on: boolean) => void
  related: { library: RelatedPaper[]; query: string } | null
  openPaper: (pid: string) => void
  changePapers: (body: { add?: string[]; remove?: string[] }) => void
  busy: boolean
  query: string
  setQuery: (q: string) => void
  search: () => void
  searching: boolean
  searchError: string | null
  found: FoundPaper[] | null
  /** 바깥 논문 가져오기(주소별) */
  imported: Record<string, { busy?: boolean; pid?: string; error?: string }>
  /** 이미 대화에 든 논문 */
  inChat: Set<string>
  importPdf: (f: FoundPaper) => void
}

export function RelatedPanel({ setRelOpen, related, openPaper, changePapers, busy, query, setQuery, search, searching, searchError, found, imported, inChat, importPdf }: Props) {
  return (
    <aside className="mc-related" aria-label={t('mc.rel.title')}>
      <div className="mc-related-head">
        <b>{t('mc.rel.title')}</b>
        <button className="btn icon small ghost" onClick={() => setRelOpen(false)} aria-label={t('c.close')} title={t('c.close')}>
          <IconClose />
        </button>
      </div>
      <h4>{t('mc.rel.lib')}</h4>
      {!related ? (
        <div className="job-line">
          <span className="spinner" /> {t('mc.rel.loading')}
        </div>
      ) : !related.library.length ? (
        <p className="muted small">{t('mc.rel.none')}</p>
      ) : (
        <ul className="mc-found">
          {related.library.map((r) => (
            <li key={r.id}>
              <button className="mc-found-title" onClick={() => openPaper(r.id)} title={t('mc.rel.openTitle')}>
                {r.title}
              </button>
              {r.shared.length ? <div className="muted small">{t('mc.rel.shared')(r.shared.join(', '))}</div> : null}
              <div className="mc-found-act">
                <button className="btn small" onClick={() => changePapers({ add: [r.id] })} disabled={busy}>
                  <IconPlus /> {t('mc.rel.add')}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <h4>{t('mc.rel.web')}</h4>
      <div className="mc-search">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && !e.nativeEvent.isComposing && search()}
          placeholder={t('mc.rel.ph')}
          aria-label={t('mc.rel.aria')}
        />
        <button className="btn small primary" onClick={search} disabled={!query.trim() || searching}>
          {searching ? <span className="spinner" /> : <IconSearch />} {t('c.search')}
        </button>
      </div>
      <p className="muted tiny">{t('mc.rel.note')}</p>
      {searchError ? <p className="error-text">{searchError}</p> : null}
      {found && !found.length ? <p className="muted small">{t('mc.rel.noneFound')}</p> : null}
      {found?.length ? (
        <ul className="mc-found">
          {found.map((f, i) => {
            const st = f.pdf ? imported[f.pdf] : undefined
            const pid = f.inLibrary || st?.pid
            return (
              <li key={i}>
                {f.url ? (
                  <a className="mc-found-title" href={f.url} target="_blank" rel="noopener noreferrer">
                    {f.title}
                  </a>
                ) : (
                  <span className="mc-found-title">{f.title}</span>
                )}
                <div className="muted small">{[f.authors, f.year, f.venue, f.cited ? t('mc.rel.cited')(f.cited.toLocaleString(locale())) : ''].filter(Boolean).join(' · ')}</div>
                {f.abstract ? <div className="mc-found-abs">{f.abstract}</div> : null}
                <div className="mc-found-act">
                  {pid ? (
                    <>
                      <span className="chip">{f.inLibrary ? t('mc.rel.inLib') : t('mc.rel.added')}</span>
                      {inChat.has(pid) ? (
                        <span className="chip">{t('mc.rel.inChat')}</span>
                      ) : (
                        <button className="btn small" onClick={() => changePapers({ add: [pid] })} disabled={busy}>
                          <IconPlus /> {t('mc.rel.add')}
                        </button>
                      )}
                    </>
                  ) : f.pdf ? (
                    <button className="btn small" onClick={() => importPdf(f)} disabled={!!st?.busy} title={f.pdf}>
                      {st?.busy ? (
                        <>
                          <span className="spinner" /> {t('mc.rel.importing')}
                        </>
                      ) : (
                        t('mc.rel.import')
                      )}
                    </button>
                  ) : (
                    <span className="muted tiny">{t('mc.rel.noPdf')}</span>
                  )}
                </div>
                {st?.error ? <p className="error-text">{st.error}</p> : null}
              </li>
            )
          })}
        </ul>
      ) : null}
    </aside>
  )
}
