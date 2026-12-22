import { defineStore } from 'pinia'
import { post } from '../api/http'
import type { UserInfo } from '../api/types'
import { clearSession, restoreSession } from './session'

export const useAuthStore = defineStore('auth', {
  state: () => restoreSession(localStorage),
  actions: {
    async login(username: string, password: string) {
      const data = await post<{ token: string; user: UserInfo }>('/api/auth/login', {
        username,
        password,
      })
      this.token = data.token
      this.user = data.user
      localStorage.setItem('token', data.token)
      localStorage.setItem('user', JSON.stringify(data.user))
    },
    logout() {
      this.token = ''
      this.user = null
      clearSession(localStorage)
    },
  },
})
