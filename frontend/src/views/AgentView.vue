<script setup lang="ts">
import { ElButton, ElCard, ElEmpty, ElInput, ElTag } from 'element-plus'
import { computed } from 'vue'
import { useAuthStore } from '../stores/auth'
import { useConversation } from '../useConversation'
import ToolTrace from '../components/ToolTrace.vue'

const auth = useAuthStore()
const { sessions, current, messages, input, sending, loading, creating, bindChatBox,
  openSession, newSession, send } = useConversation()

const modeLabel = computed(() => {
  if (!current.value) return ''
  return current.value.mode === 'llm' ? '大模型模式' : '规则模式'
})

const examples = [
  '看看最近 30 天的经营指标',
  '分析菜品结构，有哪些滞销菜',
  '评价和浪费情况怎么样',
  '帮我创建建议',
  '生成最近 7 天的经营周报',
]

function useExample(text: string) {
  input.value = text
}
</script>

<template>
  <div class="agent-workspace">
    <el-card class="session-list" body-style="padding: 0">
      <div style="padding: 12px">
        <el-button type="primary" style="width: 100%" :disabled="sending || loading" :loading="creating" @click="newSession">新建会话</el-button>
      </div>
      <div class="session-rows">
        <div
          v-for="s in sessions"
          :key="s.id"
          class="history-entry"
          role="button"
          tabindex="0"
          :aria-pressed="current?.id === s.id"
          @keydown.enter.prevent="openSession(s)"
          @keydown.space.prevent="openSession(s)"
          @click="openSession(s)"
        >
          <div style="font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap">
            {{ s.title }}
          </div>
          <div style="font-size: 11px; color: var(--muted); margin-top: 2px">
            {{ s.mode === 'llm' ? '大模型' : '规则' }} · {{ s.created_at.slice(0, 16) }}
          </div>
        </div>
      </div>
    </el-card>

    <el-card class="conversation" body-style="padding: 0; display: flex; flex-direction: column; height: 100%; min-height: 0">
      <div style="padding: 10px 16px; border-bottom: 1px solid #eee; display: flex; justify-content: space-between; align-items: center">
        <span class="conversation-title">{{ current?.title || '智能助手' }}</span>
        <span>
          <el-tag v-if="auth.user?.role === 'viewer'" type="info" size="small" style="margin-right: 8px">
            只读角色：可查询，不能创建建议
          </el-tag>
          <el-tag :type="current?.mode === 'llm' ? 'success' : 'info'" size="small">{{ modeLabel }}</el-tag>
        </span>
      </div>

      <div :ref="bindChatBox" class="messages">
        <el-empty v-if="!messages.length" :description="loading ? '正在加载会话' : current ? '向智能体提问，或用下方示例开始' : '请先新建会话'" />
        <div v-for="(m, idx) in messages" :key="idx" style="margin-bottom: 14px">
          <div v-if="m.role === 'user'" style="text-align: right">
            <span style="display: inline-block; background: var(--accent); color: #fff; padding: 8px 12px; border-radius: 8px; max-width: 70%; text-align: left">
              {{ m.content }}
            </span>
          </div>
          <div v-else>
            <div v-if="m.fallback" style="margin-bottom: 6px">
              <el-tag type="warning" size="small">{{ m.fallback }}</el-tag>
            </div>
            <ToolTrace :calls="m.toolCalls" />
            <div
              v-if="m.content || m.streaming"
              data-testid="agent-answer"
              style="background: #fff; border: 1px solid #ebeef5; padding: 10px 12px; border-radius: 8px; white-space: pre-wrap; line-height: 1.7"
            >
              {{ m.content }}<span v-if="m.streaming" style="color: #909399">▍</span>
            </div>
          </div>
        </div>
      </div>

      <div style="border-top: 1px solid #eee; padding: 12px 16px">
        <div class="examples">
          <el-tag
            v-for="ex in examples"
            :key="ex"
            size="small"
            style="cursor: pointer"
            role="button"
            tabindex="0"
            @keydown.enter.prevent="useExample(ex)"
            @keydown.space.prevent="useExample(ex)"
            @click="useExample(ex)"
          >
            {{ ex }}
          </el-tag>
        </div>
        <div style="display: flex; gap: 8px">
          <el-input
            v-model="input"
            type="textarea"
            :rows="2"
            maxlength="2000"
            placeholder="输入问题，如：最近经营情况怎么样？"
            @keyup.ctrl.enter="send"
          />
          <el-button type="primary" :loading="sending" :disabled="!current || loading || creating" style="height: auto" @click="send">
            发送
          </el-button>
        </div>
        <div style="color: var(--muted); font-size: 12px; margin-top: 6px">
          Ctrl + Enter 发送。智能体只能创建建议草稿，审批与执行由人工完成。
        </div>
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.conversation-title { font-weight: 600; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.agent-workspace { display: flex; gap: 12px; height: calc(100dvh - 105px); min-height: 440px; }
.session-list { width: 240px; flex-shrink: 0; }
.session-rows { max-height: calc(100dvh - 174px); overflow-y: auto; }
.conversation { flex: 1; display: flex; flex-direction: column; min-height: 0; }
.messages { flex: 1; overflow-y: auto; padding: 16px; background: #fafbfb; overflow-wrap: anywhere; }
.examples { margin-bottom: 8px; display: flex; gap: 6px; flex-wrap: wrap; }
@media (max-width: 760px) {
  .agent-workspace { flex-direction: column; height: calc(100dvh - 80px); }
  .session-list { width: auto; }
  .session-list :deep(.el-card__body), .session-rows { display: flex; align-items: center; }
  .session-rows, .examples { overflow-x: auto; flex-wrap: nowrap; }
  .session-rows .history-entry { min-width: 158px; max-width: 190px; }
  .examples .el-tag { flex: none; }
  .messages { padding: 10px; }
}
</style>
