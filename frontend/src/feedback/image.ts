// 피드백에 붙이는 그림: 개수·크기 한도와 줄이기
import { t } from '../i18n'

export const MAX_ATTACHMENTS = 3
const MAX_DIM = 1920

/** 이미지를 캔버스에 다시 그려 EXIF 메타데이터를 제거하고 최대 해상도(1920px)·WebP/PNG로 줄인다 */
export async function prepareImage(file: File): Promise<{ blob: Blob; mime: string; width: number; height: number; previewUrl: string }> {
  const bmp = await createImageBitmap(file)
  try {
    const scale = Math.min(1, MAX_DIM / Math.max(bmp.width, bmp.height))
    const width = Math.max(1, Math.round(bmp.width * scale))
    const height = Math.max(1, Math.round(bmp.height * scale))
    const canvas = document.createElement('canvas')
    canvas.width = width
    canvas.height = height
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error(t('fb.img.failed'))
    ctx.drawImage(bmp, 0, 0, width, height)

    const toBlob = (type: string, q?: number) =>
      new Promise<Blob | null>((resolve) => canvas.toBlob((b) => resolve(b), type, q))

    let mime = 'image/webp'
    let blob = await toBlob('image/webp', 0.86)
    if (!blob || blob.type !== 'image/webp') {
      mime = 'image/png'
      blob = await toBlob('image/png')
    }
    if (!blob) throw new Error(t('fb.img.convert'))
    if (blob.size > 2 * 1024 * 1024) {
      mime = 'image/jpeg'
      blob = await toBlob('image/jpeg', 0.82)
      if (!blob || blob.size > 2 * 1024 * 1024) throw new Error(t('fb.img.tooBig'))
    }
    return { blob, mime, width, height, previewUrl: URL.createObjectURL(blob) }
  } finally {
    bmp.close()
  }
}
