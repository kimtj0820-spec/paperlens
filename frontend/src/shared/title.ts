// 브라우저 탭·앱 창의 제목. 설정 창이 열려 있는 동안은 그 제목이 앞서고, 그사이 바뀐 뒤 화면의 제목은 닫으면 보인다
let screen = 'PaperLens'
let cover = ''
const show = () => (document.title = cover || screen)
export const setTitle = (title: string) => {
  screen = title
  show()
}
/** 설정 창이 덮는다(닫으면 '') */
export const coverTitle = (title: string) => {
  cover = title
  show()
}
