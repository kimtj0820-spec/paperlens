// 화면 언어 고르기. 받는 값 없이 어디에든 넣을 수 있다(서재 위 막대, 설정, 랜딩 화면 머리글 등).
// 고르면 바로 화면 언어를 바꾸고 서버 설정(uiLanguage)에 저장한다. 브라우저 기본 고르기 상자라 자판·터치로도 된다.
import { IconGlobe } from './icons'
import { LANGS, setLang, t, useLang, isLang } from '../i18n'

const nameOf = (code: string) => LANGS.find((l) => l.code === code)?.name ?? code

type Props = {
  /** 감싸는 칸에 더할 class(놓는 자리에 맞춘 모양) */
  className?: string
  /** 아이콘만 보이게(좁은 머리글). 고르는 상자는 그대로 열린다 */
  compact?: boolean
}

export function LanguageSelector({ className, compact }: Props) {
  const lang = useLang()
  const name = LANGS.find((l) => l.code === lang)?.name ?? lang
  return (
    <label className={'lang-sel' + (compact ? ' compact' : '') + (className ? ' ' + className : '')} title={t('lang.title')}>
      <IconGlobe />
      {compact ? null : <span className="lang-sel-name">{name}</span>}
      <select
        value={lang}
        aria-label={t('lang.label')}
        onChange={(e) => {
          const v = e.target.value
          if (isLang(v)) setLang(v)
        }}
      >
        {LANGS.map((l) => (
          <option key={l.code} value={l.code} lang={l.code}>
            {l.name}
          </option>
        ))}
      </select>
    </label>
  )
}

/** AI 출력 언어 고르기(설정 'AI 연결' 탭, 읽기 화면 위 띠). value는 설정값('auto' 또는 언어 코드), 고르면 onPick(저장은 부른 쪽이).
 *  short: 이름 대신 언어 코드(KO·EN)만(좁은 막대). note: 마우스를 올리면 함께 보일 말 */
export function OutputLanguageSelector({ value, onPick, className, short, note }: { value: string; onPick: (v: string) => void; className?: string; short?: boolean; note?: string }) {
  const lang = useLang()
  const cur = isLang(value) ? value : lang
  return (
    <label className={'lang-sel out-sel' + (className ? ' ' + className : '')} title={t('out.title') + (note ? '\n' + note : '')}>
      <IconGlobe />
      <span className="lang-sel-name">{short ? cur.toUpperCase() : isLang(value) ? nameOf(cur) : t('out.auto')(nameOf(lang))}</span>
      <select value={isLang(value) ? value : 'auto'} aria-label={t('out.label')} onChange={(e) => onPick(e.target.value)}>
        <option value="auto">{t('out.auto')(nameOf(lang))}</option>
        {LANGS.map((l) => (
          <option key={l.code} value={l.code} lang={l.code}>
            {l.name}
          </option>
        ))}
      </select>
    </label>
  )
}
