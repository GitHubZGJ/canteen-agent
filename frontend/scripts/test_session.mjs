import assert from 'node:assert/strict'
import test from 'node:test'
import { restoreSession } from '../src/stores/session.ts'

const user = { id: 1, username: '经理', role: 'manager' }
const valid = JSON.stringify(user)

test('仅配对的合法令牌与用户缓存能恢复，损坏记录只清除登录态', () => {
  for (const token of [null, '', ' ', 'demo']) {
    for (const raw of [null, '', '{', 'null', '[]', 'true', '{"id":1}', valid,
      ...[0, -1, 0.1, '1', null].map(id => JSON.stringify({ ...user, id }))]) {
      const data = new Map([['token', token], ['user', raw], ['theme', 'light']])
      const storage = { getItem: key => data.get(key) ?? null, removeItem: key => data.delete(key) }
      const ok = token === 'demo' && raw === valid
      const expected = ok ? { token, user } : { token: '', user: null }
      assert.deepEqual(restoreSession(storage), expected)
      assert.deepEqual(restoreSession(storage), expected)
      assert.equal(data.get('theme'), 'light')
      if (!ok) assert.equal((data.get('token') ?? data.get('user')) == null, true)
    }
  }
})
