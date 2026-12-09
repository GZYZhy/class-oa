<template>
  <ShareLayout kind-label="滚动码签到" back-to="/attendance">
    <div class="screen-head"><h2>{{ info?.title || '滚动码签到' }}</h2><el-button @click="fullScreen">全屏</el-button></div>
    <div v-if="info" class="screen-info">
      <div v-if="info.remark" class="screen-remark markdown-body" v-html="renderMarkdown(info.remark)" />
      <div class="screen-deadline"><span>截止时间</span><strong>{{ formatDateTime(info.end_at) }}</strong></div>
      <p v-if="info.close_at !== info.end_at" class="screen-phases">到 {{ formatDateTime(info.present_until) }} 记到 · {{ formatDateTime(info.close_at) }} 关闭新签到</p>
      <ul class="screen-requirements">
        <li v-for="item in requirements" :key="item">{{ item }}</li>
      </ul>
    </div>
    <div v-if="usable" class="screen-countdown" :class="{ urgent: remaining <= 5 }">
      <span>距离下次刷新</span><strong>{{ remaining }}</strong><span>秒</span>
    </div>
    <div class="screen-code" aria-live="polite">
      <img v-if="usable" :src="qr" alt="现场滚动签到二维码" />
      <div v-else class="screen-placeholder">
        {{ error || (info?.status === 'paused' ? '签到已暂停' : info?.status === 'ended' ? '签到已结束' : info?.status === 'pending' ? '等待签到开始' : '正在获取二维码…') }}
      </div>
    </div>
    <p v-if="info" class="screen-stats">已签 <strong>{{ info.signed_count }}</strong> / 应签 {{ info.target_count }} 人 · 每 {{ info.interval }} 秒刷新</p>
    <p>请同学扫描现场二维码。固定分享链接不能直接取得签到资格。</p>
    <el-button v-if="error" @click="refresh">重新连接</el-button>
  </ShareLayout>
</template>
<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRoute } from 'vue-router'
import ShareLayout from '@/components/share/ShareLayout.vue'
import { getCheckinQr } from '@/api/checkin'
import { makeQrDataUrl } from '@/utils/qr'
import { renderMarkdown } from '@/utils/markdown'
import { formatDateTime } from '@/utils/format'
import { SITE } from '@/utils/site'
import { errText } from '@/utils/request'
const route = useRoute()
const info = ref(null), qr = ref(''), error = ref(''), clock = ref(0)
let timer, pending = false, generation = 0, disposed = false, lastLink = ''
const usable = computed(() => !error.value && info.value?.status === 'ongoing' && qr.value && clock.value < info.value.expires_at)
const remaining = computed(() => Math.max(0, Math.ceil((info.value?.refresh_at || 0) - clock.value)))
const requirements = computed(() => {
  const value = info.value
  if (!value) return []
  const items = ['仅限本次范围内的同学，登录本人账号后签到']
  if (value.location) items.push(`在「${value.location.name || '指定地点'}」${value.location.radius_m}米范围内签到`)
  else items.push('无需定位')
  if (value.require_photo) items.push(value.camera_only ? '需要现场拍摄照片，不能从相册选择' : '需要上传一张照片')
  else items.push('无需上传照片')
  return items
})
async function refresh() {
  if (pending || disposed || document.hidden || navigator.onLine === false) return
  pending = true
  const requestId = ++generation
  const before = performance.now()
  try {
    const value = await getCheckinQr(route.params.id)
    if (disposed || requestId !== generation) return
    // 以服务端时钟校准，额外扣除请求耗时，绝不多展示一轮失效码。
    clock.value = value.server_time + (performance.now() - before) / 1000
    info.value = value
    if (!value.link) { qr.value = ''; lastLink = '' }
    else if (value.link !== lastLink) {
      const encoded = await makeQrDataUrl(value.link, { logoUrl: SITE.logoUrl })
      if (disposed || requestId !== generation) return
      qr.value = encoded
      lastLink = value.link
    }
    error.value = ''
  } catch (e) {
    if (disposed || requestId !== generation) return
    qr.value = ''
    lastLink = ''
    error.value = errText(e, '连接中断，请重新连接')
  } finally { if (requestId === generation) pending = false }
}
function fullScreen() { document.documentElement.requestFullscreen?.().catch(() => {}) }
function invalidate() { generation++; pending = false; qr.value = ''; lastLink = '' }
function offline() { invalidate(); error.value = '网络已断开，请重新连接' }
function visible() { invalidate(); if (!document.hidden) refresh() }
onMounted(() => {
  refresh()
  let previous = performance.now(), elapsed = 0
  timer = setInterval(() => {
    const now = performance.now()
    const step = (now - previous) / 1000
    previous = now
    clock.value += step
    elapsed += step
    if (elapsed >= 2 || (!error.value && info.value?.refresh_at && clock.value >= info.value.refresh_at)) { elapsed = 0; refresh() }
  }, 250)
  document.addEventListener('visibilitychange', visible)
  window.addEventListener('offline', offline)
  window.addEventListener('online', visible)
})
onBeforeUnmount(() => { disposed = true; generation++; clearInterval(timer); document.removeEventListener('visibilitychange', visible); window.removeEventListener('offline', offline); window.removeEventListener('online', visible) })
</script>
<style scoped>
.screen-head { display: flex; gap: 16px; align-items: center; justify-content: space-between; flex-wrap: wrap; }
.screen-code { display: grid; place-items: center; margin: 16px auto; width: min(100%, 520px); aspect-ratio: 1; background: white; border-radius: 20px; border: 1px solid var(--app-border); }
.screen-code img { width: 100%; height: 100%; object-fit: contain; border-radius: 20px; }
.screen-placeholder { padding: 24px; color: #606266; text-align: center; }
.screen-info { padding: 16px 18px; margin: 14px 0; border-radius: 14px; background: var(--el-fill-color-light); }
.screen-remark { margin: 0 0 12px; overflow-wrap: anywhere; text-align: left; }
.screen-deadline { display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; }
.screen-deadline span { color: var(--el-text-color-secondary); }
.screen-deadline strong { font-size: 18px; }
.screen-phases { margin: 8px 0; color: var(--el-text-color-secondary); font-size: 13px; text-align: left; }
.screen-requirements { padding-left: 20px; margin: 12px 0 0; line-height: 1.8; overflow-wrap: anywhere; }
.screen-countdown { display: flex; justify-content: center; align-items: baseline; gap: 10px; padding: 12px; border-radius: 14px; background: var(--el-color-primary-light-9); color: var(--el-color-primary); font-weight: 600; }
.screen-countdown strong { font-size: clamp(40px, 8vw, 60px); line-height: 1; font-variant-numeric: tabular-nums; }
.screen-countdown.urgent { color: var(--el-color-warning); background: var(--el-color-warning-light-9); }
.screen-stats strong { font-size: 22px; color: var(--el-color-primary); }
.screen-stats, .screen-stats ~ p { text-align: center; line-height: 1.8; }
</style>
