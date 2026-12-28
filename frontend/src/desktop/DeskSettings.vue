<script setup lang="ts">
import {
  ElButton, ElDialog, ElInput, ElMessage, ElMessageBox, ElTabPane, ElTabs,
} from 'element-plus'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { bridge, command, desk, downloadBackup } from './connection'

const visible = defineModel<boolean>({ required: true })
const props = defineProps<{ busy: boolean; initialTab: 'general' | 'model' }>()
const active = ref('general')
const saving = ref(false)
const exporting = ref(false)
const url = ref('')
const modelName = ref('')
const secret = ref('')
const hasModel = computed(() => Boolean(desk.model))
const hasSavedConnection = computed(() => hasModel.value || desk.modelUnavailable)
const name = computed(() => desk.profile === 'demo' ? '示例食堂' : '我的食堂')
const keys = [
  ['新对话', 'Ctrl + N'], ['搜索功能和最近对话', 'Ctrl + K'], ['展开或收起侧栏', 'Ctrl + B'],
  ['打开设置', 'Ctrl + ,'], ['发送消息', 'Enter'], ['在输入框中换行', 'Shift + Enter'],
]
function reset() {
  url.value = desk.endpoint
  modelName.value = desk.model
  secret.value = ''
  saving.value = false
  active.value = props.initialTab
}

function onMessage(event: MessageEvent) {
  if (event.data !== 'command-error') return
  saving.value = false
  ElMessage.error('无法完成操作，请检查工作区目录和模型连接信息')
}
onMounted(() => bridge?.addEventListener('message', onMessage))
onBeforeUnmount(() => bridge?.removeEventListener('message', onMessage))

function reveal() {
  try { command('dataFolder') } catch (error) { ElMessage.error((error as Error).message) }
}

async function exportDb() {
  if (exporting.value) return
  exporting.value = true
  try { await downloadBackup() } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '无法备份数据库')
  } finally { exporting.value = false }
}

