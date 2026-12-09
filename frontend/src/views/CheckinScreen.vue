<template>
  <ShareLayout class="checkin-screen" kind-label="签到" back-to="/attendance">
    <div class="screen-head">
      <h2>{{ info?.title || '签到' }}</h2>
      <el-button size="small" @click="fullScreen">全屏</el-button>
    </div>
    <div class="screen-body">
      <section v-if="info" class="screen-info" aria-label="签到信息">
        <div class="screen-deadline"><span>截止时间</span><strong>{{ formatDateTime(info.end_at) }}</strong></div>
        <p v-if="info.close_at !== info.end_at" class="screen-phases">到 {{ formatDateTime(info.present_until) }} 记到；{{ formatDateTime(info.close_at) }} 关闭新签到</p>
        <div v-if="info.remark" class="screen-description">
          <div class="screen-remark markdown-body" v-html="renderMarkdown(info.remark)" />
          <el-button v-if="longRemark" link type="primary" size="small" @click="showRemark = true">展开说明</el-button>
        </div>
        <ul class="screen-requirements">
          <li v-for="item in requirements" :key="item">{{ item }}</li>
        </ul>
      </section>
      <section class="screen-scan" aria-label="扫码签到">
        <div v-if="usable" class="screen-countdown" :class="{ urgent: remaining <= 5 }">
          <span>距离下次刷新</span><strong>{{ remaining }}</strong><span>秒</span>
        </div>
        <div class="screen-code" aria-live="polite">
          <img v-if="usable" :src="qr" alt="现场签到二维码" />
          <div v-else class="screen-placeholder">
            {{ error || (info?.status === 'paused' ? '签到已暂停' : info?.status === 'ended' ? '签到已结束' : info?.status === 'pending' ? '等待签到开始' : '正在获取二维码…') }}
          </div>
        </div>
        <p v-if="info" class="screen-stats">已签 <strong>{{ info.signed_count }}</strong> / 应签 {{ info.target_count }} 人<span>每 {{ info.interval }} 秒刷新</span></p>
        <el-button v-if="error" size="small" @click="refresh">重新连接</el-button>
      </section>
    </div>
  </ShareLayout>
  <el-dialog v-model="showRemark" title="签到说明" width="min(680px, calc(100% - 24px))" append-to-body>
    <div class="screen-full-remark markdown-body" v-html="renderMarkdown(info?.remark)" />
  </el-dialog>
