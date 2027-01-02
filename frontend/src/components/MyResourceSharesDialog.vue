<!--
  我的资料分享：集中查看当前账号创建过的所有资料外链，避免忘了在哪份资料上分享过
-->
<template>
  <el-dialog
    v-model="visible"
    title="我的分享"
    :width="isMobile ? '92%' : '720px'"
    append-to-body
  >
    <div class="ms-head">
      <span>这里能看到你创建过的资料外链，有效链接可以直接复用，不用重新生成。</span>
      <el-button size="small" :loading="loading" @click="load">
        <el-icon><Refresh /></el-icon>
      </el-button>
    </div>

    <div v-loading="loading" class="ms-list">
      <p v-if="!loading && !orderedShares.length" class="ms-empty">还没有创建过资料外链</p>
      <div v-for="share in orderedShares" :key="share.id" class="ms-item">
        <div class="ms-main">
          <div class="ms-name">{{ share.resource_name }}</div>
          <div class="ms-meta">
            <el-tag :type="statusType(share.status)" size="small" effect="plain">
              {{ share.status_label }}
            </el-tag>
            <span>{{ expiryText(share) }}</span>
            <span>下载 {{ share.download_count || 0 }} 次</span>
          </div>
          <div class="ms-times">
            创建于 {{ formatDateTime(share.created_at) }}
            <span v-if="share.last_download_at">
              · 最近下载 {{ formatDateTime(share.last_download_at) }}
            </span>
          </div>
        </div>
        <div v-if="share.status === 'valid'" class="ms-actions">
          <el-button size="small" type="primary" @click="copyText(share.url)">复制</el-button>
          <el-button size="small" @click="openPage(share)">打开</el-button>
          <el-button size="small" type="danger" plain @click="revoke(share)">吊销</el-button>
        </div>
      </div>
    </div>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { listMyResourceShares, revokeMyResourceShare } from '@/api/resources'
import { useIsMobile } from '@/composables/useIsMobile'
import { copyText } from '@/utils/clipboard'
import { formatDateTime } from '@/utils/format'
import { errText } from '@/utils/request'
import { openShareInNewTab } from '@/utils/share-url'

const props = defineProps({
  modelValue: { type: Boolean, default: false }
})
const emit = defineEmits(['update:modelValue'])

const isMobile = useIsMobile()
const visible = computed({
  get: () => props.modelValue,
  set: (value) => emit('update:modelValue', value)
})

const loading = ref(false)
const shares = ref([])

// 有效的排前面，同状态内保持后端给的创建时间倒序
const orderedShares = computed(() => {
  return [...shares.value].sort(
    (a, b) => Number(b.status === 'valid') - Number(a.status === 'valid')
  )
})

function expiryText(share) {
  return share.expires_at
    ? `有效期至 ${formatDateTime(share.expires_at)}`
    : '永久有效'
}

function statusType(status) {
  if (status === 'valid') return 'success'
  if (status === 'expired') return 'info'
  return 'danger'
}

async function load() {
  loading.value = true
  try {
    shares.value = await listMyResourceShares()
  } catch (e) {
    ElMessage.error(errText(e, '我的分享加载失败'))
  } finally {
    loading.value = false
  }
}

function openPage(share) {
  if (!share?.token) return
  openShareInNewTab('resource', share.token)
}

async function revoke(share) {
  try {
    await ElMessageBox.confirm(
      `吊销后「${share.resource_name}」的这条外链立即失效；已经下载过的文件收不回来。`,
      '吊销外链',
      { type: 'warning', confirmButtonText: '吊销', cancelButtonText: '取消' }
    )
  } catch (e) {
    return
  }
  try {
    await revokeMyResourceShare(share.id)
    ElMessage.success('已吊销')
    await load()
  } catch (e) {
    ElMessage.error(errText(e, '吊销失败'))
  }
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) load()
  }
)
</script>

<style scoped>
.ms-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}

.ms-list {
  min-height: 80px;
  max-height: 60vh;
  overflow-y: auto;
}

.ms-empty {
  margin: 0;
  padding: 24px 0;
  text-align: center;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.ms-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px;
  margin-bottom: 10px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  background: var(--el-fill-color-lighter);
}

.ms-item:last-child {
  margin-bottom: 0;
}

.ms-main {
  flex: 1;
  min-width: 0;
}

.ms-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ms-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 10px;
  margin-top: 6px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.ms-times {
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.ms-actions {
  display: flex;
  align-items: center;
  flex-shrink: 0;
}

@media (max-width: 640px) {
  .ms-item {
    flex-wrap: wrap;
  }

  .ms-actions {
    width: 100%;
    justify-content: flex-end;
  }
}
</style>
