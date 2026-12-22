<script setup lang="ts">
import {
  ArrowDown, ChatLineRound, Check, CopyDocument, DataLine, Dish, Document, EditPen, Files,
  Link, MagicStick, Top, Warning,
} from '@element-plus/icons-vue'
import { ElDropdown, ElDropdownItem, ElDropdownMenu, ElIcon, ElMessage } from 'element-plus'
import { computed, inject, nextTick, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import ToolTrace from '../components/ToolTrace.vue'
import type { UiMessage } from '../useConversation'
import BrandMark from './BrandMark.vue'
import { conversationKey, desk, settingsKey } from './connection'

const chat = inject(conversationKey)!
const settings = inject(settingsKey)!
const router = useRouter()
const { messages, input, sending, creating, loading, current, bindChatBox, send, newMode, stop, scrollDown } = chat
const box = ref<HTMLTextAreaElement>()
const empty = computed(() => messages.value.length === 0 && !loading.value)
const disconnected = computed(() => !desk.model && current.value?.mode === 'llm')
const modelEnabled = computed(() => !!desk.model &&
  (current.value ? current.value.mode === 'llm' : newMode.value === 'auto'))
const actions = [
  { label: '看经营指标', text: '最近 30 天的营收、客单价和毛利率怎么样？', icon: DataLine },
  { label: '找滞销菜品', text: '分析菜品组合，哪些菜品在滞销？', icon: Dish },
  { label: '查浪费预警', text: '最近有哪些菜品需要关注浪费情况？', icon: Warning },
  { label: '生成周报', text: '请生成最近 7 天的经营周报', icon: Document },
]
const targets: Record<string, [string, string]> = {
  query_metrics: ['/dashboard', '查看经营大屏'], analyze_portfolio: ['/dishes', '查看菜品分析'],
  analyze_reviews: ['/dishes?tab=reviews', '查看顾客评价'], detect_waste: ['/dishes?tab=waste', '查看浪费分析'],
  optimize_menu: ['/optimization', '查看菜单优化'], forecast_demand: ['/forecast', '查看预测备餐'],
  create_suggestion: ['/suggestions', '查看建议工单'], generate_report: ['/reports', '打开报告中心'],
}

function related(message: UiMessage) {
  return [...new Set(message.toolCalls.filter(t => t.status === 'ok').map(t => targets[t.tool]).filter(Boolean))]
}

function insert(text: string) {
  input.value = text
  nextTick(() => box.value?.focus())
}

function resizeInput() {
  if (!box.value) return
  box.value.style.height = 'auto'
  box.value.style.height = Math.min(175, box.value.scrollHeight) + 'px'
}

async function submit() {
  if (creating.value || sending.value || loading.value || !input.value.trim()) return
  if (disconnected.value) {
    const text = input.value
    input.value = ''
    chat.startDraft()
    newMode.value = 'rule'
    input.value = text
  }
  await send()
  await nextTick()
  box.value?.focus()
}

function onKey(e: KeyboardEvent) {
  if (e.key !== 'Enter' || e.shiftKey || e.isComposing || e.keyCode === 229) return
  e.preventDefault()
  if (!e.repeat) void submit()
}

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('回复已复制')
  } catch { ElMessage.error('无法访问剪贴板，请手动选择文字复制') }
}

function chooseMode(key: string) {
  if (key === 'configure') return settings()
  if ((key === 'auto' && !desk.model) || busy.value) return
  if ((key === 'auto') === modelEnabled.value) return
  if (current.value) chat.startDraft()
  newMode.value = key === 'auto' ? 'auto' : 'rule'
  nextTick(() => box.value?.focus())
}

const busy = computed(() => sending.value || creating.value || loading.value)
watch(input, () => nextTick(resizeInput))
onMounted(() => {
  resizeInput()
  scrollDown()
  box.value?.focus()
})
</script>

