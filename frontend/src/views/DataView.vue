<script setup lang="ts">
import {
  ElAlert, ElButton, ElCard, ElCol, ElDatePicker, ElForm, ElFormItem, ElInput, ElInputNumber,
  ElMessage, ElMessageBox, ElOption, ElRow, ElSelect, ElSwitch, ElTable, ElTableColumn, ElUpload,
  type UploadFile,
} from 'element-plus'
import { isAxiosError } from 'axios'
import { computed, ref, watch } from 'vue'
import { downloadTemplate, generateData, importDataFile } from '../api/data'
import type { GenerateResult, ImportResult } from '../api/types'
import { useAuthStore } from '../stores/auth'
import OrderTimeCorrection from '../components/OrderTimeCorrection.vue'

const auth = useAuthStore()
const canManage = computed(() => ['admin', 'manager'].includes(auth.user?.role || ''))

const KIND_LABELS: Record<string, string> = {
  dishes: '菜品（主数据）',
  orders: '订单（每行一笔单菜品订单）',
  reviews: '评价',
}

const days = ref(180)
const seed = ref(42)
const endDate = ref('')
const reset = ref(false)
const generating = ref(false)
const generationUncertain = ref(false)
const generateResult = ref<GenerateResult | null>(null)

const kind = ref('dishes')
const canteenName = ref('')
const file = ref<File | null>(null)
const importing = ref(false)
const importResult = ref<ImportResult | null>(null)

function clearImport() {
  file.value = null
  canteenName.value = ''
  importResult.value = null
}
watch(kind, clearImport)

async function onGenerate() {
  if (generating.value || importing.value) return
  const request = { days: days.value, seed: seed.value, end_date: endDate.value || null, reset: reset.value }
  if (!Number.isInteger(request.days) || !Number.isInteger(request.seed)) {
    ElMessage.warning('请填写整数天数和随机种子')
    return
  }
  generating.value = true
  try {
    if (request.reset) {
      await ElMessageBox.confirm('重建将替换食堂、菜品、订单、评价和浪费记录。已有工单将转为历史只读，无法继续执行或评估。请确认已备份需要保留的数据。',
        '确认重建经营数据', { type: 'warning', confirmButtonText: '重建数据', cancelButtonText: '取消' })
    }
    generateResult.value = null
    generationUncertain.value = false
    generateResult.value = await generateData(request)
    reset.value = false
    ElMessage.success('模拟数据生成完成')
  } catch (error) {
    // 收不到响应时，服务端仍可能完成提交。保留参数，但下一次重建必须重新明确选择。
    if (isAxiosError(error) && (!error.response || error.response.status >= 500)) {
      generationUncertain.value = true
      reset.value = false
    }
  } finally {
    generating.value = false
  }
}

function onFileChange(uploadFile: UploadFile) {
  file.value = (uploadFile.raw as File) || null
  importResult.value = null
}

async function onImport() {
  if (generating.value || importing.value) return
  if (!file.value) {
    ElMessage.warning('请先选择 CSV 文件')
    return
  }
  importing.value = true
  importResult.value = null
  try {
    const target = kind.value === 'dishes' ? canteenName.value.trim() : ''
    importResult.value = await importDataFile(kind.value, file.value, target)
    if (importResult.value.error_count) {
      ElMessage.warning(`导入完成：成功 ${importResult.value.imported} 行，未导入 ${importResult.value.error_count} 行`)
    } else {
      ElMessage.success(`导入成功 ${importResult.value.imported} 行`)
    }
  } catch {
    // 请求层已提示错误，保留文件便于核对。
  } finally {
    importing.value = false
  }
}

async function onDownloadTemplate() {
  try {
    await downloadTemplate(kind.value)
  } catch (err) {
    ElMessage.error((err as Error).message)
  }
}
</script>

