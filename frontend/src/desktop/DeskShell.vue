<script setup lang="ts">
import {
  ArrowDown, ChatLineRound, Check, Clock, DataLine, Dish, Document, EditPen, Expand,
  Files, Fold, MagicStick, Search, Setting, Tickets, TrendCharts,
} from '@element-plus/icons-vue'
import {
  ElDialog, ElDropdown, ElDropdownItem, ElDropdownMenu, ElIcon, ElMain, ElMessage, ElMessageBox,
} from 'element-plus'
import { computed, nextTick, onBeforeUnmount, onMounted, provide, ref, watch, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useConversation } from '../useConversation'
import type { AgentSessionInfo } from '../api/types'
import { command, conversationKey, desk, refreshStatus, settingsKey } from './connection'
import BrandMark from './BrandMark.vue'
import DeskSettings from './DeskSettings.vue'
import './font.css'

const route = useRoute()
const router = useRouter()
const chat = useConversation(true)
provide(conversationKey, chat)
const { current, sessions, sending, creating, startDraft, openSession } = chat
const busy = computed(() => sending.value || creating.value)
const inChat = computed(() => route.path === '/agent')
const collapsed = ref(false)
const toolsOpen = ref(true)
const settings = ref(false)
const search = ref(false)
const filter = ref('')
const selection = ref(0)
const searchBox = ref<HTMLInputElement>()
const workspace = computed(() => desk.profile === 'demo' ? '示例食堂' : '我的食堂')
const title = computed(() => inChat.value ? current.value?.title || '新对话' : route.meta.title)
const pages = [
  { name: '经营大屏', icon: DataLine, path: '/dashboard' },
  { name: '菜品分析', icon: Dish, path: '/dishes' },
  { name: '预测备餐', icon: TrendCharts, path: '/forecast' },
  { name: '菜单优化', icon: MagicStick, path: '/optimization' },
  { name: '建议工单', icon: Tickets, path: '/suggestions' },
  { name: '报告中心', icon: Document, path: '/reports' },
  { name: '数据管理', icon: Files, path: '/data' },
]

function showSettings() {
  settingsTab.value = 'general'
  settings.value = true
}
const settingsTab = ref<'general' | 'model'>('general')
provide(settingsKey, () => {
  settingsTab.value = 'model'
  settings.value = true
})

function returnToChat() {
  void router.push('/agent').then(() => nextTick(() => document.getElementById('desk-composer')?.focus()))
}

function newChat() {
  if (busy.value) return ElMessage.info('请先等待本轮对话结束，或停止接收')
  startDraft()
  returnToChat()
}

function history(session: AgentSessionInfo) {
  if (busy.value) return ElMessage.info('当前对话仍在进行')
  void openSession(session)
  returnToChat()
}

interface Action { name: string; group: string; icon: Component; run: () => void }
const results = computed(() => {
  const actions: Action[] = [
    { name: '新对话', group: '操作', icon: EditPen, run: newChat },
    ...pages.map(p => ({ ...p, group: '经营工具', run: () => { void router.push(p.path) } })),
    { name: '设置', group: '操作', icon: Setting, run: showSettings },
    ...sessions.value.map(s => ({ name: s.title, group: '最近对话', icon: ChatLineRound, run: () => history(s) })),
  ]
  const term = filter.value.toLowerCase().trim()
  return actions.filter(a => a.name.toLowerCase().includes(term))
})

function showSearch() {
  if (settings.value) return
  filter.value = ''
  selection.value = 0
  search.value = true
}

function move(delta: number) {
  const n = results.value.length
  if (!n) return
  selection.value = (selection.value + delta + n) % n
  nextTick(() => document.getElementById('action-' + selection.value)?.scrollIntoView({ block: 'nearest' }))
}

function choose(n: number) {
  const selected = results.value[n]
  if (!selected) return
  search.value = false
  selected.run()
}

function shortcut(event: KeyboardEvent) {
  if (event.isComposing || !event.ctrlKey || event.shiftKey || event.altKey || event.repeat ||
      document.querySelector('.el-message-box__wrapper')) return
  const key = event.key.toLowerCase()
  if (!['n', 'k', 'b', ','].includes(key)) return
  event.preventDefault()
  if (settings.value || search.value) return
  if (key === 'n') newChat()
  if (key === 'k') showSearch()
  if (key === 'b') collapsed.value = !collapsed.value
  if (key === ',') showSettings()
}

async function switchTo(profile: 'personal' | 'demo') {
  if (profile === desk.profile) return
  if (busy.value) return ElMessage.info('请先结束当前对话')
  const dest = profile === 'demo' ? '示例食堂' : '我的食堂'
  try {
    await ElMessageBox.confirm('两个工作区的数据和会话相互独立。切换会关闭当前页面，请先保存未提交的内容。',
      '切换到' + dest + '？', { confirmButtonText: '切换工作区', cancelButtonText: '留在这里' })
  } catch { return }
  try { command('switch', { profile }) } catch (error) { ElMessage.error((error as Error).message) }
}

async function loadStatus() {
  try { await refreshStatus() } catch (e) { ElMessage.error((e as Error).message) }
}

