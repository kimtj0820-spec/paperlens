// 피드백에 붙이는 그림: 개수·크기 한도와 줄이기
import type { Shot } from './feedback'

export const MAX_SHOTS = 3
const MAX_DIM = 1920

/** 이미지를 캔버스에 다시 그려 EXIF 메타데이터를 제거하고 최대 해상도(1920px)·WebP/PNG로 줄인다 */
export async function prepareImage(file: File): Promise<Shot> {
  const bmp = await createImageBitmap(file)
  try {
    const scale = Math.min(1, MAX_DIM / Math.max(bmp.width, bmp.height))
    const width = Math.max(1, Math.round(bmp.width * scale))
    const height = Math.max(1, Math.round(bmp.height * scale))
    const canvas = document.createElement('canvas')
    canvas.width = width
    canvas.height = height
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error('canvas')
    ctx.drawImage(bmp, 0, 0, width, height)

    const toBlob = (type: string, q?: number) =>
      new Promise<Blob | null>((resolve) => canvas.toBlob((b) => resolve(b), type, q))

    let blob = await toBlob('image/webp', 0.86)
    if (!blob || blob.type !== 'image/webp') {
      blob = await toBlob('image/png')
    }
    if (!blob) throw new Error('toBlob')
    if (blob.size > 2 * 1024 * 1024) {
      blob = await toBlob('image/jpeg', 0.82)
      if (!blob || blob.size > 2 * 1024 * 1024) throw new Error('too big')
    }
    return { blob, url: URL.createObjectURL(blob), width, height }
  } finally {
    bmp.close()
  }
}
