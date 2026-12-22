<script setup lang="ts">
import { ElButton, ElDialog, ElInput, ElMessage, ElMessageBox } from 'element-plus'
import { ref } from 'vue'
import { correctOrderTime, lookupOrder, type OrderTime } from '../api/data'

defineProps<{ disabled: boolean }>()
const visible = ref(false)
const busy = ref(false)
const number = ref('')
const order = ref<OrderTime>()
const updated = ref('')

function reset() {
  number.value = ''
  updated.value = ''
  order.value = undefined
}

async function lookup() {
  if (busy.value || !number.value.trim()) return
  order.value = undefined
  busy.value = true
  try {
    const found = await lookupOrder(number.value.trim())
    order.value = found
    updated.value = found.dining_time
  } catch {
    // 请求层已提示，允许保留编号重查。
  } finally {
    busy.value = false
  }
}

async function save() {
  const selected = order.value
  const next = updated.value.trim()
  if (!selected || busy.value || !next || next === selected.dining_time) return
  busy.value = true
  try {
    await ElMessageBox.confirm(
      `订单 ${selected.order_no} 的就餐时间将从 ${selected.dining_time} 更正为 ${next}。看板将重新统计，已保存的报告和回测保留原值。`,
      '确认更正就餐时间', { type: 'warning', confirmButtonText: '确认更正', cancelButtonText: '取消' },
    )
    const result = await correctOrderTime(selected, next)
    ElMessage.success(`订单时间已更正为 ${result.dining_time}`)
    visible.value = false
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') order.value = undefined
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <el-button :disabled="disabled" @click="visible = true">更正订单时间</el-button>
  <el-dialog v-model="visible" append-to-body title="更正订单时间" width="min(460px, 92vw)"
    :close-on-click-modal="false" :show-close="!busy" :close-on-press-escape="!busy" @closed="reset">
    <div class="row">
      <el-input v-model="number" :disabled="busy" maxlength="32" placeholder="输入原订单号"
        aria-label="原订单号" @input="order = undefined" @keyup.enter="lookup" />
      <el-button :loading="busy" :disabled="!number.trim()" @click="lookup">查询订单</el-button>
    </div>
    <template v-if="order">
      <p>{{ order.canteen }} · {{ order.stall }} · ¥{{ order.amount.toFixed(2) }}</p>
      <p>原时间　{{ order.dining_time }}</p>
      <label>更正后的就餐时间
        <el-input v-model="updated" aria-label="更正后的就餐时间" :disabled="busy"
          maxlength="19" placeholder="YYYY-MM-DD HH:mm:ss" />
      </label>
    </template>
    <template #footer>
      <el-button :disabled="busy" @click="visible = false">取消</el-button>
      <el-button type="primary" :disabled="!order || !updated.trim() || updated.trim() === order.dining_time"
        :loading="busy" @click="save">保存更正</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.row { display: flex; align-items: center; gap: 12px; }
p { overflow-wrap: anywhere; margin: 16px 0; }
label { display: grid; gap: 8px; }
</style>
