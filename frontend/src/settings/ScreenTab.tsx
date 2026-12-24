// 설정 창의 탭: 화면(언어, 밝게·어둡게, 읽기 화면)
import { useState } from 'react'
import { t } from '../i18n'
import { LanguageSelector } from '../shared/LanguageSelector'
import { LINK_PREVIEW_PREF } from '../reader/linkpreview'
import { getThemePref, pref as readPref, setPref as savePref, setThemePref, type ThemePref } from '../shared/theme'
import type { Ctx } from './ctx'
import { Row } from './parts'

export function ScreenTab({ c }: { c: Ctx }) {
  const [pref, setP] = useState<ThemePref>(getThemePref)
  const [link, setLink] = useState(() => readPref(LINK_PREVIEW_PREF, '1') === '1')
  const [font, setFont] = useState(() => (readPref('pl.font', 'sans') === 'serif' ? 'serif' : 'sans'))
  const [pin, setPin] = useState(() => readPref('pl.barPin', '0') === '1')
  // 번역 글꼴·막대 늘 보이기는 열려 있는 읽기 화면(이 창 밑)에도 바로 맞춘다(Reader가 'pl-prefs'를 듣는다)
  const saveReader = (k: string, v: string) => {
    savePref(k, v)
    window.dispatchEvent(new Event('pl-prefs'))
    c.notify({ text: t('c.saved') })
  }
  const apple = /Mac|iPhone|iPad/.test(navigator.userAgent) // 지금 보고 있는 기기(맥·아이폰·아이패드)
  const opts: [ThemePref, string, string][] = [
    ['light', t('set.screen.light'), t('set.screen.lightHint')],
    ['dark', t('set.screen.dark'), t('set.screen.darkHint')],
    ['system', apple ? t('set.screen.systemApple') : t('set.screen.systemWin'), apple ? t('set.screen.systemAppleHint') : t('set.screen.systemWinHint')],
  ]
  return (
    <>
      <section className="st-sec" aria-labelledby="h-lang">
        <h2 className="st-h" id="h-lang">
          {t('lang.label')}
        </h2>
        <LanguageSelector className="st-lang" />
      </section>
      <section className="st-sec" aria-labelledby="h-theme">
        <h2 className="st-h" id="h-theme">
          {t('set.screen.theme')}
        </h2>
        <div className="st-opts three" role="radiogroup" aria-labelledby="h-theme">
          {opts.map(([v, label, hint]) => (
            <label key={v} className={'st-opt theme' + (pref === v ? ' on' : '')}>
              <span className={'sw ' + v} aria-hidden="true">
                <i />
              </span>
              <span className="st-opt-row">
                <input
                  type="radio"
                  name="st-theme"
                  checked={pref === v}
                  onChange={() => {
                    setP(v)
                    setThemePref(v)
                    c.notify({ text: t('c.saved') })
                  }}
                />
                <span className="st-opt-text">
                  <b>{label}</b>
                  <span>{hint}</span>
                </span>
              </span>
            </label>
          ))}
        </div>
        <p className="st-foot">{t('set.screen.themeFoot')}</p>
      </section>
      <section className="st-sec" aria-labelledby="h-read">
        <h2 className="st-h" id="h-read">
          {t('set.screen.reader')}
        </h2>
        <div className="st-list">
          <Row
            cls="inline"
            label={t('set.screen.link')}
            lid="l-link"
            desc={t('set.screen.linkDesc')}
            ctl={
              <label className="check switch">
                <input
                  type="checkbox"
                  role="switch"
                  aria-labelledby="l-link"
                  checked={link}
                  onChange={(e) => {
                    setLink(e.target.checked)
                    savePref(LINK_PREVIEW_PREF, e.target.checked ? '1' : '0')
                    c.notify({ text: t('c.saved') })
                  }}
                />
              </label>
            }
          />
          <Row
            cls="inline"
            label={t('set.screen.font')}
            lid="l-font"
            desc={t('set.screen.fontDesc')}
            ctl={
              <div className="font-toggle" role="group" aria-labelledby="l-font">
                {(
                  [
                    ['sans', t('set.screen.sans')],
                    ['serif', t('set.screen.serif')],
                  ] as const
                ).map(([v, label]) => (
                  <button
                    key={v}
                    type="button"
                    className={(font === v ? 'on ' : '') + v}
                    aria-pressed={font === v}
                    onClick={() => {
                      setFont(v)
                      saveReader('pl.font', v)
                    }}
                  >
                    {label}
                  </button>
                ))}
              </div>
            }
          />
          <Row
            cls="inline"
            label={t('set.screen.pin')}
            lid="l-pin"
            desc={t('set.screen.pinDesc')}
            ctl={
              <label className="check switch">
                <input
                  type="checkbox"
                  role="switch"
                  aria-labelledby="l-pin"
                  checked={pin}
                  onChange={(e) => {
                    setPin(e.target.checked)
                    saveReader('pl.barPin', e.target.checked ? '1' : '0')
                  }}
                />
              </label>
            }
          />
        </div>
      </section>
    </>
  )
}