watch(() => route.path, (path, from) => {
  if (from === '/data' || path === '/agent') void loadStatus()
})
onMounted(() => {
  window.addEventListener('keydown', shortcut)
})
onBeforeUnmount(() => window.removeEventListener('keydown', shortcut))
</script>

<template>
  <div class="desk" :class="{ collapsed }">
    <aside v-if="!collapsed" aria-label="工作区">
      <el-dropdown class="profile" trigger="click" placement="bottom-start" @command="switchTo">
        <button type="button" class="profile-button" aria-label="切换工作区">
          <BrandMark />
          <span class="identity"><b>膳见</b><small>{{ workspace }}</small></span>
          <el-icon><ArrowDown /></el-icon>
        </button>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item v-for="s in (['demo', 'personal'] as const)" :key="s" :command="s">
              <span class="profile-choice">{{ s === 'demo' ? '示例食堂' : '我的食堂' }}</span>
              <el-icon v-if="s === desk.profile"><Check /></el-icon>
            </el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
      <nav aria-label="助手">
        <button class="entry" :class="{ active: inChat && !current }" @click="newChat">
          <el-icon><EditPen /></el-icon><span>新对话</span><kbd>Ctrl N</kbd>
        </button>
        <button class="entry" @click="showSearch">
          <el-icon><Search /></el-icon><span>搜索</span><kbd>Ctrl K</kbd>
        </button>
      </nav>
      <nav class="features" aria-label="经营工具">
        <button class="group-label" :aria-expanded="toolsOpen" @click="toolsOpen = !toolsOpen">
          经营工具<el-icon :class="{ closed: !toolsOpen }"><ArrowDown /></el-icon>
        </button>
        <template v-if="toolsOpen">
          <router-link v-for="page in pages" :key="page.path" class="entry" :to="page.path" active-class="active">
            <el-icon><component :is="page.icon" /></el-icon><span>{{ page.name }}</span>
          </router-link>
        </template>
      </nav>
      <section class="recent">
        <h2 class="group-label">最近对话</h2>
        <div class="threads">
          <p v-if="!sessions.length">还没有对话</p>
          <button v-for="item in sessions" :key="item.id" class="entry thread"
            :class="{ active: inChat && current?.id === item.id }" :title="item.title" @click="history(item)">
            <el-icon><ChatLineRound /></el-icon><span>{{ item.title }}</span>
          </button>
        </div>
      </section>
      <footer>
        <button class="entry" @click="showSettings">
          <el-icon><Setting /></el-icon><span>设置</span><kbd>Ctrl ,</kbd>
        </button>
      </footer>
    </aside>
    <div class="desk-body">
      <header class="desk-toolbar">
        <button class="toggle" :aria-label="collapsed ? '展开侧栏' : '收起侧栏'" title="切换侧栏  Ctrl+B"
          @click="collapsed = !collapsed"><el-icon><Expand v-if="collapsed"/><Fold v-else /></el-icon></button>
        <h1 :title="String(title)">{{ title }}</h1>
        <button v-if="!inChat" class="toolbar-chat" @click="returnToChat">
          <el-icon><ChatLineRound /></el-icon>{{ busy ? '正在回复' : '回到对话' }}
        </button>
        <router-link v-else class="freshness" :to="desk.latest ? '/dashboard' : '/data'">
          <el-icon><Clock /></el-icon>
          {{ desk.latest ? '数据截至 ' + desk.latest : '前往数据管理' }}
        </router-link>
      </header>
      <el-main :key="route.path" :class="{ 'desk-agent': inChat }"><router-view /></el-main>
    </div>
    <el-dialog v-model="search" width="min(580px, 82vw)" class="desk-search" top="15vh" :show-close="false"
      :aria-label="'搜索功能和最近对话'" @opened="searchBox?.focus()">
      <template #header>
        <div class="search-field">
          <el-icon><Search /></el-icon>
          <input ref="searchBox" v-model="filter" placeholder="搜索功能或最近对话" aria-label="搜索功能或最近对话"
            @input="selection = 0" @keydown.down.prevent="move(1)" @keydown.up.prevent="move(-1)"
            @keydown.enter.prevent="!$event.isComposing && choose(selection)" />
          <kbd>Esc</kbd>
        </div>
      </template>
      <div class="search-results">
        <p v-if="!results.length">没有匹配的功能或对话</p>
        <button v-for="(item, i) in results" :id="'action-' + i" :key="i" class="entry"
          :class="{ active: i === selection }" @pointermove="selection = i" @click="choose(i)">
          <el-icon><component :is="item.icon" /></el-icon><span>{{ item.name }}</span><small>{{ item.group }}</small>
        </button>
      </div>
    </el-dialog>
    <DeskSettings v-model="settings" :busy="busy" :initial-tab="settingsTab" />
  </div>
</template>

