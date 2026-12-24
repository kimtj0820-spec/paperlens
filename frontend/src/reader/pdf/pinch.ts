/** 두 손가락 확대·축소(pinchzoom.ts)에서 손을 뗀 뒤의 배치를 미리 셈하는 데 쓰는 값.
 *  cl·ct·cw·ch: PDF 칸의 화면 위치·크기, pw·ph: 손가락 가운데가 놓인 쪽의 크기, fx·fy: 그 쪽 안의 자리(비율),
 *  maxW: 가장 넓은 쪽의 폭, sumAbove·sumAll: 그 쪽 위·문서 전체 쪽 높이의 합,
 *  fixedAbove·fixedAll: 그 쪽 위·문서 전체의 여백(배율과 상관없이 그대로다) */
export type PinchGeo = {
  cl: number; ct: number; cw: number; ch: number
  pw: number; ph: number; fx: number; fy: number
  maxW: number; sumAbove: number; fixedAbove: number; sumAll: number; fixedAll: number
}

/** 배율 s로 손을 떼면 그 자리가 놓일 화면 위치. 손가락 가운데(cx, cy)를 따라가되
 *  스크롤할 수 없는 곳(문서 끝 너머, 쪽이 칸보다 좁아지면 가운데 정렬)은 넘지 않는다 */
export function pinchSpot(g: PinchGeo, s: number, cx: number, cy: number): [number, number] {
  const clamp = (x: number, hi: number) => Math.min(Math.max(0, hi), Math.max(0, x))
  const w = g.pw * s
  const xf = (w < g.cw ? (g.cw - w) / 2 : 0) + g.fx * w
  const yf = g.fixedAbove + g.sumAbove * s + g.fy * g.ph * s
  return [g.cl + xf - clamp(xf - (cx - g.cl), g.maxW * s - g.cw), g.ct + yf - clamp(yf - (cy - g.ct), g.fixedAll + g.sumAll * s - g.ch)]
}
