// 위 띠의 '읽던 곳으로'(참조·근거를 눌러 옮겨 간 뒤)
// 위 띠의 제목 옆에 보인다(읽는 자리를 덮지 않는다. 휴대폰은 제목 자리에)
import { t } from '../i18n'
import { IconBack, IconClose } from '../shared/icons'
import { scHint } from '../shared/shortcuts'

export function BackBar({ backStack, goBack, setBackStack }: { backStack: { label: number }[]; goBack: () => void; setBackStack: (v: []) => void }) {
  return (
    <div className="xref-back" role="group" aria-label={t('rd.backGroup')}>
      <button
        className="btn small"
        data-sc="back"
        onClick={goBack}
        aria-label={t('rd.backAria')(backStack[backStack.length - 1].label)}
        title={t('rd.backTitle') + scHint('back')}
      >
        {/* 폰에서는 '← p.3'만(위 띠가 넘치지 않게) */}
        <IconBack /> <span className="r3-ph-hide">{t('rd.backTo')} (</span>p.{backStack[backStack.length - 1].label}
        <span className="r3-ph-hide">)</span>
      </button>
      <button className="btn icon small" onClick={() => setBackStack([])} aria-label={t('c.close')} title={t('c.close')}>
        <IconClose />
      </button>
    </div>
  )
}
