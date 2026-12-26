// 기능 페이지의 큰 그림 칸: 첫 사진 위에 영상, 그 위에 재생/멈춤 단추. 파일은 public/landing/features/{ko,en}-<이름>[-m].{webp,mp4}
// (-m은 폭 700 이하용 390:488). 영상은 반 넘게 보일 때 불러와 재생하고 벗어나면 멈춘다. 움직임을 끈 사람과 직접 멈춘 영상은 누를 때만
import { useEffect, useRef, useState } from 'react'
import { getLang, t } from '../i18n'

/** 이 폭 이하는 -m 파일(features.css와 같게) */
export const NARROW = '(max-width: 700px)'
const REDUCE = '(prefers-reduced-motion: reduce)'

export const mediaSrc = (file: string) => `/landing/features/${getLang()}-${file}`

export function FeatureMedia({ file, name, photo, narrow }: { file: string; name: string; photo?: boolean; narrow: boolean }) {
  const video = useRef<HTMLVideoElement>(null)
  const held = useRef(false) // 사용자가 멈춘 영상
  const [playing, setPlaying] = useState(false)
  const [ready, setReady] = useState(false) // 재생이 시작되기 전까지는 첫 사진이 보인다
  const src = mediaSrc(file)

  const start = () => {
    const v = video.current!
    const url = `${src}${narrow ? '-m' : ''}.mp4`
    if (v.getAttribute('src') !== url) v.src = url
    v.muted = true // React는 muted 속성을 DOM에 안 넣는 일이 있다
    v.play().catch(() => {}) // 거부되거나 바로 벗어나 멈추면 첫 사진과 재생 단추가 남는다
  }

  useEffect(() => {
    const v = video.current
    if (!v) return
    const calm = matchMedia(REDUCE)
    let near = false
    const auto = () => near && !calm.matches && !held.current && start()
    const io = new IntersectionObserver(
      (es) => {
        near = es[es.length - 1].intersectionRatio >= 0.5
        if (near) auto()
        else v.pause()
      },
      { threshold: [0, 0.5] },
    )
    io.observe(v)
    // 움직임 설정이 바뀌면 첫 사진으로 돌리고 다시 정한다
    const again = () => {
      v.pause()
      v.removeAttribute('src')
      v.load()
      setReady(false)
      auto()
    }
    calm.addEventListener('change', again)
    return () => {
      io.disconnect()
      calm.removeEventListener('change', again)
      v.pause()
    }
    // 폭이 바뀌면 부모가 key로 새로 만든다
  }, [])

  const toggle = () => {
    const v = video.current!
    held.current = !v.paused
    if (v.paused) start()
    else v.pause()
  }
  const word = t(playing ? 'ft.pause' : 'ft.play')

  return (
    <div className="ft-media">
      <picture onClick={photo ? undefined : toggle}>
        <source media={NARROW} srcSet={`${src}-m.webp`} />
        <img src={`${src}.webp`} alt={name} />
      </picture>
      {!photo && (
        <>
          <video
            ref={video}
            className={ready ? 'ready' : undefined}
            muted
            loop
            playsInline
            preload="none"
            aria-hidden="true"
            onClick={toggle}
            onPlay={() => setPlaying(true)}
            onPause={() => setPlaying(false)}
            onPlaying={() => setReady(true)}
          />
          <button type="button" className={'ft-play' + (playing ? ' on' : '')} aria-label={`${name}: ${word}`} onClick={toggle}>
            <svg width="1em" height="1em" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              {playing ? <path d="M5.5 3.5v9M10.5 3.5v9" strokeWidth="2.4" /> : <path d="M5 3.2v9.6L12.6 8Z" fill="currentColor" strokeWidth="1.5" />}
            </svg>
            <span>{word}</span>
          </button>
        </>
      )}
    </div>
  )
}
