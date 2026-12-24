// AI 패널의 너비: 끌어서 바꾸고 이 브라우저에 기억한다
import { useEffect, useState } from 'react'
import { pref, setPref } from '../shared/theme'

export const AI_MIN_W = 300 // AI 패널을 이보다 좁게는 줄이지 않는다

export function useAiWidth(bodyRef: React.RefObject<HTMLElement | null>, tocOpen: boolean) {
  // ----- AI 패널 너비: 패널 왼쪽 끝을 끌어 바꾼다(이 브라우저에 기억, 두 번 누르면 처음 너비) -----
  // null이면 CSS의 기본 너비(--ai-w: 400px, 좁은 창 360px). 논문 칸이 너무 좁아지지 않게 창 너비에 맞춰 줄인다
  const [aiW, setAiW] = useState<number | null>(() => Number(pref('pl.aiW', '')) || null)
  const [winW, setWinW] = useState(() => window.innerWidth)
  useEffect(() => {
    const on = () => setWinW(window.innerWidth)
    window.addEventListener('resize', on)
    return () => window.removeEventListener('resize', on)
  }, [])
  useEffect(() => setPref('pl.aiW', aiW ? String(aiW) : ''), [aiW])
  const aiMax = (w: number) => Math.max(AI_MIN_W, w - (tocOpen ? 660 : 380))
  const aiWidth = aiW ? Math.min(aiW, aiMax(winW)) : null
  const curAiWidth = () => aiWidth ?? ((bodyRef.current?.querySelector('.col-ai') as HTMLElement | null)?.offsetWidth || 400)
  const startAiDrag = (e: React.PointerEvent<HTMLDivElement>) => {
    const body = bodyRef.current
    if (!body || e.button !== 0) return
    e.preventDefault()
    const handle = e.currentTarget
    handle.setPointerCapture(e.pointerId)
    const right = body.getBoundingClientRect().right
    let w = curAiWidth()
    // 끄는 동안은 화면을 다시 그리지 않고 CSS 값만 바꾼다(놓을 때 저장)
    const move = (ev: PointerEvent) => {
      w = Math.round(Math.min(aiMax(window.innerWidth), Math.max(AI_MIN_W, right - ev.clientX)))
      body.style.setProperty('--ai-w', `${w}px`)
    }
    const up = () => {
      handle.removeEventListener('pointermove', move)
      handle.removeEventListener('pointerup', up)
      handle.removeEventListener('pointercancel', up)
      body.classList.remove('ai-resizing')
      setAiW(w)
    }
    handle.addEventListener('pointermove', move)
    handle.addEventListener('pointerup', up)
    handle.addEventListener('pointercancel', up)
    body.classList.add('ai-resizing')
  }
  return { aiWidth, aiMax, curAiWidth, startAiDrag, setAiW }
}
