// 겹쳐 보기의 번역 상자에 올리면 뜨는 '원문'·'번역' 단추
import { makeChip, type OverlayEngine } from './overlay'
import type { Props } from './panetypes'

export function trChips(container: HTMLElement, propsRef: React.RefObject<Props>, engineRef: () => OverlayEngine, paintTr: (page: number) => void) {
  // 겹쳐 보기: 문단 위에 올리면 같은 문단의 상자(다른 단·쪽에 이어지는 부분 포함)를 함께 표시하고
  // '원문' 단추를 띄운다. 단추를 누르면 그 문단만 원문을 보여 준다.
  let hoverBox: HTMLElement | null = null
  let hoverTimer: any = null
  const clearHover = () => {
    clearTimeout(hoverTimer)
    if (!hoverBox) return
    const seg = hoverBox.dataset.seg
    hoverBox.querySelector(':scope > .pl-tr-chip.hover-chip')?.remove()
    container.querySelectorAll(`.pl-tr[data-seg="${seg}"]`).forEach((el) => el.classList.remove('hov'))
    hoverBox = null
  }
  const onOver = (ev: MouseEvent) => {
    const box = (ev.target as Element).closest?.('.pl-tr') as HTMLElement | null
    if (box === hoverBox) return
    clearHover()
    // 글을 끌어 고르는 중에는 띄우지 않는다
    if (!box || box.classList.contains('reveal') || propsRef.current.regionMode || ev.buttons & 1) return
    hoverBox = box
    // 마우스가 지나가기만 할 때 깜박이지 않도록 조금 머문 뒤에 표시한다
    hoverTimer = setTimeout(() => {
      if (hoverBox !== box || !box.isConnected) return
      container.querySelectorAll(`.pl-tr[data-seg="${box.dataset.seg}"]`).forEach((el) => el.classList.add('hov'))
      const chip = makeChip(box.dataset.seg!, false)
      chip.classList.add('hover-chip')
      box.appendChild(chip)
    }, 220)
  }
  const onOut = (ev: MouseEvent) => {
    const to = ev.relatedTarget as Element | null
    if (hoverBox && (!to || !hoverBox.contains(to))) clearHover()
  }
  const onChip = (ev: MouseEvent) => {
    const chip = (ev.target as Element).closest?.('.pl-tr-chip') as HTMLElement | null
    if (!chip) return
    ev.preventDefault()
    ev.stopPropagation()
    if (ev.type !== 'click') return
    const seg = chip.dataset.seg!
    const eng = engineRef()
    if (eng.revealed.has(seg)) eng.revealed.delete(seg)
    else eng.revealed.add(seg)
    clearHover()
    eng.pagesOf(seg).forEach((p) => paintTr(p))
    propsRef.current.onRevealed?.(Array.from(eng.revealed))
  }
  return { onOver, onOut, onChip }
}
