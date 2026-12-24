// 아래 막대의 움직임: 숨기기·보이기, 한 줄에 맞추기, '겹쳐 보기' 옵션 막대, 떠 있는 막대 비키기. DOM을 직접 다룬다(막대의 JSX는 Reader.tsx)
import { t } from '../../i18n'
import { isTyping, keyOf, scAction } from '../../shared/shortcuts'
import { pref, setPref } from '../../shared/theme'
import { isTouch } from '../../shared/touch'
import type { ViewMode } from '../../shared/types'

// 아래 막대(디자인 R3 '숨는 막대'): 읽는 동안 아래로 숨기고, 필요할 때 다시 보인다. 시간·거리는 여기 한곳에
const BAR = {
  hideAfterDownPx: 32, // 아래로 이만큼 굴리면 숨김
  showAfterUpPx: 64, // 위로 이만큼 굴리면 다시 보임(조금 되읽는 정도로는 안 나옴)
  idleMs: 2500, // 마우스가 논문 위에서 이만큼 가만히 있으면 숨김
  nearPx: 72, // 아래 끝에서 이만큼 안쪽, 막대 자리 위로 마우스가 오면 보임
  nearSidePx: 48, // 막대 양옆으로 이만큼까지 '막대 자리'로 친다
  holdAfterClickMs: 1200, // 막대를 누른 뒤 이 동안은 숨기지 않음
  intentMs: 400, // 휠·손가락·키·스크롤바 끌기 뒤 이 안에 생긴 스크롤만 사람이 굴린 것으로 친다
  hintMs: 3600, // 처음 숨을 때 한 번 보이는 안내
  obOpenMs: 120, // '겹쳐 보기' 칸 위에 이만큼 머물면 옵션 막대를 연다
  obCloseMs: 300, // 칸과 옵션 막대를 둘 다 떠나고 이만큼 지나면 닫는다
}
// 막대가 한 줄에 안 들어가면 접는 차례(앞의 것부터 차례로 더해 간다). 접힌 단추는 ⋯ 메뉴로(단추는 DOM에 남아 단축키가 그대로 누른다)
const BAR_STEPS = ['c-lab', 'c-zoom', 'c-tools', 'c-more', 'c-tight', 'c-nosep', 'c-of', 'c-ai']
export const gone = (tier: number, step: string) => tier > BAR_STEPS.indexOf(step)
// 옵션 막대가 좁은 자리에 안 들어가면 이름을 빼는 차례(PDF → 원문 보기 → 원문 나란히). 뺀 이름은 말풍선·화면 읽기용 이름으로
const OB_STEPS = ['o-pdflab', 'o-peeklab', 'o-sidelab']
// 가장 긴 PDF 단추 글자(n = 쪽 수): 이 폭으로 자리를 잡아 두면 상태가 바뀌어도 옵션 막대가 안 움직인다
const pdfLong = (n: number) => t('rd.pdfMakingN')(n, n)

/** 막대 코드가 읽는 지금 상태 */
type BarLive = { pinned: boolean; tourOpen: boolean; findOpen: boolean; menu: boolean; memo: boolean; region: boolean; pages: number; closeMenu: () => void }
/** 막대에 시키는 일(Reader의 효과들이 부른다) */
export type Bar = { fit: () => void; find: (open: boolean) => void; reveal: (why: string) => void; armIdle: () => void; avoid: () => void }

