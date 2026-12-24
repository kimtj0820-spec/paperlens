// '겹쳐 보기' 칸 위에 뜨는 옵션 막대: 원문 나란히·원문 보기·PDF로 저장(열고 닫기와 자리는 bottombar.ts)
import { t } from '../../i18n'
import { IconExport, IconPeekCover, IconPeekShow, IconSide } from '../../shared/icons'
import { scHint } from '../../shared/shortcuts'

export function OverlayOptions({ obRef, dualOn, onDual, ov, peekOn, onPeek, pdfReady, pdfLabel, pdfDisabled, onPdf }: {
  obRef: React.RefObject<HTMLDivElement | null>
  dualOn: boolean
  onDual: () => void
  /** 지금 겹쳐 보기인가 */
  ov: boolean
  peekOn: boolean
  onPeek: () => void
  pdfReady: File | null
  pdfLabel: string
  pdfDisabled: boolean
  onPdf: () => void
}) {
  return (
    <div className="r3-ob" id="r3-ob" ref={obRef} role="toolbar" aria-label={t('rd.obToolbar')} hidden>
      <button
        type="button"
        className={'dock-btn r3-tg o-side' + (dualOn ? ' on' : '')}
        data-sc="dual"
        aria-pressed={dualOn}
        aria-label={t('rd.dual')}
        onClick={onDual}
        title={t('rd.dualTitle') + scHint('dual')}
      >
        <IconSide />
        <span>{t('rd.dual')}</span>
      </button>
      {/* 원문 보기 ↔ 다시 덮기: 두 이름을 한 칸에 겹쳐 두어 넓은 쪽 폭으로(바뀌어도 단추·막대가 안 움직임). 겹쳐 보기에서만 */}
      <button
        type="button"
        className={'dock-btn r3-tg o-peek' + (peekOn ? ' on peeking' : '') + (ov ? '' : ' is-off')}
        data-sc="peek"
        aria-pressed={peekOn}
        aria-label={peekOn ? t('rd.cover') : t('rd.peek')}
        aria-disabled={!ov}
        tabIndex={ov ? undefined : -1}
        onMouseDown={(e) => !ov && e.preventDefault()}
        onClick={onPeek}
        title={
          ov
            ? (peekOn ? t('rd.coverTitle') : t('rd.peekTitle')) + scHint('peek')
            : t('rd.peekOff')
        }
      >
        <i className="r3-ic r3-ic-show">
          <IconPeekShow />
        </i>
        <i className="r3-ic r3-ic-cover">
          <IconPeekCover />
        </i>
        <span className="r3-swap">
          <span className="r3-sw-a">{t('rd.peek')}</span>
          <span className="r3-sw-b" aria-hidden="true">
            {t('rd.cover')}
          </span>
        </span>
      </button>
      <span className="r3-sep" aria-hidden="true" />
      <button
        type="button"
        className={'dock-btn o-pdf' + (pdfReady ? ' on' : '')}
        aria-label={pdfLabel}
        disabled={pdfDisabled}
        onClick={onPdf}
        title={pdfReady ? t('rd.pdfShareTitle') : t('rd.pdfSaveTitle')}
      >
        <IconExport />
        <span>{pdfLabel}</span>
      </button>
    </div>
  )
}
