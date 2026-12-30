// 서버에 닿지 못했을 때의 오류(src/shared/api.ts) 시험. 실행: cd frontend && npm test
import assert from 'node:assert/strict'
import { mock, test } from 'node:test'
import { ApiError, get, getBlob, send, sendForBlob, stream, upload } from '../src/shared/api.ts'

const net = (f: () => Promise<Response>) => mock.method(globalThis, 'fetch', f)
const down = () => Promise.reject(new TypeError('Failed to fetch'))
/** 우리말 까닭이고 status가 없다(status로 '거절'과 '못 닿음'을 가르는 marksave·note가 다시 보낸다) */
const offline = (e: any) => {
  assert.match(e.message, /연결하지 못했습니다/)
  assert.equal(e.status, undefined)
  return !(e instanceof ApiError)
}

test('못 닿으면 우리말 까닭, status 없음', async () => {
  net(down)
  await assert.rejects(get('/api/x'), offline)
  await assert.rejects(send('PUT', '/api/x', {}), offline)
  await assert.rejects(sendForBlob('/api/x', {}), offline)
  await assert.rejects(getBlob('/api/x'), offline)
  await assert.rejects(upload('/api/x', new FormData()), offline)
  await assert.rejects(stream('/api/x', {}, () => {}), offline)
})

test('답을 받다가 끊겨도 같다. 그때까지 온 것은 받는다', async () => {
  const cut = (head: string) => async () => {
    let n = 0
    return new Response(new ReadableStream({ pull: (c) => (n++ ? c.error(new TypeError('network error')) : c.enqueue(new TextEncoder().encode(head))) }))
  }
  net(cut('{"a":'))
  await assert.rejects(get('/api/x'), offline)
  await assert.rejects(getBlob('/api/x'), offline)
  const got: unknown[] = []
  net(cut('data: {"type":"text"}\n\n'))
  await assert.rejects(stream('/api/x', {}, (ev) => got.push(ev)), offline)
  assert.deepEqual(got, [{ type: 'text' }])
})

test('멈춘 것(AbortError)과 서버의 거절은 그대로', async () => {
  net(() => Promise.reject(new DOMException('aborted', 'AbortError')))
  await assert.rejects(stream('/api/x', {}, () => {}), { name: 'AbortError' })
  net(async () => Response.json({ error: '없습니다', code: 'gone' }, { status: 404 }))
  await assert.rejects(get('/api/x'), (e: any) => e instanceof ApiError && e.status === 404 && e.code === 'gone' && e.message === '없습니다')
})
