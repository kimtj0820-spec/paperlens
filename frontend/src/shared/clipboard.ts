// 클립보드에 복사. 실패하면(권한 없음, http로 연 원격 화면에는 navigator.clipboard가 없음) false: 부른 쪽이 알린다
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    return false
  }
}
