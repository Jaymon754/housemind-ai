import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '@/api'
import type { Health, Meta } from '@/types'

export const useAppStore = defineStore('app', () => {
  const meta = ref<Meta | null>(null)
  const health = ref<Health | null>(null)
  const loading = ref(false)
  const error = ref('')
  let loaded = false
  let pending: Promise<void> | null = null

  async function load(force = false) {
    if (pending) return pending
    if (loaded && !force) return
    loading.value = true
    error.value = ''
    // Keep one initial metadata request so parallel page components adopt
    // the same anonymous visitor cookie before opening private API resources.
    pending = Promise.all([api.meta(), api.health()])
      .then(([m, h]) => {
        meta.value = m
        health.value = h
        loaded = true
      })
      .catch((err: unknown) => {
        error.value = err instanceof Error ? err.message : '无法连接分析服务'
      })
      .finally(() => {
        loading.value = false
        pending = null
      })
    return pending
  }

  return { meta, health, loading, error, load }
})