<template>
  <div>
    <el-row :gutter="12">
      <el-col :span="12">
        <el-card>
          <div class="card-title">生成模拟经营数据</div>
          <p style="color: #909399; font-size: 12px">
            固定天数、种子和截止日期可复现同一批数据。生成期间请勿重复提交。重建会替换已有经营数据，保留账号。
          </p>
          <el-form label-width="90px" :disabled="generating || importing">
            <el-form-item label="天数">
              <el-input-number v-model="days" :min="30" :max="365" />
            </el-form-item>
            <el-form-item label="随机种子">
              <el-input-number v-model="seed" :min="0" :max="999999" />
            </el-form-item>
            <el-form-item label="截止日期">
              <el-date-picker v-model="endDate" type="date" value-format="YYYY-MM-DD" placeholder="默认今天" />
            </el-form-item>
            <el-form-item label="清空重建">
              <el-switch v-model="reset" />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="generating" :disabled="!canManage || importing" @click="onGenerate">
                生成数据
              </el-button>
            </el-form-item>
          </el-form>
          <el-alert
            v-if="generationUncertain"
            type="warning"
            :closable="false"
            title="生成结果待确认。请先打开经营看板核对日期和订单量，再决定是否重建。"
          />
          <el-alert
            v-else-if="generateResult"
            type="success"
            :closable="false"
            :title="`生成完成：${generateResult.orders.toLocaleString()} 单订单，${generateResult.order_item.toLocaleString()} 条明细，${generateResult.review.toLocaleString()} 条评价`"
          >
            <div style="font-size: 12px">
              区间 {{ generateResult.start }} ～ {{ generateResult.end }}，浪费记录
              {{ generateResult.waste_record.toLocaleString() }} 条。
            </div>
          </el-alert>
        </el-card>
      </el-col>

      <el-col :span="12">
        <el-card>
          <div class="card-title">导入 CSV</div>
          <p style="color: #909399; font-size: 12px">
            先导入菜品，再导入订单和评价。每次最多 5,000 行、5 MiB，支持 UTF-8 和 GB18030 编码。合法行会入库，错误行可按行号核对。
          </p>
          <el-form label-width="90px">
            <el-form-item label="导入类型">
              <el-select v-model="kind" :disabled="importing" style="width: 100%">
                <el-option v-for="(label, key) in KIND_LABELS" :key="key" :label="label" :value="key" />
              </el-select>
            </el-form-item>
            <el-form-item v-if="kind === 'dishes'" label="归属食堂">
              <el-input v-model="canteenName" maxlength="64" clearable :disabled="importing || generating"
                aria-label="归属食堂" placeholder="首次导入请填写食堂名" />
              <div class="catalog-hint">填写后，系统会按有效菜品行创建缺少的食堂和档口。留空只匹配已有档口。</div>
            </el-form-item>
            <el-form-item v-if="kind === 'orders'" label="就餐时间">
              <div class="catalog-hint">不能晚于当前营业日。已经导入的订单可按订单号核对并更正时间。</div>
              <OrderTimeCorrection v-if="canManage" :disabled="generating || importing" />
            </el-form-item>
            <el-form-item v-if="kind === 'reviews'" label="评价编号">
              <div class="catalog-hint">
                建议每条评价使用唯一的 review_id。没有编号时按菜品、评分、内容、标签、时间和相同记录的出现次数核对。
                修正后可重新上传，已导入的记录会跳过。不同顾客的相同评价请提供各自的编号。
              </div>
            </el-form-item>
            <el-form-item label="模板">
              <el-button @click="onDownloadTemplate">下载 {{ kind }} 模板</el-button>
            </el-form-item>
            <el-form-item label="文件">
              <el-upload
                :key="kind"
                :disabled="importing"
                :auto-upload="false"
                :limit="1"
                accept=".csv"
                :on-change="onFileChange"
                :on-remove="clearImport"
              >
                <el-button>选择 CSV 文件</el-button>
              </el-upload>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="importing" :disabled="!canManage || generating" @click="onImport">
                开始导入
              </el-button>
            </el-form-item>
          </el-form>

          <template v-if="importResult">
            <el-alert
              :type="importResult.error_count ? 'warning' : 'success'"
              :closable="false"
              :title="`共 ${importResult.total} 行：成功 ${importResult.imported} 行，未导入 ${importResult.error_count} 行`"
              style="margin-bottom: 8px"
            />
            <p v-if="importResult.created_stalls" class="catalog-hint">
              已建立 {{ importResult.created_stalls }} 个档口。请用相同的档口名和菜品名导入订单。
            </p>
            <el-table v-if="importResult.errors.length" :data="importResult.errors" size="small" max-height="220">
              <el-table-column prop="row" label="行号" width="80" />
              <el-table-column prop="msg" label="未导入原因" />
            </el-table>
          </template>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.catalog-hint { margin: 6px 0; font-size: 12px; line-height: 1.6; color: var(--muted); }
</style>