</template>
<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRoute } from 'vue-router'
import ShareLayout from '@/components/share/ShareLayout.vue'
import { getCheckinQr } from '@/api/checkin'
import { makeQrDataUrl } from '@/utils/qr'
import { renderMarkdown, stripMarkdown } from '@/utils/markdown'
import { formatDateTime } from '@/utils/format'
import { SITE } from '@/utils/site'
import { errText } from '@/utils/request'
const route = useRoute()
const showRemark = ref(false)
const info = ref(null), qr = ref(''), error = ref(''), clock = ref(0)
let timer, pending = false, generation = 0, disposed = false, lastLink = ''
const usable = computed(() => !error.value && info.value?.status === 'ongoing' && qr.value && clock.value < info.value.expires_at)
const remaining = computed(() => Math.max(0, Math.ceil((info.value?.refresh_at || 0) - clock.value)))
const longRemark = computed(() => stripMarkdown(info.value?.remark || '').length > 32 || (info.value?.remark || '').split('\n').length > 2 || /!\[|<img|\|/.test(info.value?.remark || ''))
const requirements = computed(() => {
  const value = info.value
  if (!value) return []
  const items = []
  if (value.location) items.push(`在「${value.location.name || '指定地点'}」${value.location.radius_m}米范围内签到`)
  if (value.require_photo) items.push(value.camera_only ? '需要现场拍摄照片，不能从相册选择' : '需要上传一张照片')
  if (!value.location && !value.require_photo) items.push('无需定位和照片，扫码后确认到场')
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
.checkin-screen { padding: 14px 12px; }
.checkin-screen :deep(.share-card) { width: min(1100px, 100%); padding: 18px 22px; margin-bottom: 12px; }
.checkin-screen :deep(.share-head) { margin-bottom: 10px; }
.checkin-screen :deep(.share-logo) { width: 36px; height: 36px; }
.checkin-screen :deep(.share-site) { font-size: 14px; }
.checkin-screen :deep(.share-site-footer) { margin-bottom: -14px; }
.screen-head { display: flex; gap: 12px; align-items: center; justify-content: space-between; margin-bottom: 12px; }
.screen-head h2 { margin: 0; font-size: 24px; line-height: 1.3; overflow-wrap: anywhere; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; }
.screen-head .el-button { flex-shrink: 0; }
.screen-body { display: grid; grid-template-columns: minmax(0, 0.8fr) minmax(0, 1fr); align-items: center; gap: 32px; }
.screen-info { min-width: 0; padding: 20px; border-radius: 14px; background: var(--el-fill-color-light); }
.screen-deadline { display: flex; flex-direction: column; gap: 6px; }
.screen-deadline span { color: var(--el-text-color-secondary); font-size: 13px; }
.screen-deadline strong { font-size: 20px; }
.screen-phases { margin: 8px 0; color: var(--el-text-color-secondary); font-size: 13px; line-height: 1.6; }
.screen-description { margin-top: 16px; }
.screen-remark { overflow-wrap: anywhere; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; overflow: hidden; max-height: 5.4em; }
.screen-remark :deep(p) { margin: 0; }
.screen-remark :deep(img) { max-height: 70px; }
.screen-requirements { padding-left: 18px; margin: 12px 0 0; line-height: 1.7; overflow-wrap: anywhere; }
.screen-scan { min-width: 0; text-align: center; }
.screen-countdown { display: flex; justify-content: center; align-items: baseline; gap: 8px; padding: 8px; border-radius: 12px; background: var(--el-color-primary-light-9); color: var(--el-color-primary); font-weight: 600; }
.screen-countdown strong { font-size: 48px; line-height: 1; font-variant-numeric: tabular-nums; }
.screen-countdown.urgent { color: var(--el-color-warning); background: var(--el-color-warning-light-9); }
.screen-code { display: grid; place-items: center; margin: 10px auto; width: min(100%, 520px, calc(100dvh - 340px)); aspect-ratio: 1; background: white; border-radius: 14px; border: 1px solid var(--app-border); }
.screen-code img { width: 100%; height: 100%; object-fit: contain; border-radius: 14px; }
.screen-placeholder { padding: 20px; color: #606266; text-align: center; }
.screen-stats { margin: 0; line-height: 1.4; }
.screen-stats strong { font-size: 22px; color: var(--el-color-primary); }
.screen-stats span { margin-left: 16px; color: var(--el-text-color-secondary); font-size: 13px; }
.screen-full-remark { max-height: 70dvh; overflow: auto; overflow-wrap: anywhere; }
@media (max-width: 759px) and (orientation: portrait) {
  .checkin-screen { padding-top: 10px; }
  .checkin-screen :deep(.share-card) { padding: 12px 16px; }
  .checkin-screen :deep(.share-site) { font-size: 12px; }
  .checkin-screen :deep(.share-head) { gap: 8px; margin-bottom: 8px; }
  .checkin-screen :deep(.share-logo) { width: 30px; height: 30px; }
  .screen-head { margin-bottom: 10px; }
  .screen-head h2 { font-size: 20px; }
  .screen-body { grid-template-columns: minmax(0, 1fr); gap: 10px; }
  .screen-info { padding: 0; background: transparent; font-size: 13px; }
  .screen-deadline { flex-direction: row; flex-wrap: wrap; gap: 4px 10px; align-items: baseline; }
  .screen-deadline strong { font-size: 16px; }
  .screen-phases { margin: 4px 0; font-size: 12px; }
  .screen-description { margin-top: 6px; }
  .screen-remark { -webkit-line-clamp: 2; max-height: 3.6em; }
  .screen-requirements { margin: 6px 0 0; line-height: 1.5; }
  .screen-countdown { padding: 6px; font-size: 13px; }
  .screen-countdown strong { font-size: 40px; }
  .screen-code { width: min(100%, 350px, max(180px, calc(100dvh - 480px))); margin: 8px auto; }
  .screen-stats { font-size: 13px; }
  .screen-stats strong { font-size: 18px; }
}
@media (orientation: landscape) and (max-height: 600px) {
  .checkin-screen { padding-top: 8px; }
  .checkin-screen :deep(.share-card) { padding: 10px 18px; margin-bottom: 8px; }
  .checkin-screen :deep(.share-head) { margin-bottom: 6px; }
  .checkin-screen :deep(.share-logo) { width: 26px; height: 26px; }
  .screen-head { margin-bottom: 8px; }
  .screen-head h2 { font-size: 18px; }
  .screen-info { padding: 10px 14px; font-size: 12px; }
  .screen-deadline { flex-direction: row; flex-wrap: wrap; align-items: baseline; gap: 4px 8px; }
  .screen-deadline strong { font-size: 16px; }
  .screen-phases { margin: 4px 0; font-size: 12px; line-height: 1.4; }
  .screen-description { margin-top: 6px; }
  .screen-remark { -webkit-line-clamp: 2; max-height: 3.6em; }
  .screen-requirements { margin-top: 6px; line-height: 1.4; }
  .screen-countdown { padding: 4px; font-size: 12px; }
  .screen-countdown strong { font-size: 30px; }
  .screen-code { width: min(100%, max(150px, calc(100dvh - 240px))); margin: 6px auto; }
  .screen-stats { font-size: 12px; }
  .screen-stats strong { font-size: 16px; }
}
</style>
