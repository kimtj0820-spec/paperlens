// 설정 창의 탭: 모델(작업마다 모델과 effort, 묶음 크기·동시 개수)
import { useEffect, useState } from 'react'
import { get } from '../shared/api'
import { locale, t } from '../i18n'
import type { Engine } from '../shared/types'
import type { Ctx } from './ctx'
import { Field, Result, Row } from './parts'
import { taskName, TASKS } from './tasks'

const efforts = () => [
  ['', t('set.effort.default')],
  ['low', t('set.effort.low')],
  ['medium', 'medium'],
  ['high', 'high'],
  ['xhigh', 'xhigh'],
  ['max', t('set.effort.max')],
]

export function ModelTab({ c }: { c: Ctx }) {
  const { view, draft, save } = c
  const engine = (draft.engine || 'claude_code') as Engine
  const [models, setModels] = useState<{ id: string; name: string }[] | null>(null)
  const [modelErr, setModelErr] = useState<string | null>(null)
  const [numMsg, setNumMsg] = useState<string | null>(null)
  useEffect(() => {
    get<{ models: { id: string; name: string }[]; error?: string }>('/api/models')
      .then((r) => {
        setModels(r.models || [])
        setModelErr(r.error || null)
      })
      .catch((e) => {
        setModels([])
        setModelErr(e.message)
      })
  }, [view.settings.engine, view.engineStatus?.ready])
  // 모델 목록을 못 받았으면(API 키 없음 등) 모델 이름을 직접 쓰는 칸. 받는 중에는 지금 값 하나만 있는 목록
  const list = models === null ? [] : models.length && engine === view.settings.engine ? models : null
  const d = view.engineDefaults[engine]
  const isDef = TASKS.every((k) => draft.models[k] === d.models[k] && (draft.effort[k] || '') === (d.effort[k] || ''))
  const label = (m: { id: string; name: string }) => m.name.replace(/^Claude /, '')
  const nameOf = (id: string) => {
    const m = list?.find((x) => x.id === id)
    return (m ? label(m) : id).replace(/ \(.*\)$/, '')
  }
  const eff = (e: string) => e || t('set.effort.default')
  const options = (current: string) => {
    const opts = (list || []).map((m) => (
      <option key={m.id} value={m.id} title={m.id}>
        {label(m)}
      </option>
    ))
    if (current && !list?.some((m) => m.id === current))
      opts.unshift(
        <option key={current} value={current}>
          {current}
        </option>,
      )
    return opts
  }
  const recommend = () => {
    const prev = { models: { ...draft.models }, effort: { ...draft.effort } }
    save({ models: { ...d.models }, effort: { ...d.effort } }, { undo: () => save(prev, { done: t('set.undone') }) })
  }
  /** 숫자 칸: 범위에만 맞추고(서버 config도 범위만 본다), 맞춘 때는 알린다 */
  const num = (k: 'batchChars' | 'concurrency', raw: string, min: number, max: number, name: string) => {
    const n = Number(raw)
    const v = Math.max(min, Math.min(max, Math.round(raw.trim() && Number.isFinite(n) ? n : min)))
    const fmt = (x: number) => x.toLocaleString(locale())
    setNumMsg(v !== n ? t('set.model.clamped')(name, fmt(min), fmt(max), fmt(v)) : null)
    if (v !== draft.translation[k]) save({ translation: { [k]: v } })
    return String(v)
  }
  return (
    <>
      <section className="st-sec" aria-labelledby="h-tasks">
        <h2 className="st-h" id="h-tasks">
          {t('set.model.perTask')}
          <span className="st-h-end">
            <button
              type="button"
              className="btn small ghost"
              disabled={isDef}
              onClick={recommend}
              title={TASKS.map((k) => `${taskName(k)} ${nameOf(d.models[k])}·${eff(d.effort[k])}`).join(', ')}
            >
              {t('set.model.recommend')}
            </button>
          </span>
        </h2>
        <div className="st-list">
          {TASKS.map((tk) => (
            <Row
              key={tk}
              cls="model"
              label={taskName(tk)}
              desc={t(`set.taskHint.${tk}`)}
              ctl={
                <>
                  {list ? (
                    <select className="model" value={draft.models[tk]} onChange={(e) => save({ models: { [tk]: e.target.value } })} aria-label={t('set.model.modelAria')(taskName(tk))}>
                      {options(draft.models[tk])}
                    </select>
                  ) : (
                    <Field
                      type="text"
                      className="model"
                      spellCheck={false}
                      aria-label={t('set.model.modelAria')(taskName(tk))}
                      value={draft.models[tk] || ''}
                      onSave={(v) => {
                        const x = v.trim()
                        save({ models: { [tk]: x } })
                        return x
                      }}
                    />
                  )}
                  <select className="effort" value={draft.effort[tk] || ''} onChange={(e) => save({ effort: { [tk]: e.target.value } })} aria-label={`${taskName(tk)} effort`}>
                    {efforts().map(([v, l]) => (
                      <option key={v} value={v}>
                        {l}
                      </option>
                    ))}
                  </select>
                </>
              }
            />
          ))}
        </div>
        {modelErr && view.engineStatus?.ready ? <Result r={{ kind: 'err', text: t('set.model.listFailed')(modelErr) }} /> : null}
        <p className="st-foot">
          {engine === 'claude_code' ? t('set.model.ccNote') : ''}
          {t('set.model.fixedNote')}
        </p>
      </section>
      <details className="st-adv">
        <summary>
          {t('set.advanced')} <span className="muted">{t('set.model.advSub')}</span>
        </summary>
        <div className="st-list">
          <Row
            cls="inline"
            label={t('set.model.batch')}
            lid="l-batch"
            desc={t('set.model.batchDesc')}
            ctl={
              <span className="st-num">
                <Field
                  type="number"
                  min={800}
                  max={12000}
                  step={200}
                  aria-labelledby="l-batch"
                  value={String(draft.translation.batchChars)}
                  onSave={(v) => num('batchChars', v, 800, 12000, t('set.model.batch'))}
                />
                {t('set.model.chars')}
              </span>
            }
          />
          <Row
            cls="inline"
            label={t('set.model.conc')}
            lid="l-conc"
            desc={t('set.model.concDesc')}
            ctl={
              <span className="st-num">
                <Field
                  type="number"
                  min={1}
                  max={8}
                  step={1}
                  aria-labelledby="l-conc"
                  value={String(draft.translation.concurrency)}
                  onSave={(v) => num('concurrency', v, 1, 8, t('set.model.conc'))}
                />
                {t('set.model.count')}
              </span>
            }
          />
        </div>
        {numMsg ? <p className="st-foot warn">{numMsg}</p> : null}
      </details>
    </>
  )
}
