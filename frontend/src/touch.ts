// 터치 화면(아이폰·아이패드)

/** 손가락으로 글을 고를 때(길게 눌러 고르고 손잡이로 넓힘)는 mouseup이 오지 않는다.
 *  el 안을 손가락으로 누른 뒤 선택이 바뀌다 멈추면 done을 부른다. 돌려주는 함수로 그만둔다. */
export function onTouchSelect(el: HTMLElement, done: () => void): () => void {
  let touch = false
  let timer: any = null
  const down = (ev: PointerEvent) => {
    touch = ev.pointerType === 'touch'
  }
  const change = () => {
    if (!touch) return
    clearTimeout(timer)
    timer = setTimeout(done, 400)
  }
  el.addEventListener('pointerdown', down, true)
  document.addEventListener('selectionchange', change)
  return () => {
    clearTimeout(timer)
    el.removeEventListener('pointerdown', down, true)
    document.removeEventListener('selectionchange', change)
  }
}

/** 손가락이 주된 입력인 기기 */
export const isTouch = () => matchMedia('(pointer: coarse)').matches