/** 막대를 움직이게 하고 bar.current를 채운다. 돌려주는 함수를 부르면 모두 거둔다 */
export function mountBar({ readerRef, bodyRef, headRef, dockRef, pillRef, obRef, hintRef, viewRef, barLive, bar }: {
  readerRef: React.RefObject<HTMLElement | null>
  bodyRef: React.RefObject<HTMLElement | null>
  headRef: React.RefObject<HTMLElement | null>
  dockRef: React.RefObject<HTMLElement | null>
  pillRef: React.RefObject<HTMLElement | null>
  obRef: React.RefObject<HTMLElement | null>
  hintRef: React.RefObject<HTMLElement | null>
  viewRef: React.RefObject<ViewMode>
  barLive: React.RefObject<BarLive>
  bar: React.RefObject<Bar | null>
}) {
  const reader = readerRef.current
  const sheet = bodyRef.current
  const head = headRef.current
  const dock = dockRef.current
  const pill = pillRef.current
  const ob = obRef.current
  const hint = hintRef.current
  const segOv = pill?.querySelector<HTMLElement>('[data-sc="view-overlay"]')
  const obSide = ob?.querySelector<HTMLElement>('.o-side')
  const obPeek = ob?.querySelector<HTMLElement>('.o-peek')
  const obPdf = ob?.querySelector<HTMLButtonElement>('.o-pdf')
  if (!reader || !sheet || !head || !dock || !pill || !ob || !hint || !segOv || !obSide || !obPeek || !obPdf) return
  const live = () => barLive.current
  const coarse = isTouch()
  const offs: (() => void)[] = []
  const on = (t: EventTarget, type: string, fn: (e: any) => void, opt?: boolean | AddEventListenerOptions) => {
    t.addEventListener(type, fn, opt)
    offs.push(() => t.removeEventListener(type, fn, opt))
  }
  const room = () => {
    const cs = getComputedStyle(dock)
    return dock.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight)
  }
  let shown = true
  let holdUntil = 0
  let downAt = 0
  let keyFocus = false
  let idleTimer: any = 0
  let hintTimer: any = 0
  let pointerOverPage = false
  // 옵션 막대
  let obOpen = false
  let obTimer: any = 0
  let obHideTimer: any = 0
  let overSeg = false
  let overOb = false
  let obKb = false
  let obLeft = 0
  let obWMax = 0
  let tapClosedOb = false
  let segDown: { type: string; ov: boolean } | null = null

  // ---- 한 줄에 맞추기: BAR_STEPS를 하나씩 더 접어 보고, 들어가는 첫 단계에서 멈춘다 ----
  const setTier = (t: number) => {
    BAR_STEPS.forEach((c, i) => pill.classList.toggle(c, t > i))
    pill.dataset.tier = String(t)
  }
  const fit = () => {
    const w = room()
    const finding = pill.classList.contains('finding')
    pill.classList.remove('finding')
    let t = 0
    for (; t < BAR_STEPS.length; t++) {
      setTier(t)
      if (pill.scrollWidth <= w + 0.5) break
    }
    setTier(t)
    pill.classList.toggle('finding', finding)
    // 보기 방식 칸은 너비가 글자만큼이라 남색 잉크의 자리·너비를 직접 맞춘다(미끄러지는 움직임은 CSS)
    const cur = pill.querySelector<HTMLElement>('.seg-control button.on')
    const ink = pill.querySelector<HTMLElement>('.seg-ink')
    if (cur && ink && cur.offsetParent) {
      ink.style.width = cur.offsetWidth + 'px'
      ink.style.transform = `translateX(${cur.offsetLeft}px)`
    }
  }

  // ---- 숨기기 · 보이기 ----
  const isHeld = () => {
    const s = live()
    if (s.pinned || s.tourOpen) return 'pin'
    if (Date.now() < holdUntil) return 'recent-click'
    if (s.findOpen) return 'search'
    if (s.menu) return 'menu'
    if (obOpen) return 'options'
    if (pill.matches(':hover') && !coarse) return 'hover'
    // 키(Tab)로 들어온 초점만: 마우스로 누른 단추에 남은 초점은 숨기기를 막지 않는다(그건 누른 뒤 BAR.holdAfterClickMs로 충분)
    if (keyFocus && pill.contains(document.activeElement)) return 'focus'
    return ''
  }
  const setShown = (v: boolean, why: string, force = false) => {
    if (!v && !force && isHeld()) return
    if (v === shown) return
    if (!v) closeOb(true) // 막대가 숨으면 옵션 막대도 같이
    shown = v
    reader.dataset.bar = v ? 'shown' : 'hidden'
    reader.dataset.barWhy = why
    if (v) hideHint()
    else maybeHint()
  }
  const reveal = (why: string) => setShown(true, why)
  const conceal = (why: string) => setShown(false, why)
  const armIdle = () => {
    clearTimeout(idleTimer)
    if (coarse || !pointerOverPage) return
    idleTimer = setTimeout(() => pointerOverPage && conceal('idle'), BAR.idleMs)
  }
  // 처음 숨을 때 한 번(이 브라우저에서 한 번 보면 다시 띄우지 않는다): 어디로 갔는지 알려 준다
  const maybeHint = () => {
    if (live().pinned || pref('pl.barHint', '') === '1') return
    setPref('pl.barHint', '1')
    hint.textContent = coarse ? t('rd.barHiddenTouch') : t('rd.barHiddenMouse')
    hint.hidden = false
    requestAnimationFrame(() => hint.classList.add('on'))
    hintTimer = setTimeout(hideHint, BAR.hintMs)
  }
  const hideHint = () => {
    clearTimeout(hintTimer)
    hint.classList.remove('on')
    setTimeout(() => {
      if (!hint.classList.contains('on')) hint.hidden = true
    }, 250)
  }

  // ---- 스크롤: 사람이 굴린 것만(휠·손가락·키·스크롤바 끌기 뒤 BAR.intentMs 안). 쪽 옮기기·따라가기 같은 프로그램 스크롤은 빼고 ----
  const SCROLLERS = '.pdf-container, .tp-scroll'
  let intentAt = 0
  let intentEl: Element | null = null
  let acc = 0
  const lastTop = new WeakMap<Element, number>()
  const intent = (e: Event) => {
    intentAt = Date.now()
    intentEl = (e.target as Element).closest?.(SCROLLERS) || null
    if (intentEl && !lastTop.has(intentEl)) lastTop.set(intentEl, intentEl.scrollTop)
  }
  sheet.querySelectorAll(SCROLLERS).forEach((el) => lastTop.set(el, el.scrollTop))
  on(sheet, 'wheel', intent, { passive: true, capture: true })
  on(sheet, 'touchmove', intent, { passive: true, capture: true })
  on(
    sheet,
    'pointerdown',
    (e: PointerEvent) => {
      // 스크롤바를 끌 때(누른 곳이 굴러가는 칸 자신)
      const t = e.target as Element
      if (!t.matches?.(SCROLLERS)) return
      intentAt = Date.now() + 60000
      intentEl = t
      // 손가락으로 끌면 pointerup 없이 pointercancel만 온다
      const up = () => {
        intentAt = Date.now()
        window.removeEventListener('pointerup', up)
        window.removeEventListener('pointercancel', up)
      }
      window.addEventListener('pointerup', up)
      window.addEventListener('pointercancel', up)
    },
    true,
  )
  on(
    sheet,
    'scroll',
    (e: Event) => {
      const el = e.target as Element
      if (!el.matches?.(SCROLLERS)) return
      const top = el.scrollTop
      const prev = lastTop.get(el)
      lastTop.set(el, top)
      if (prev === undefined) return
      const d = top - prev
      // 문서 끝도 다른 곳과 같다(끝에서 막대를 내보이지 않음): 막대는 숨어서 비킨다
      if (!d || Date.now() - intentAt > BAR.intentMs || (intentEl && intentEl !== el)) return
      if (d > 0 !== acc > 0) acc = 0
      acc += d
      if (acc > BAR.hideAfterDownPx) {
        // 논문을 굴리면 읽는 중: 마우스가 옵션 막대·칸을 떠났으면 닫는 시간을 기다리지 않는다(키로 연 것은 그대로)
        if (obOpen && !overSeg && !overOb && !(obKb && ob.contains(document.activeElement))) closeOb(false)
        conceal('scroll-down')
      } else if (acc < -BAR.showAfterUpPx) reveal('scroll-up')
    },
    true,
  )
  on(
    document,
    'keydown',
    (e: KeyboardEvent) => {
      if (/^(PageDown|PageUp|ArrowDown|ArrowUp|Home|End| )$/.test(e.key) && !isTyping(e.target)) {
        intentAt = Date.now()
        intentEl = null
      }
      // 읽기 화면 단축키(바꾼 키 포함)·Ctrl+F를 누르면 보인다(바뀐 상태를 막대에서 확인하도록)
      if ((e.ctrlKey || e.metaKey) && e.code === 'KeyF') return reveal('key')
      if (e.ctrlKey || e.metaKey || e.altKey || isTyping(e.target) || !scAction('reader', keyOf(e))) return
      reveal('key')
      armIdle()
    },
    true,
  )

  // ---- 마우스: 논문 위에서 가만히 → 숨김, 아래 끝 막대 자리로 → 보임 ----
  on(sheet, 'pointermove', (e: PointerEvent) => {
    if (e.pointerType === 'touch') return
    const t = e.target as Element
    const r = sheet.getBoundingClientRect()
    const pr = pill.getBoundingClientRect()
    const inPill = pill.contains(t) || ob.contains(t)
    const near = e.clientY > r.bottom - BAR.nearPx && e.clientX > pr.left - BAR.nearSidePx && e.clientX < pr.right + BAR.nearSidePx
    // 목차·AI 패널·메뉴 위는 논문 위로 치지 않는다
    pointerOverPage = !inPill && !near && !t.closest('.ctx-menu, .toc, .col-ai')
    if (inPill || near) {
      clearTimeout(idleTimer)
      // 떠 있는 막대(고른 글 등)가 막대 자리를 실제로 덮을 때만 나오지 않는다
      if (!floatOverPill()) reveal(inPill ? 'pointer-pill' : 'pointer-near')
      return
    }
    armIdle()
  })
  on(sheet, 'pointerleave', () => {
    pointerOverPage = false
    clearTimeout(idleTimer)
  })

  // ---- 손가락: 논문을 한 번 톡 누르면 막대를 보였다 숨겼다 ----
  let tap: { x: number; y: number; t: number } | null = null
  on(sheet, 'pointerdown', (e: PointerEvent) => {
    tap = e.pointerType === 'touch' ? { x: e.clientX, y: e.clientY, t: Date.now() } : null
  })
  on(sheet, 'pointerup', (e: PointerEvent) => {
    const d = tap
    tap = null
    if (!d || e.pointerType !== 'touch' || tapClosedOb) return // 이 톡으로 옵션 막대를 닫았으면 막대는 그대로
    if (Math.abs(e.clientX - d.x) >= 10 || Math.abs(e.clientY - d.y) >= 10 || Date.now() - d.t >= 350) return
    if (live().memo || live().region) return
    if ((e.target as Element).closest('.r3-dock, .pl-memo, button, a, input, textarea, label, .xref, .toc, .col-ai, .floatbar')) return
    if (!window.getSelection()?.isCollapsed) return
    if (shown) conceal('tap')
    else reveal('tap')
  })
  // Tab으로 막대 안에 들어오면 보인다. 막대를 누르면 잠시 숨기지 않는다
  on(pill, 'focusin', () => {
    keyFocus = Date.now() - downAt > 300
    reveal('focus')
  })
  const hold = () => (holdUntil = Date.now() + BAR.holdAfterClickMs)
  on(pill, 'pointerdown', () => {
    downAt = Date.now()
    hold()
  })
  on(pill, 'keydown', hold)

  // ---- '겹쳐 보기' 옵션 막대 [원문 나란히] [원문 보기 ↔ 다시 덮기] | [PDF로 저장] ----
  // 마우스: 칸에 BAR.obOpenMs 머물면 연다 → 칸·옵션 막대(사이 틈은 보이지 않는 다리) 위에 있는 동안 그대로 → 둘 다 떠나고
  //   BAR.obCloseMs 뒤 닫는다. 옵션을 눌러도 닫히지 않고 자리도 그대로(누른 단추가 마우스 밑에 남음).
  // 손가락: 이미 겹쳐 보기일 때 그 칸을 톡 → 열기/닫기. 다른 보기에서 톡은 보기만 바꾼다. 바깥을 톡 → 닫기.
  // 키: 칸에서 ↑(겹쳐 보기일 때는 Enter·Space도) → 열고 첫 단추로. ← → Home End로 옮기고 ↓·Esc → 닫고 칸으로
  const obItems = () => [obSide, obPeek, obPdf].filter((b) => !(b as HTMLButtonElement).disabled && !b.classList.contains('is-off'))
  const setObTier = (t: number) => {
    OB_STEPS.forEach((c, i) => ob.classList.toggle(c, t > i))
    ob.dataset.tier = String(t)
  }
  const fitOb = () => {
    const w = room()
    // shortcut: 가장 긴 PDF 글자로 폭을 재려고 React의 글자 마디 값을 잠깐 바꿨다가 되돌린다(따로 재는 숨은 복제 막대를 두지 않음)
    const lab = obPdf.querySelector('span')?.firstChild
    const cur = lab?.nodeValue ?? null
    if (lab) lab.nodeValue = pdfLong(live().pages || 99)
    let t = 0
    for (; t < OB_STEPS.length; t++) {
      setObTier(t)
      if (ob.offsetWidth <= w + 0.5) break
    }
    setObTier(t)
    obWMax = ob.offsetWidth
    if (lab) lab.nodeValue = cur
  }
  // 자리: '겹쳐 보기' 칸 위 가운데, 읽는 자리 안으로. 열려 있는 동안은 왼쪽 끝을 그대로 둔다
  const placeOb = (fresh: boolean) => {
    const cs = getComputedStyle(dock)
    const lo = parseFloat(cs.paddingLeft)
    const hi = dock.clientWidth - parseFloat(cs.paddingRight) - obWMax
    let left = obLeft
    if (fresh) {
      const dr = dock.getBoundingClientRect()
      const sr = segOv.getBoundingClientRect()
      left = sr.left - dr.left + sr.width / 2 - ob.offsetWidth / 2
    }
    obLeft = Math.max(lo, Math.min(hi, left))
    ob.style.left = obLeft + 'px'
  }
  const openOb = (kb: boolean) => {
    clearTimeout(obTimer)
    if (!shown || pill.classList.contains('finding') || !segOv.offsetParent) return
    if (!obOpen) {
      live().closeMenu()
      clearTimeout(obHideTimer)
      obOpen = true
      obKb = kb
      ob.hidden = false
      fitOb()
      placeOb(true)
      void ob.offsetWidth
      ob.classList.add('open')
      segOv.setAttribute('aria-expanded', 'true')
      clearTimeout(idleTimer)
    }
    if (kb) {
      obKb = true
      obItems()[0]?.focus()
    }
  }
  const closeOb = (now: boolean) => {
    clearTimeout(obTimer)
    if (!obOpen) return
    obOpen = false
    overOb = false
    if (ob.contains(document.activeElement)) (document.activeElement as HTMLElement).blur()
    ob.classList.remove('open')
    segOv.setAttribute('aria-expanded', 'false')
    clearTimeout(obHideTimer)
    if (now) ob.hidden = true
    else obHideTimer = setTimeout(() => !obOpen && (ob.hidden = true), 160)
    armIdle()
  }
  const laterClose = () => {
    clearTimeout(obTimer)
    if (!obOpen || (obKb && ob.contains(document.activeElement))) return // 키로 연 것은 Esc·↓·바깥 누름까지
    obTimer = setTimeout(() => !overSeg && !overOb && closeOb(false), BAR.obCloseMs)
  }
  segOv.setAttribute('aria-expanded', 'false')
  on(segOv, 'pointerenter', (e: PointerEvent) => {
    if (e.pointerType === 'touch') return
    overSeg = true
    clearTimeout(obTimer)
    if (!obOpen) obTimer = setTimeout(() => overSeg && openOb(false), BAR.obOpenMs)
  })
  on(segOv, 'pointerleave', (e: PointerEvent) => {
    if (e.pointerType === 'touch') return
    overSeg = false
    laterClose()
  })
  on(ob, 'pointerenter', (e: PointerEvent) => {
    if (e.pointerType === 'touch') return
    overOb = true
    clearTimeout(obTimer)
  })
  on(ob, 'pointerleave', (e: PointerEvent) => {
    if (e.pointerType === 'touch') return
    overOb = false
    laterClose()
  })
  on(segOv, 'pointerdown', (e: PointerEvent) => (segDown = { type: e.pointerType, ov: viewRef.current === 'overlay' }))
  on(segOv, 'click', () => {
    const d = segDown
    segDown = null
    if (!d || d.type !== 'touch' || !d.ov) return
    if (obOpen) closeOb(false)
    else openOb(false)
  })
  on(
    document,
    'pointerdown',
    (e: PointerEvent) => {
      tapClosedOb = false
      if (!obOpen || ob.contains(e.target as Node) || segOv.contains(e.target as Node)) return
      closeOb(false)
      if (e.pointerType === 'touch') tapClosedOb = true // 이 톡은 옵션 막대만 닫는다(막대 숨기기로 치지 않음)
    },
    true,
  )
  on(segOv, 'keydown', (e: KeyboardEvent) => {
    if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return
    if (e.key === 'ArrowUp' || (viewRef.current === 'overlay' && (e.key === 'Enter' || e.key === ' '))) {
      e.preventDefault()
      e.stopPropagation()
      openOb(true)
    } else if (e.key === 'ArrowDown' && obOpen) {
      e.preventDefault()
      e.stopPropagation()
      closeOb(false)
    }
  })
  on(segOv, 'focusout', (e: FocusEvent) => {
    const to = e.relatedTarget as Node | null
    if (obOpen && to && !ob.contains(to) && !overSeg && !overOb) closeOb(false)
  })
  on(ob, 'keydown', (e: KeyboardEvent) => {
    const k = e.key
    const items = obItems()
    const i = items.indexOf(document.activeElement as HTMLElement)
    if (k === 'ArrowRight' || k === 'ArrowLeft' || k === 'Home' || k === 'End') {
      e.preventDefault()
      items[k === 'Home' ? 0 : k === 'End' ? items.length - 1 : (i + (k === 'ArrowRight' ? 1 : -1) + items.length) % items.length]?.focus()
    } else if (k === 'ArrowDown' || k === 'Escape') {
      e.preventDefault()
      e.stopPropagation()
      closeOb(false)
      segOv.focus()
    }
  })
  on(ob, 'focusin', () => reveal('focus'))
  on(ob, 'focusout', (e: FocusEvent) => {
    const to = e.relatedTarget as Node | null
    if (obOpen && to && !ob.contains(to) && to !== segOv && !overSeg && !overOb) closeOb(false)
  })
  // Esc(초점이 옵션 막대 밖일 때): 옵션 막대만 닫는다(다른 것은 다음 Esc)
  on(
    document,
    'keydown',
    (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || !obOpen || ob.contains(e.target as Node)) return
      e.stopPropagation()
      closeOb(false)
    },
    true,
  )

  // ---- 떠 있는 막대(고른 글·영역·그림·형광펜)가 아래 막대와 겹치지 않게: 기준(고른 글 등) 위로 올리고, 자리가 없으면 막대가 비킨다 ----
  const overlap = (a: DOMRect, b: DOMRect) => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top
  // 막대가 보일 때의 자리(숨어서 내려가 있어도 제자리로 계산) + 둘레 8px
  const pillHome = () => {
    const pr = pill.getBoundingClientRect()
    const t = getComputedStyle(pill).transform
    const dy = t && t !== 'none' ? new DOMMatrix(t).m42 : 0
    return new DOMRect(pr.left - 8, pr.top - dy - 8, pr.width + 16, pr.height + 16)
  }
  const floatOverPill = () => {
    const home = pillHome()
    return [...reader.querySelectorAll<HTMLElement>('.floatbar')].some((fb) => overlap(fb.getBoundingClientRect(), home))
  }
  const avoid = () => {
    const fbs = reader.querySelectorAll<HTMLElement>('.floatbar')
    // 떠 있는 막대 때문에 비켰던 막대는 그 막대가 닫히면 돌아온다
    if (!fbs.length && !shown && reader.dataset.barWhy === 'popup') return reveal('popup-gone')
    if (!shown) return
    fbs.forEach((fb) => {
      const br = fb.getBoundingClientRect()
      if (!overlap(br, pillHome())) return
      const pr = pill.getBoundingClientRect()
      const topLimit = head.getBoundingClientRect().bottom + 4
      const top = Number(fb.dataset.anchorTop) - br.height - (coarse ? 30 : 8)
      if (top > topLimit) {
        fb.style.top = top + 'px'
        fb.dataset.bar = 'flipped'
      } else if (!live().pinned && !live().findOpen) {
        setShown(false, 'popup', true)
        fb.dataset.bar = 'pill-hid'
      } else {
        // 늘 보이기·검색 중에는 막대(검색 줄)를 숨기지 않는다: 떠 있는 막대를 막대 위로 올린다
        fb.style.top = Math.max(topLimit, pr.top - br.height - 8) + 'px'
        fb.dataset.bar = 'above-pill'
      }
    })
  }

  let dead = false
  const ro = new ResizeObserver(() => {
    fit()
    if (obOpen) {
      fitOb()
      placeOb(true)
    }
  })
  ro.observe(dock)
  document.fonts?.ready.then(() => !dead && fit())
  reader.dataset.bar = 'shown'
  fit()
  bar.current = {
    fit,
    find: (open) => {
      pill.classList.toggle('finding', open)
      if (open) closeOb(true)
      fit()
      if (open) reveal('search')
      else armIdle()
    },
    reveal,
    armIdle,
    avoid,
  }
  return () => {
    dead = true
    offs.forEach((f) => f())
    ro.disconnect()
    clearTimeout(idleTimer)
    clearTimeout(hintTimer)
    clearTimeout(obTimer)
    clearTimeout(obHideTimer)
    bar.current = null
  }
}
