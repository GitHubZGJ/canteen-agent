import assert from 'node:assert/strict'
import test from 'node:test'
import { createPinia, setActivePinia } from 'pinia'
import { effectScope } from 'vue'
import { useRangeQuery } from '../src/useRangeQuery.ts'
import { useAppStore } from '../src/stores/app.ts'

function setup(options = {}) {
  setActivePinia(createPinia())
  const store = useAppStore()
  store.setRange('2026-09-01', '2026-09-30')
  const scope = effectScope()
  const requests = []
  function fetchData(params) {
    const pending = Promise.withResolvers()
    requests.push({ ...pending, params })
    return pending.promise
  }
  const query = scope.run(() => useRangeQuery(fetchData, data => data.range, options))
  return { ...query, store, requests, scope }
}

function period(day) {
  return { start: '2026-11-01', end: '2026-11-0' + day }
}

test('日期查询在所有三请求返回顺序和成败组合下只接受最后一次选择', async () => {
  for (const order of ['012', '021', '102', '120', '201', '210']) {
    for (let failures = 0; failures < 8; failures++) {
      const previous = { range: period(1) }
      const q = setup({ initial: Promise.resolve(previous) })
      assert.equal(q.range.value, null)
      await q.loadAll()
      assert.equal(q.requests.length, 0)
      const results = [2, 3, 4].map(day => ({ range: period(day) }))
      const tasks = results.map(({ range }) => {
        q.range.value = [range.start, range.end]
        return q.loadAll()
      })
      let complete = false
      for (const index of order) {
        const request = q.requests[index]
        assert.deepEqual(request.params, results[index].range)
        if (failures & (1 << index)) request.reject(new Error('模拟断网'))
        else request.resolve(results[index])
        await tasks[index]
        complete ||= index === '2'
        const shown = complete && !(failures & 4) ? results[2] : previous
        assert.equal(q.data.value, shown)
        assert.equal(q.loading.value, !complete)
        assert.equal(q.store.end, shown.range.end)
        if (complete) assert.deepEqual(q.range.value, Object.values(shown.range))
      }
      q.scope.stop()
    }
  }
})

test('离开页面后晚到响应不能覆盖其他页面已确认的日期', async () => {
  for (const inheritRange of [true, false]) {
    for (const success of [true, false]) {
      const q = setup({ inheritRange })
      const task = q.loadAll()
      assert.deepEqual(q.requests[0].params, inheritRange ? { start: q.store.start, end: q.store.end } : undefined)
      q.scope.stop()
      q.store.setRange('2026-10-01', '2026-10-31')
      if (success) q.requests[0].resolve({ range: period(3) })
      else q.requests[0].reject(new Error('模拟断流'))
      await task
      assert.equal(q.store.end, '2026-10-31')
      assert.equal(q.data.value, null)
    }
  }
})

test('首屏预取失败不重复请求，显式重试按最新营业日加载', async () => {
  const q = setup({ initial: Promise.resolve(null) })
  await q.loadAll()
  assert.equal(q.data.value, null)
  assert.equal(q.loading.value, false)
  assert.equal(q.requests.length, 0)
  const retry = q.loadAll()
  assert.equal(q.requests.length, 1)
  assert.equal(q.requests[0].params, undefined)
  q.requests[0].resolve({ range: period(6) })
  await retry
  assert.equal(q.store.end, '2026-11-06')
  assert.equal(q.loading.value, false)
  q.scope.stop()
})
