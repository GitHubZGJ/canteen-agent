import { defineStore } from 'pinia'
import { post } from '../api/http'
import type { UserInfo } from '../api/types'
import { browserSession, clearSession, currentSession, notifySessionChange } from './session'

export const useAuthStore = defineStore('auth', {
  state: () => ({ user: currentSession().user }),
  actions: {
    async login(username: string, password: string) {
      const data = await post<{ context: string; user: UserInfo }>('/api/auth/login', {
        username,
        password,
      })
      browserSession(data.user, data.context)
      this.user = currentSession().user
      notifySessionChange()
    },
    async logout() {
      const session = currentSession()
      await post('/api/auth/logout')
      if (currentSession() === session) {
        this.user = null
        clearSession()
        notifySessionChange()
      }
    },
  },
})
