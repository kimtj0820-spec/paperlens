import { enCommon } from './en/common'
import { enDemo } from './en/demo'
import { enFeatures } from './en/features'
import { enFeedback } from './en/feedback'
import { enGuide } from './en/guide'
import { enLanding } from './en/landing'
import { enLibrary } from './en/library'
import { enPanes } from './en/panes'
import { enReader } from './en/reader'
import { enSettings } from './en/settings'
import { enSite } from './en/site'
import type { ko } from './ko'

export const en: typeof ko = {
  'lang.label': 'Language',
  'lang.title': 'Choose the display language',
  'out.label': 'AI output language',
  'out.title': 'The language the AI writes translations, summaries and answers in',
  'out.auto': (name: string) => `Same as display (${name})`,
  'out.hint': 'Translations and summaries are kept separately for each language, so switching keeps what you already made. For papers written in the chosen language, translation is hidden and only summaries, explanations and answers use that language.',
  'out.noTranslate': 'This paper is already in this language, so translation is hidden',
  'out.noTranslateWeb': 'This paper is already in your AI output language, so translation is hidden. To translate it, pick another language in the language menu at the top.',
  ...enCommon,
  ...enSettings,
  ...enLibrary,
  ...enReader,
  ...enPanes,
  ...enDemo,
  ...enFeedback,
  ...enGuide,
  ...enLanding,
  ...enSite,
  ...enFeatures,
}