<style scoped>
.desk {
  --rail: #f5f6f4; --muted: #66716d; --ink: #242b28; --accent: #176753;
  --line: #e5e9e6; --el-color-primary: #176753;
  display: grid; grid-template-columns: 232px minmax(0, 1fr); height: 100dvh;
  font-family: 'Figtree', 'Microsoft YaHei UI', sans-serif; color: var(--ink); background: white;
}
.desk.collapsed { grid-template-columns: minmax(0, 1fr); }
aside, .desk-body, .recent { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
aside { background: var(--rail); border-right: 1px solid #e8eae7; padding: 10px 12px 8px; overflow-y: auto;
  scrollbar-width: thin; scrollbar-color: #c9d0cb transparent; }
button, .entry {
  font: inherit; color: inherit; background: transparent; border: 0; cursor: pointer;
  text-decoration: none; text-align: left; padding: 0;
}
.profile, .profile-button { width: 100%; }
.profile-button, .entry, .group-label, .desk-toolbar, .toolbar-chat, .freshness, .search-field {
  display: flex; align-items: center;
}
.profile-button { padding: 9px 10px 10px; gap: 10px; border-radius: 9px; color: var(--ink); }
.profile-button > svg { width: 35px; height: 35px; }
.identity { display: flex; flex-direction: column; flex: 1; line-height: 1.45; }
.identity b { font-size: 16px; font-weight: 650; letter-spacing: .035em; }
.identity small { font-size: 12px; color: var(--muted); }
.profile-choice { width: 118px; }
.entry { width: 100%; height: 37px; line-height: 1; padding: 0 11px; gap: 10px; border-radius: 8px;
  box-sizing: border-box; font-size: 14px; color: #363d39; }
.entry .el-icon, .toolbar-chat .el-icon { font-size: 17px; color: #5b6560; }
.entry span, .desk-toolbar h1 { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.entry span { flex: 1; line-height: 1.5; }
.entry.active { background: #e3eae5; color: #145e4a; font-weight: 600; }
.entry.active .el-icon { color: var(--accent); }
.profile-button:hover, .entry:not(.active):hover, .toggle:hover, .toolbar-chat:hover { background: #0000000b; }
kbd, .entry small { color: #77817b; font: 12px 'Figtree', 'Microsoft YaHei UI', sans-serif; white-space: nowrap; }
nav { margin-top: 12px; }
nav .entry + .entry { margin-top: 2px; }
.group-label { width: 100%; padding: 9px 12px; gap: 6px; font-size: 12px; color: #747d77;
  font-weight: 500; line-height: 18px; margin: 0; box-sizing: border-box; }
.group-label .el-icon { font-size: 11px; }
.group-label .closed { transform: rotate(-90deg); }
.recent { flex: 1; margin-top: 12px; min-height: 82px; }
.threads { overflow-y: auto; scrollbar-width: thin; scrollbar-color: #c9d0cb transparent; }
.threads p { color: #757e78; font-size: 13px; padding: 2px 12px 8px; margin: 0; }
.thread { font-size: 13px; height: 35px; }
.thread .el-icon { font-size: 15px; }
footer { padding-top: 9px; margin: 10px 0 0; border-top: 1px solid var(--line); }
.desk-toolbar { padding: 0 24px 0 18px; gap: 11px; height: 58px; flex-shrink: 0; }
.desk-toolbar h1 { font-size: 14px; font-weight: 600; margin: 0 auto 0 0; }
.toggle { width: 30px; height: 30px; display: grid; place-items: center; border-radius: 7px; color: #5c6862; font-size: 18px; }
.toolbar-chat, .freshness { gap: 6px; padding: 6px 8px; flex-shrink: 0; font-size: 13px; color: var(--muted); border-radius: 6px; text-decoration: none; }
.freshness:hover { color: var(--accent); }
.freshness .el-icon { font-size: 14px; }
.desk-body > .el-main { padding: 16px 24px 24px; background: #f9faf9; border-top: 1px solid var(--line); }
.desk-body > .el-main.desk-agent { padding: 0; background: white; border: none; }
.search-field { gap: 10px; font-size: 19px; color: #64706a; }
.search-field input { flex: 1; background: transparent; font: 16px 'Microsoft YaHei UI', sans-serif; border: 0; outline: none; color: #202a25; }
.search-results { max-height: 52vh; overflow-y: auto; }
.search-results p { margin: 36px auto; text-align: center; }
.search-results .entry { min-height: 40px; }
:global(.desk-search.el-dialog) { border-radius: 15px; padding: 20px; }
@media (max-height: 720px) {
  .entry { height: 33px; }
  nav, .recent { margin-top: 5px; }
  .group-label { padding-top: 6px; padding-bottom: 6px; }
}
@media (max-height: 625px) {
  aside { padding-block: 6px; }
  .profile-button { padding-block: 4px; }
  .entry { height: 31px; }
  .group-label { padding-block: 4px; }
  .recent { min-height: 60px; }
  footer { padding-top: 5px; margin-top: 5px; }
  .desk-toolbar { height: 47px; }
}
@media (max-width: 1040px) {
  .desk:not(.collapsed) { grid-template-columns: 196px minmax(0, 1fr); }
  aside { padding-inline: 8px; }
  .desk-body > .el-main:not(.desk-agent) { padding: 12px; }
}
</style>
