import assert from 'node:assert/strict'
import test from 'node:test'
import {
  browserSession, clearSession, currentSession, desktopSession, discardLegacyLogin, restoreSession, sessionHeaders,
} from '../src/stores/session.ts'

const user = { id: 1, username: '经理', role: 'manager' }
const context = '1'.repeat(64)

test('升级后不再信任任何本地令牌和用户副本，保留无关偏好', () => {
  for (const token of [null, '', ' ', 'demo']) {
    for (const raw of [null, '', '{', 'null', '[]', 'true', '{"id":1}', JSON.stringify(user),
      ...[0, -1, 0.1, '1', null].map(id => JSON.stringify({ ...user, id }))]) {
      const data = new Map([['token', token], ['user', raw], ['theme', 'light']])
      const storage = { removeItem: key => data.delete(key) }
      discardLegacyLogin(storage)
      discardLegacyLogin(storage)
      assert.deepEqual([...data], [['theme', 'light']])
    }
  }
})

test('恢复身份只信任同源服务端返回的完整账号和会话标识', async () => {
  clearSession()
  await restoreSession(async (url, init) => {
    assert.equal(url, '/api/auth/me')
    assert.equal(init.credentials, 'same-origin')
    assert.deepEqual(init.headers, { 'X-Canteen-Client': 'web' })
    return Response.json({ data: { ...user, context } })
  })
  assert.deepEqual(currentSession(), { user, token: '', context })
  assert.deepEqual(sessionHeaders(), { 'X-Canteen-Context': context, 'X-Canteen-Client': 'web' })
  await restoreSession(async () => new Response(null, { status: 401 }))
  assert.equal(currentSession().user, null)
  for (const data of [null, { ...user, context: '' }, ...[0, -1, '1', 0.1, null].map(id => ({ ...user, id, context })),
    { ...user, username: ' ', context }, { ...user, role: 'unknown', context }]) {
    await assert.rejects(restoreSession(async () => Response.json({ data })))
    assert.equal(currentSession().user, null)
  }
})

test('过时的认证响应不能让新用户退出或恢复旧用户', async () => {
  for (const response of [new Response(null, { status: 401 }), Response.json({ data: { ...user, context } })]) {
    const pending = restoreSession(async () => response)
    browserSession({ ...user, id: 2 }, '2'.repeat(64))
    await pending
    assert.equal(currentSession().user.id, 2)
    assert.equal(sessionHeaders()['X-Canteen-Context'], '2'.repeat(64))
  }
  clearSession()
})

test('桌面凭据仅用于显式 Bearer 请求，清理后不复用', () => {
  desktopSession(user, 'ephemeral')
  assert.deepEqual(sessionHeaders(), { Authorization: 'Bearer ephemeral' })
  clearSession()
  assert.equal(currentSession().user, null)
  assert.equal(sessionHeaders().Authorization, undefined)
})