<template>
  <div class="desk-chat" :class="{ welcome: empty }">
    <section v-if="empty" class="greeting">
      <BrandMark />
      <h2>{{ desk.latest ? '今天想先看什么？' : '从你的食堂数据开始' }}</h2>
      <p v-if="!desk.latest">先用菜品表建立档口，再导入订单。也可以生成一批模拟数据。</p>
    </section>
    <div v-show="!empty" :ref="bindChatBox" class="transcript" aria-label="对话内容" aria-live="polite">
      <div class="reading">
        <p v-if="loading" class="waiting">正在读取会话…</p>
        <article v-for="(message, i) in messages" :key="i" :class="message.role">
          <div v-if="message.role === 'user'" class="utterance">{{ message.content }}</div>
          <template v-else>
            <div class="byline"><BrandMark />膳见</div>
            <ToolTrace :calls="message.toolCalls" />
            <p v-if="message.fallback" class="warning">{{ message.fallback }}</p>
            <p v-if="message.content" data-testid="agent-answer" class="reply">{{ message.content }}</p>
            <div v-else-if="message.streaming" class="waiting">正在处理…</div>
            <div v-if="!message.streaming" class="reply-actions">
              <button v-if="message.content" aria-label="复制回复" title="复制回复" @click="copy(message.content)">
                <el-icon><CopyDocument /></el-icon>
              </button>
              <router-link v-for="[path, text] in related(message)" :key="path" :to="path">
                <el-icon><Link /></el-icon>{{ text }}
              </router-link>
            </div>
          </template>
        </article>
      </div>
    </div>

    <div class="bottom">
      <div class="editor">
        <textarea id="desk-composer" ref="box" v-model="input" rows="2" maxlength="2000"
          placeholder="问问营收、菜品表现，或让我帮你生成周报…" aria-label="输入问题"
          :disabled="creating" @keydown="onKey"></textarea>
        <div class="tools">
          <el-dropdown placement="top-start" trigger="click" :disabled="busy" @command="chooseMode">
            <button class="model-picker" :disabled="busy" aria-label="选择助手模式">
              <el-icon v-if="modelEnabled"><MagicStick /></el-icon>
              <el-icon v-else><ChatLineRound /></el-icon>
              <span>{{ modelEnabled ? desk.model : '本地规则' }}</span><el-icon><ArrowDown /></el-icon>
            </button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="rule">
                  {{ current && modelEnabled ? '新建本地规则对话' : '本地规则' }}
                  <el-icon v-if="!modelEnabled"><Check /></el-icon>
                </el-dropdown-item>
                <el-dropdown-item v-if="desk.model" command="auto">
                  {{ current && !modelEnabled ? '新建模型对话' : desk.model }}
                  <el-icon v-if="modelEnabled"><Check /></el-icon>
                </el-dropdown-item>
                <el-dropdown-item command="configure" divided>模型设置</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
          <span class="spacer"></span>
          <small v-if="input.length > 1600">{{ input.length }}/2000</small>
          <small v-else class="hint">Shift + Enter 换行</small>
          <button v-if="sending" class="submit stop" aria-label="停止接收" title="停止接收" @click="stop">
            <span></span>
          </button>
          <button v-else class="submit" aria-label="发送" title="发送  Enter"
            :disabled="!input.trim() || creating || loading" @click="submit">
            <el-icon><Top /></el-icon>
          </button>
        </div>
      </div>
      <div v-if="empty" class="quick">
        <template v-if="desk.latest">
          <button v-for="a in actions" :key="a.label" @click="insert(a.text)">
            <el-icon><component :is="a.icon" /></el-icon>{{ a.label }}
          </button>
        </template>
        <template v-else>
          <button @click="router.push('/data')"><el-icon><Files /></el-icon>管理数据</button>
          <button @click="insert('最近的经营指标怎么样？')"><el-icon><EditPen /></el-icon>填写示例问题</button>
        </template>
      </div>
      <p v-else-if="disconnected" class="footnote">此对话的模型已停用，发送时将新建本地规则对话。</p>
      <p v-else class="footnote">{{ modelEnabled ? '使用已配置的模型服务' : '本地规则模式' }} · 建议工单需人工审批</p>
    </div>
  </div>
</template>