function validEndpoint(value: string) {
  try {
    const parsed = new URL(value)
    const local = ['localhost', '127.0.0.1', '[::1]'].includes(parsed.hostname)
    return (parsed.protocol === 'https:' || (parsed.protocol === 'http:' && local)) &&
      !parsed.username && !parsed.password && !parsed.search && !parsed.hash &&
      parsed.port !== '0' && !value.includes('%00') && !/[\s\\?#]/.test(value)
  } catch { return false }
}

async function change(clear = false) {
  if (props.busy || saving.value || exporting.value) return
  if (!clear) {
    if (!validEndpoint(url.value.trim())) return ElMessage.warning('请填写 HTTPS 服务地址，HTTP 仅限本机')
    if (!modelName.value.trim() || !secret.value.trim()) return ElMessage.warning('请填写模型名称和密钥')
    if (/[^!-~]/.test(secret.value.trim())) return ElMessage.warning('密钥只能包含可见的 ASCII 字符，不能包含空格')
  }
  try {
    await ElMessageBox.confirm(clear
      ? '将删除当前工作区保存的模型凭据，并重新打开工作区。历史对话会保留。'
      : '保存会重新打开工作区。使用模型对话时，问题、近期消息和工具结果会发往这个服务。请确认你有权分享这些数据。',
    clear ? '停用模型连接？' : '保存模型连接？', {
      confirmButtonText: clear ? '停用并重启' : '保存并重启', cancelButtonText: '取消',
    })
  } catch { return }
  if (props.busy) return
  saving.value = true
  try {
    if (clear) command('clearModel')
    else command('saveModel', { url: url.value.trim(), model: modelName.value.trim(), key: secret.value.trim() })
    secret.value = ''
  } catch (error) {
    saving.value = false
    ElMessage.error((error as Error).message)
  }
}
</script>

<template>
  <el-dialog v-model="visible" title="设置" width="min(590px, 88vw)" align-center
    class="desk-settings" :close-on-click-modal="false" :show-close="!saving"
    :close-on-press-escape="!saving" @open="reset" @closed="secret = ''">
    <el-tabs v-model="active">
      <el-tab-pane label="常规" name="general">
        <div class="row">
          <div><h3>{{ name }}</h3><p>订单、经营分析和最近对话保存在本机。</p></div>
          <el-button @click="reveal">打开数据目录</el-button>
        </div>
        <div class="row">
          <div><h3>备份当前工作区</h3><p>导出包含经营数据和对话的 SQLite 文件。<br />模型密钥单独保管，不会写入备份。</p></div>
          <el-button :loading="exporting" @click="exportDb">另存为备份</el-button>
        </div>
        <div class="row">
          <div><h3>对话方式</h3><p>{{ hasModel ? '已配置模型。新建对话时可在输入框选择。' : '本地规则可离线查询指标、调用工具和生成周报。' }}</p></div>
          <el-button text @click="active = 'model'">{{ hasModel ? '管理连接' : '设置模型' }}</el-button>
        </div>
        <p class="version">膳见 · 食堂助手 &nbsp; 1.0.2 &nbsp; / &nbsp; Windows x64</p>
      </el-tab-pane>
      <el-tab-pane label="模型连接" name="model">
        <form @submit.prevent="change()">
          <p v-if="desk.modelUnavailable" role="alert">已保存的连接不可用，当前仅使用本地规则。请重新填写连接或删除旧凭据。</p>
          <p v-else>仅对「{{ name }}」生效。支持兼容 OpenAI Chat Completions 的服务。</p>
          <label>服务地址<el-input v-model="url" autocomplete="off" maxlength="1024"
            aria-label="服务地址" placeholder="https://example.com/v1" /></label>
          <label>模型名称<el-input v-model="modelName" autocomplete="off" maxlength="160"
            aria-label="模型名称" placeholder="填写服务商提供的模型名称" /></label>
          <label>API 密钥<el-input v-model="secret" type="password" autocomplete="new-password"
            maxlength="4096" aria-label="API 密钥" :placeholder="hasModel ? '已保存，修改连接时请重新填写' : '填写访问密钥'" /></label>
          <p>连接信息通过当前 Windows 账户加密保存。选择本地规则时，问题留在本机。</p>
          <div class="actions">
            <el-button v-if="hasSavedConnection" type="danger" text :disabled="busy || saving" @click="change(true)">停用并删除凭据</el-button>
            <el-button type="primary" native-type="submit" :disabled="busy || exporting" :loading="saving">
              {{ busy ? '等待对话结束' : '保存连接' }}
            </el-button>
          </div>
        </form>
      </el-tab-pane>
      <el-tab-pane label="快捷键" name="shortcuts">
        <div v-for="[action, key] in keys" :key="key" class="key-row"><span>{{ action }}</span><kbd>{{ key }}</kbd></div>
      </el-tab-pane>
    </el-tabs>
  </el-dialog>
</template>

<style scoped>
:global(.desk-settings) { --el-dialog-padding-primary: 24px; --el-dialog-border-radius: 16px;
  --el-color-primary: #176753; font-family: 'Figtree', 'Microsoft YaHei UI', sans-serif; }
:deep(.el-tabs__header) { margin-bottom: 6px; }
.row, .key-row, .actions { display: flex; align-items: center; justify-content: space-between; gap: 14px; }
.row, .key-row { padding: 17px 0; border-bottom: 1px solid #ebeeec; }
.key-row:last-child { border: 0; }
h3 { margin: 0 0 5px; font-size: 14px; color: #242b28; font-weight: 600; }
p { margin: 0; color: #66716d; font-size: 13px; line-height: 1.65; }
.version { padding-top: 16px; font-size: 12px; }
form { margin-top: 12px; }
label { display: block; color: #343d38; margin: 14px 0; font-weight: 500; }
label :deep(.el-input) { margin-top: 6px; font-weight: 400; }
.actions { margin-top: 18px; }
.actions .el-button:last-child { margin-left: auto; }
kbd { color: #48544d; background: #f5f6f4; font: 13px 'Figtree', sans-serif; padding: 4px 9px; border-radius: 6px; }
</style>
