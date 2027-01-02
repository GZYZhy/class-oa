<!--
  资料分享弹窗：先展示我在这份资料上创建过的有效外链，没有或主动新建时才生成新链接

  外链落地在 /share/resource/{token}（share/ShareResource.vue），拿到链接的人
  不需要登录就能下载。有效期四档由分享人自己选；创建人可以在弹窗里复制、打开、
  查看二维码或吊销自己的外链。
-->
<template>
  <el-dialog
    v-model="visible"
    title="分享资料"
    :width="isMobile ? '92%' : '520px'"
    append-to-body
    :close-on-click-modal="false"
    @closed="reset"
  >
    <div class="rs-head">
      <div class="rs-name">{{ resource?.name || '' }}</div>
      <div class="rs-sub">拿到链接的人无需登录即可下载</div>
    </div>

    <div v-loading="loadingShares" class="rs-body">
      <template v-if="!loadingShares">
        <template v-if="validLinks.length && !showCreate">
          <div class="rs-existing-head">
            <span>已创建的外链</span>
            <span class="rs-existing-count">{{ validLinks.length }} 条有效</span>
          </div>
          <div v-for="link in validLinks" :key="link.id" class="rs-existing-item">
            <div class="rs-link">
              <el-input :model-value="link.url" readonly />
              <el-button type="primary" @click="copyText(link.url)">复制</el-button>
            </div>
            <div class="rs-item-meta">
              <span>{{ expiryText(link) }}</span>
              <span>下载 {{ link.download_count || 0 }} 次</span>
              <span class="rs-item-actions">
                <el-button link type="primary" size="small" @click="selectQr(link)">二维码</el-button>
                <el-button link type="primary" size="small" @click="openPage(link)">打开</el-button>
                <el-button link type="danger" size="small" @click="revoke(link)">吊销</el-button>
              </span>
            </div>
            <div v-if="qrLinkId === link.id && qrDataUrl" class="rs-qr-wrap">
              <img :src="qrDataUrl" class="rs-qr" alt="分享二维码" />
            </div>
          </div>
        </template>

        <template v-if="showCreate || !validLinks.length">
          <div class="rs-label">{{ validLinks.length ? '新建一条链接' : '链接有效期' }}</div>
          <el-radio-group v-model="days" class="rs-days">
            <el-radio-button v-for="opt in DAY_OPTIONS" :key="opt.value" :value="opt.value">
              {{ opt.label }}
            </el-radio-button>
          </el-radio-group>
          <p class="rs-tip">
            到期后链接自动失效；管理员也可以随时在后台吊销，不用等到期。
          </p>
        </template>
      </template>
    </div>

    <template #footer>
      <template v-if="loadingShares">
        <el-button @click="visible = false">关闭</el-button>
      </template>
      <template v-else-if="showCreate || !validLinks.length">
        <el-button @click="cancelCreate">{{ validLinks.length ? '取消' : '关闭' }}</el-button>
        <el-button type="primary" :loading="creating" @click="submit">创建外链</el-button>
      </template>
      <template v-else>
        <el-button @click="showCreate = true">新建一条链接</el-button>
        <el-button type="primary" @click="visible = false">完成</el-button>
      </template>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  createResourceShare,
  listMyResourceShares,
  revokeMyResourceShare
} from '@/api/resources'
import { useIsMobile } from '@/composables/useIsMobile'
import { copyText } from '@/utils/clipboard'
import { formatDateTime } from '@/utils/format'
import { makeQrDataUrl } from '@/utils/qr'
import { errText } from '@/utils/request'
import { openShareInNewTab } from '@/utils/share-url'
import { SITE } from '@/utils/site'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  /** 要分享的资料：{ id, name, category, size, download_name } */
  resource: { type: Object, default: null }
})
const emit = defineEmits(['update:modelValue'])

// 四档有效期和后端 resource_service.SHARE_DAY_CHOICES 一一对应
const DAY_OPTIONS = [
  { value: 1, label: '1 天' },
  { value: 7, label: '7 天' },
  { value: 30, label: '30 天' },
  { value: 0, label: '永久' }
]

const isMobile = useIsMobile()
const visible = computed({
  get: () => props.modelValue,
  set: (value) => emit('update:modelValue', value)
})

