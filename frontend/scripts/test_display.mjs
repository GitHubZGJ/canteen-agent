import assert from 'node:assert/strict'
import test from 'node:test'
import { changeColor, dishPage, dishTooltip, errorReduction } from '../src/analysisDisplay.ts'

test('跨页按全量排序，末页数目、同值次序和取消排序均稳定', () => {
  for (let n = 0; n <= 125; n++) {
    const dishes = Array.from({ length: n }, (_, i) =>
      ({ dish_id: n - i, quantity: (i * 7) % 12, revenue: (i * 13) % 27 }))
    const source = structuredClone(dishes)
    for (const prop of ['quantity', 'revenue']) {
      for (const order of ['ascending', 'descending', null]) {
        const rows = Array.from({ length: Math.ceil(n / 10) + 1 }, (_, i) =>
          dishPage(dishes, { prop, order }, i + 1, 10)).flat()
        assert.equal(new Set(rows.map(r => r.dish_id)).size, n)
        assert.equal(rows.length, n)
        if (!order) assert.deepEqual(rows, dishes)
        else for (let i = 1; i < n; i++) {
          const [a, b] = [rows[i - 1], rows[i]]
          if (a[prop] === b[prop]) assert.ok(a.dish_id < b.dish_id)
          else assert.ok(order === 'ascending' ? a[prop] < b[prop] : a[prop] > b[prop])
        }
        assert.deepEqual(dishes, source)
      }
    }
  }
})

test('降低浪费与提高毛利应显示同一改善方向', () => {
  assert.equal(changeColor(null), changeColor(0))
  for (let n = 1; n <= 100; n++) {
    assert.equal(changeColor(-n, true), changeColor(n))
    assert.notEqual(changeColor(n, true), changeColor(n))
  }
})

test('零基线显示缺省值，有效基线保留改进方向', () => {
  for (let current = 0; current <= 50; current++) {
    assert.equal(errorReduction(current, 0), null)
    for (let base = 1; base <= 50; base++) {
      const reduction = errorReduction(current, base)
      assert.ok(Number.isFinite(reduction))
      assert.ok(Math.abs(base * (1 - reduction) - current) < 1e-10)
    }
  }
})

test('菜品散点提示在画布中显示原名', () => {
  assert.equal(dishTooltip.renderMode, 'richText')
  for (const tag of ['em', 'strong', 'b', 'span']) {
    for (const title of ['青菜', '面 & 汤', '米饭 “半份”']) {
      const name = `<${tag}>${title}</${tag}>`
      const formatted = dishTooltip.formatter({ value: [2, 10, 30, name] })
      assert.equal(formatted.split('\n')[0], name)
    }
  }
})
