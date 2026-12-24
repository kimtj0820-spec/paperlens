// 읽기 화면 오른쪽 AI 패널의 틀: 탭 줄과 고른 탭의 내용(탭마다의 화면은 ai/)
import { IconClose } from '../shared/icons'
import { REPORTS } from '../release'
import { scHint } from '../shared/shortcuts'
import { t } from '../i18n'
import { ChatTab } from './ai/ChatTab'
import { InfoTab } from './ai/InfoTab'
import { SummaryTab } from './ai/SummaryTab'
import type { AiTab, Props } from './ai/props'

export function AiPanel(p: Props) {
  return (
    <div className="ai-panel">
      <div className="tabs" role="tablist">
        {(
          [
            ['summary', t('ai.tab.summary')],
            ['chat', t('ai.tab.chat')],
            ['note', t('ai.tab.note')],
            ['info', t('ai.tab.info')],
            ...(p.multi ? [['multi', t('ai.tab.multi')]] : []),
          ] as [AiTab, string][]
        ).map(([k, label]) => (
          <button key={k} role="tab" aria-selected={p.tab === k} className={'tab' + (p.tab === k ? ' on' : '')} title={label + scHint(`tab-${k}`)} onClick={() => p.setTab(k)}>
            {label}
            {k === 'info' && REPORTS && p.structure?.warnings.some((w) => w.level !== 'info') ? <span className="dot" /> : null}
          </button>
        ))}
        {/* 좁은 화면에서는 패널이 화면을 덮으므로 여기서 닫는다 */}
        <button className="tab ai-close" onClick={p.onClose} aria-label={t('ai.closePanel')} title={t('c.close')}>
          <IconClose />
        </button>
      </div>
      <div className="tab-body">
        {p.tab === 'summary' && <SummaryTab {...p} />}
        {p.tab === 'chat' && <ChatTab {...p} />}
        {p.tab === 'note' && p.notes}
        {p.tab === 'info' && <InfoTab {...p} />}
        {p.tab === 'multi' && p.multi}
      </div>
    </div>
  )
}