const days = ref(7)
const loadingShares = ref(false)
const creating = ref(false)
const showCreate = ref(false)
const myShares = ref([])
const qrLinkId = ref(null)
const qrDataUrl = ref('')

const validLinks = computed(() => myShares.value.filter((link) => link.status === 'valid'))

function expiryText(link) {
  return link?.expires_at
    ? `有效期至 ${formatDateTime(link.expires_at)}`
    : '永久有效'
}

async function loadShares(preferToken = '') {
  if (!props.resource?.id) return
  loadingShares.value = true
  try {
    const rows = await listMyResourceShares(props.resource.id)
    myShares.value = rows || []
    const valid = myShares.value.filter((link) => link.status === 'valid')
    const target = valid.find((link) => link.token === preferToken)
      || valid.find((link) => link.id === qrLinkId.value)
      || valid[0]
    qrLinkId.value = target?.id ?? null
    if (target) {
      await makeQr(target.url)
    } else {
      qrDataUrl.value = ''
    }
  } catch (e) {
    ElMessage.error(errText(e, '外链加载失败'))
  } finally {
    loadingShares.value = false
  }
}

async function makeQr(url) {
  qrDataUrl.value = ''
  if (!url) return
  try {
    qrDataUrl.value = await makeQrDataUrl(url, { logoUrl: SITE.logoUrl })
  } catch (e) {
    // 二维码只是方便转发的补充，生成失败照样能复制链接
    ElMessage.error('二维码生成失败，可以直接复制链接')
  }
}

async function selectQr(link) {
  qrLinkId.value = link.id
  await makeQr(link.url)
}

async function submit() {
  if (!props.resource?.id) return
  creating.value = true
  try {
    const created = await createResourceShare(props.resource.id, days.value)
    showCreate.value = false
    ElMessage.success('外链已创建')
    await loadShares(created.token)
  } catch (e) {
    ElMessage.error(errText(e, '创建外链失败'))
  } finally {
    creating.value = false
  }
}

function cancelCreate() {
  if (validLinks.value.length) {
    showCreate.value = false
  } else {
    visible.value = false
  }
}

function openPage(link) {
  if (!link?.token) return
  openShareInNewTab('resource', link.token)
}

async function revoke(link) {
  try {
    await ElMessageBox.confirm(
      `吊销后这条外链立即失效；已经下载过的文件收不回来。`,
      '吊销外链',
      { type: 'warning', confirmButtonText: '吊销', cancelButtonText: '取消' }
    )
  } catch (e) {
    return // 用户取消
  }
  try {
    await revokeMyResourceShare(link.id)
    ElMessage.success('已吊销')
    if (qrLinkId.value === link.id) qrLinkId.value = null
    await loadShares()
  } catch (e) {
    ElMessage.error(errText(e, '吊销失败'))
  }
}

function reset() {
  days.value = 7
  loadingShares.value = false
  creating.value = false
  showCreate.value = false
  myShares.value = []
  qrLinkId.value = null
  qrDataUrl.value = ''
}

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return
    showCreate.value = false
    days.value = 7
    qrLinkId.value = null
    qrDataUrl.value = ''
    loadShares()
  }
)
</script>

<style scoped>
.rs-head {
  margin-bottom: 16px;
}

.rs-name {
  font-size: 16px;
  font-weight: 600;
  line-height: 1.5;
  color: var(--el-text-color-primary);
  word-break: break-word;
}

.rs-sub {
  margin-top: 6px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.rs-body {
  min-height: 56px;
}

.rs-existing-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
  font-size: 14px;
  color: var(--el-text-color-regular);
}

.rs-existing-count {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.rs-existing-item {
  padding: 12px;
  margin-bottom: 10px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  background: var(--el-fill-color-lighter);
}

.rs-existing-item:last-child {
  margin-bottom: 0;
}

.rs-item-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 12px;
  margin-top: 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.rs-item-actions {
  display: inline-flex;
  align-items: center;
  margin-left: auto;
}

.rs-label {
  margin-bottom: 8px;
  font-size: 14px;
  color: var(--el-text-color-regular);
}

.rs-days {
  flex-wrap: wrap;
}

.rs-tip {
  margin: 12px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}

.rs-link {
  display: flex;
  gap: 8px;
}

.rs-qr-wrap {
  display: flex;
  justify-content: center;
  margin-top: 14px;
}

.rs-qr {
  width: 180px;
  height: 180px;
}
</style>
