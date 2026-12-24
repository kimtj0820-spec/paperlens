// 대화의 답 하나(근거 칩)와 그 아래 알림
import { useMemo } from 'react'
import { t } from '../i18n'
import { renderAnswer, type MultiLookup } from '../shared/markdown'
import type { Chat, ChatContext } from '../shared/types'
import { paperHash } from './common'

/** 근거 표시 → 쪽, 글, 논문, 열 주소, 짧은 이름. 저장된 답은 payload.cites, 쓰는 중인 답은 start 때 받은 쪽 번호(pages) */
function lookupFor(chat: Chat, payload: any, pages: Record<string, Record<string, number>>, names: Record<number, string>): MultiLookup {
  return (n, seg) => {
    const paper = chat.papers.find((x) => x.n === n)
    if (!paper) return null
    const saved = payload?.cites?.[`${n}:${seg}`] as [number, string] | undefined
    const page = saved?.[0] ?? pages[String(n)]?.[seg]
    if (!page) return null
    return { page, text: saved?.[1] || '', title: paper.title, href: paper.missing ? null : paperHash(paper.id, seg, chat.id), who: names[n] || `P${n}` }
  }
}

export function Answer({ md, payload, chat, pages, names }: { md: string; payload: any; chat: Chat; pages: Record<string, Record<string, number>>; names: Record<number, string> }) {
  const html = useMemo(() => renderAnswer(md, [], undefined, lookupFor(chat, payload, pages, names)), [md, payload, chat, pages, names])
  return <div className="answer" dangerouslySetInnerHTML={{ __html: html }} />
}

/** 답을 만들 때 본문을 다 넣지 못한 논문 알림 */
export function ContextNote({ ctx, names }: { ctx: ChatContext[] | undefined; names: Record<number, string> }) {
  const all = ctx || []
  const part = all.filter((c) => c.text === 'partial').map((c) => c.n)
  const none = all.filter((c) => c.text === 'none').map((c) => c.n)
  if (!part.length && !none.length) return null
  const list = (ns: number[]) => (ns.length > 1 && ns.length === all.length ? t('mc.ctx.all')(ns.length) : ns.map((n) => names[n] || `P${n}`).join(', '))
  return (
    <span className="mc-a-ctx" title={t('mc.ctx.title')}>
      {[part.length ? t('mc.ctx.part')(list(part)) : '', none.length ? t('mc.ctx.none')(list(none)) : ''].filter(Boolean).join(' · ')}
    </span>
  )
}
