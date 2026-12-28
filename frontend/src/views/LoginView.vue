<script setup lang="ts">
import {
  ElButton, ElCard, ElForm, ElFormItem, ElInput, ElMessage, type FormInstance,
} from 'element-plus'
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const router = useRouter()
const auth = useAuthStore()
const formRef = ref<FormInstance>()
const loading = ref(false)
const form = reactive({ username: '', password: '' })
const rules = {
  username: [{ required: true, message: '请输入账号', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

async function onSubmit() {
  if (loading.value) return
  if (!window.isSecureContext) {
    ElMessage.error('请使用 HTTPS 或本机回环地址登录')
    return
  }
  loading.value = true
  try {
    await formRef.value?.validate()
    await auth.login(form.username, form.password)
    ElMessage.success('登录成功')
    router.push('/dashboard')
  } catch {
    // 错误消息由 http 拦截器统一弹出
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div
    style="min-height: 100dvh; display: grid; place-items: center; background: #eaf2f1"
  >
    <el-card style="width: min(390px, calc(100vw - 32px)); padding: 14px; box-sizing: border-box">
      <h2 style="margin: 0; font-size: 24px">校园食堂智能体</h2>
      <p style="color: var(--muted); margin: 6px 0 24px">
        登录后查看经营数据、备餐预测与建议工单
      </p>
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="onSubmit">
        <el-form-item label="账号" prop="username">
          <el-input v-model="form.username" placeholder="请输入账号" autocomplete="username" size="large" />
        </el-form-item>
        <el-form-item label="密码" prop="password">
          <el-input
            v-model="form.password"
            type="password"
            show-password
            placeholder="请输入密码"
            size="large"
            autocomplete="current-password"
          />
        </el-form-item>
        <el-button
          type="primary"
          size="large"
          style="width: 100%"
          :loading="loading"
          native-type="submit"
        >
          登录
        </el-button>
      </el-form>
    </el-card>
  </div>
</template>