<style scoped>
.desk-chat {
  display: flex; flex-direction: column; height: 100%; min-height: 0;
  --measure: min(740px, calc(100% - 76px)); box-sizing: border-box;
}
.desk-chat.welcome { justify-content: center; padding-bottom: clamp(54px, 12vh, 135px); overflow-y: auto; }
.greeting { text-align: center; margin: 0 0 26px; }
.greeting > svg { width: 54px; height: 54px; }
h2 { font-size: clamp(25px, 2.3vw, 32px); font-weight: 600; line-height: 1.4; letter-spacing: .01em; margin: 16px 0 0; }
.greeting p { color: var(--muted); margin: 10px 0 0; }
.reading, .bottom { width: var(--measure); margin: 0 auto; }
.bottom { flex-shrink: 0; padding-top: 8px; }
.editor {
  border: 1px solid #d6dcd8; border-radius: 19px; box-shadow: 0 4px 16px #25382b0a, 0 1px 3px #19362708;
  background: #fff; padding: 18px 15px 13px 20px; transition: box-shadow .15s, border-color .15s;
}
.editor:focus-within { border-color: #98b7aa; box-shadow: 0 4px 18px #203e3110, 0 0 0 2px #17675309; }
textarea {
  outline: none; padding: 0 5px 0 1px; border: none; color: #202b25; width: 100%; resize: none;
  font: 16px/1.65 'Figtree', 'Microsoft YaHei UI', sans-serif; display: block;
  box-sizing: border-box; min-height: 50px; max-height: 175px; background: transparent; scrollbar-width: thin;
}
textarea::placeholder { color: #88918d; }
button, a {
  font: inherit; color: inherit; background: transparent; border: 0; padding: 0; cursor: pointer;
  display: inline-flex; align-items: center; gap: 6px; text-decoration: none;
}
button:disabled { cursor: default; }
.tools, .quick, .byline, .reply-actions { display: flex; align-items: center; }
.tools { gap: 12px; padding-top: 11px; }
.tools small, .footnote { color: #78817c; font-size: 12px; }
.spacer { flex: 1; }
.model-picker { padding: 6px 8px; margin-left: -6px; color: #3e534a; font-size: 13px; border-radius: 7px; }
.model-picker span { max-width: 220px; text-overflow: ellipsis; white-space: nowrap; overflow: hidden; }
.model-picker .el-icon:first-child, .quick .el-icon { font-size: 16px; }
.model-picker .el-icon:last-child { font-size: 11px; margin-left: 2px; }
.model-picker:hover, .quick button:hover, .reply-actions button:hover { background: #f0f4f1; }
.submit { font-size: 21px; width: 34px; height: 34px; justify-content: center; color: #fff;
  background: var(--accent); border-radius: 50%; }
.submit:disabled { background: #e8ece9; color: #88948d; }
.submit:hover:not(:disabled) { background: #104c3c; }
.stop span { width: 11px; height: 11px; background: white; border-radius: 2px; }
.quick { gap: 9px; justify-content: center; margin: 20px 0 0; flex-wrap: wrap; }
.quick button { border: 1px solid #e0e6e1; border-radius: 22px; padding: 8px 14px; font-size: 13px; color: #4c5952; }
.quick .el-icon { color: #4a7565; }
.transcript { flex: 1; min-height: 0; padding: 30px 0; overflow-y: auto; scrollbar-width: thin; }
article { margin: 0 0 26px; font-size: 15px; line-height: 1.85; overflow-wrap: anywhere; }
.user { display: flex; justify-content: flex-end; }
.utterance { max-width: 78%; background: #f1f3f1; border-radius: 17px; padding: 10px 17px; white-space: pre-wrap; }
.byline { font-weight: 600; gap: 9px; margin: 0 0 11px; }
.byline > svg { width: 26px; height: 26px; }
.assistant :deep(.tool-card) { max-width: 100%; background: #f8faf8; border-color: #e5ebe7; margin-bottom: 10px; }
.reply { white-space: pre-wrap; margin: 10px 0; }
.reply-actions { gap: 16px; font-size: 13px; color: #46695c; flex-wrap: wrap; }
.reply-actions a:hover { text-decoration: underline; }
.reply-actions button { border-radius: 5px; font-size: 16px; padding: 5px; }
.waiting { color: var(--muted); }
.warning { color: #955310; font-size: 13px; }
.footnote { text-align: center; margin: 11px 0 14px; }
@media (max-width: 1000px) {
  .desk-chat { --measure: calc(100% - 48px); }
  .quick button { padding: 7px 10px; }
}
@media (max-height: 680px) {
  .desk-chat.welcome { padding-bottom: 48px; }
}
</style>
