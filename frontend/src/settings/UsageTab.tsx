// 설정 창의 탭: 사용량(구독 한도, 작업별 표)
import { useEffect, useState } from 'react'
import { fmtUsd, get } from '../shared/api'
import { locale, t } from '../i18n'
import type { Ctx } from './ctx'
import { Meters, ReadFailed } from './parts'
import { TASK_ORDER, taskName } from './tasks'

type UsageItem = { task: string; model: string; input: number; output: number; cacheWrite: number; cacheRead: number; costUsd: number; calls: number }
/** 사용량 표의 모델 이름: 별칭은 '(최신)', 'claude-sonnet-5-5'는 'Sonnet 5.5' */
function friendlyModel(id: string) {
  const alias: Record<string, string> = { sonnet: 'Sonnet', opus: 'Opus', haiku: 'Haiku', fable: 'Fable' }
  if (alias[id]) return t('set.usage.latest')(alias[id])
  const m = /^claude-([a-z]+)-(\d+)-(\d+)/.exec(id)
  return m ? `${m[1][0].toUpperCase()}${m[1].slice(1)} ${m[2]}.${m[3]}` : id || '-'
}
/** 토큰 수: 한국어는 1만이 넘으면 '만' 단위, 영어는 K·M(정확한 수는 마우스를 올리면) */
const tok = (n: number) => t('set.usage.tok')(n)
const fmtN = (n: number) => n.toLocaleString(locale())
export function UsageTab({ c }: { c: Ctx }) {
  const { view } = c
  const [usage, setUsage] = useState<{ items: UsageItem[]; totalCostUsd: number } | null>(null)
  const [readErr, setReadErr] = useState('')
  const read = () => {
    setReadErr('')
    get('/api/usage').then(setUsage, (e) => setReadErr(e.message))
  }
  useEffect(read, [])
  const cc = view.settings.engine !== 'api'
  const rl = view.engineStatus?.rateLimit
  const ready = !!view.engineStatus?.ready
  const items = usage?.items || []
  const anyCost = items.some((u) => u.costUsd > 0)
  const known = new Set<string>(TASK_ORDER)
  const groups = [...TASK_ORDER.map((k): [string, string] => [k, taskName(k)]), ...[...new Set(items.map((u) => u.task))].filter((x) => !known.has(x)).map((x): [string, string] => [x, x])]
  const inp = (u: UsageItem) => u.input + u.cacheWrite + u.cacheRead
  const sum = { calls: 0, inp: 0, out: 0 }
  for (const u of items) {
    sum.calls += u.calls
    sum.inp += inp(u)
    sum.out += u.output
  }
  return (
    <>
      <section className="st-sec" aria-labelledby="h-limit">
        <h2 className="st-h" id="h-limit">
          {cc ? t('set.usage.subLimit') : t('set.usage.apiCost')}
        </h2>
        {!cc ? (
          <p className="st-foot flush">{t('set.usage.apiCostNote')(<b key="b">{usage ? fmtUsd(usage.totalCostUsd) : '…'}</b>)}</p>
        ) : rl && (rl.fiveHour || rl.sevenDay) ? (
          <Meters rl={rl} flat />
        ) : (
          <p className="st-foot flush">
            {ready ? t('set.usage.noLimitYet') : t('set.usage.noLimitOffline')}{' '}
            {ready ? null : (
              <a
                href="#/settings/ai"
                onClick={(e) => {
                  e.preventDefault()
                  c.onTab('ai')
                }}
              >
                {t('set.usage.setupAi')}
              </a>
            )}
          </p>
        )}
      </section>
      <section className="st-sec" aria-labelledby="h-tbl">
        <h2 className="st-h" id="h-tbl">
          {t('set.usage.byTask')}<span className="st-h-end st-h-note">{t('set.usage.byTaskNote')}</span>
        </h2>
        {readErr ? (
          <ReadFailed text={t('set.usage.readFailed')(readErr)} onRetry={read} />
        ) : !usage ? (
          <p className="st-foot flush">{t('c.loading')}</p>
        ) : !items.length ? (
          <p className="st-foot flush">{t('set.usage.none')}</p>
        ) : (
          <>
            <div className="st-usage-wrap">
            <table className="st-usage">
              <thead>
                <tr>
                  <th scope="col">{t('set.usage.colTask')}</th>
                  <th scope="col">{t('set.usage.colModel')}</th>
                  <th scope="col">{t('set.usage.colCalls')}</th>
                  <th scope="col">{t('set.usage.colIn')}</th>
                  <th scope="col">{t('set.usage.colOut')}</th>
                  {anyCost ? <th scope="col">{t('set.usage.colCost')}</th> : null}
                </tr>
              </thead>
              {groups.map(([task, name]) => {
                const rows = items.filter((u) => u.task === task).sort((a, b) => b.calls - a.calls)
                if (!rows.length) return null
                return (
                  <tbody key={task}>
                    {rows.map((u, i) => (
                      <tr key={u.model + i}>
                        <td className={'task' + (task === 'glossary' ? ' old' : '')}>{i ? '' : name}</td>
                        <td className="model">{friendlyModel(u.model)}</td>
                        <td>{fmtN(u.calls)}</td>
                        <td title={fmtN(inp(u))}>{tok(inp(u))}</td>
                        <td title={fmtN(u.output)}>{tok(u.output)}</td>
                        {anyCost ? <td>{u.costUsd ? fmtUsd(u.costUsd) : t('set.usage.sub')}</td> : null}
                      </tr>
                    ))}
                  </tbody>
                )
              })}
              <tfoot>
                <tr>
                  <td>{t('set.usage.total')}</td>
                  <td />
                  <td>{fmtN(sum.calls)}</td>
                  <td title={fmtN(sum.inp)}>{tok(sum.inp)}</td>
                  <td title={fmtN(sum.out)}>{tok(sum.out)}</td>
                  {anyCost ? <td>{fmtUsd(usage.totalCostUsd)}</td> : null}
                </tr>
              </tfoot>
            </table>
            </div>
            <p className="st-foot">
              {anyCost ? t('set.usage.footCost') : t('set.usage.footSub')}
              {t('set.usage.footInput')}
              {cc ? t('set.usage.footCc') : ''}
            </p>
          </>
        )}
      </section>
    </>
  )
}
