// '읽던 곳으로'(참조·근거를 눌러 옮겨 간 뒤): 옮겨 간 곳 옆에 떠서 스크롤·확대를 따라간다. 자리 셈은 backspot.ts
import { useLayoutEffect, useRef } from 'react'
import { t } from '../i18n'
import { IconBack, IconClose } from '../shared/icons'
import { scHint } from '../shared/shortcuts'
import { placeBack, type BackSpot } from './backspot'

const EDGE = 4 // 칸 가장자리와의 틈
const DOCK_GAP = 8 // 아래 도구막대와의 틈
const RETRY_MS = 200 // 옮겨 간 쪽의 글자 층이 그려지기를 기다려 다시 재는 간격과 횟수
const RETRIES = 30

type Props = { backStack: { label: number }[]; goBack: () => void; setBackStack: (v: []) => void; locate: () => BackSpot | null }

export function BackBar({ backStack, goBack, setBackStack, locate }: Props) {
  const top = backStack[backStack.length - 1]
  const box = useRef<HTMLDivElement>(null)
  const find = useRef(locate)
  find.current = locate
  const tries = useRef(0)
  const soon = useRef(() => {})
  useLayoutEffect(() => {
    const el = box.current!
    const body = el.parentElement!
    let raf = 0
    let timer: any = 0
    const put = () => {
      raf = 0
      const s = find.current()
      if (!s) return
      // 아래 도구막대가 숨어 있어도 그 자리는 비워 둔다(막대가 나올 때 단추가 움직이지 않게)
      const dock = body.querySelector('.r3-dock')!.getBoundingClientRect().bottom - body.querySelector<HTMLElement>('.r3-pill')!.offsetHeight
      const pane = { left: s.pane.left + EDGE, top: s.pane.top + EDGE, right: s.pane.right - EDGE, bottom: Math.min(s.pane.bottom - EDGE, dock - DOCK_GAP) }
      const { x, y } = placeBack(s.target, s.blocks, pane, { w: el.offsetWidth, h: el.offsetHeight })
      const b = body.getBoundingClientRect()
      el.style.transform = `translate(${Math.round(x - b.left)}px, ${Math.round(y - b.top)}px)`
      if (s.exact || tries.current++ >= RETRIES) return
      clearTimeout(timer)
      timer = setTimeout(soon.current, RETRY_MS)
    }
    // 스크롤·크기 변화마다, 한 화면에 한 번만
    soon.current = () => {
      raf ||= requestAnimationFrame(put)
    }
    const again = () => soon.current()
    put()
    body.addEventListener('scroll', again, { capture: true, passive: true })
    body.addEventListener('load', again, true) // 번역 칸의 그림이 늦게 오면 글이 밀린다
    const ro = new ResizeObserver(again)
    ;[el, ...body.querySelectorAll('.pane-main .pdf-container, .pane-main .pdfViewer, .tp-scroll')].forEach((e) => ro.observe(e))
    return () => {
      cancelAnimationFrame(raf)
      clearTimeout(timer)
      body.removeEventListener('scroll', again, true)
      body.removeEventListener('load', again, true)
      ro.disconnect()
    }
  }, [])
  // 읽기 화면이 다시 그려지면(보기 바꾸기, 원문 보기, 한 번 돌아가기) 다시 잰다
  useLayoutEffect(() => {
    tries.current = 0
  }, [top])
  useLayoutEffect(() => soon.current())

  return (
    <div className="back-float" ref={box}>
      <div className="xref-back" role="group" aria-label={t('rd.backGroup')}>
        <button className="btn small" data-sc="back" onClick={goBack} aria-label={t('rd.backAria')(top.label)} title={t('rd.backTitle') + scHint('back')}>
          {/* 폰에서는 '← p.3'만 */}
          <IconBack /> <span className="r3-ph-hide">{t('rd.backTo')} (</span>p.{top.label}
          <span className="r3-ph-hide">)</span>
        </button>
        <button className="btn icon small" onClick={() => setBackStack([])} aria-label={t('c.close')} title={t('c.close')}>
          <IconClose />
        </button>
      </div>
    </div>
  )
}
