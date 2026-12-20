<template>
  <el-button :disabled="disabled" @click="open">导出办件记录</el-button>
  <el-dialog v-model="visible" :title="`导出${labels[exportKind] || '办件记录'}`" width="520px" class="docket-export-dialog" :close-on-click-modal="!busy" :close-on-press-escape="!busy" :show-close="!busy" :before-close="beforeClose" append-to-body>
    <el-form label-position="top">
      <el-form-item label="导出范围">
        <el-radio-group v-model="scope" :disabled="busy" class="scope-options">
          <el-radio value="current">当前筛选结果</el-radio>
          <el-radio value="all">全部记录</el-radio>
          <el-radio value="range">指定提交时间</el-radio>
        </el-radio-group>
        <p class="export-hint">{{ scope === 'current' ? '按页面已查询的筛选条件导出，包含所有分页。' : scope === 'all' ? '导出此类办件的全部记录，不受页面筛选条件限制。' : '按提交时间筛选，包含开始和结束时刻。' }}</p>
      </el-form-item>
      <p v-if="scope === 'current'" class="export-hint">{{ filterSummary }}</p>
      <div v-if="scope === 'range'" class="export-dates">
        <el-form-item label="提交开始时间"><el-date-picker v-model="since" type="datetime" value-format="YYYY-MM-DD HH:mm:ss" placeholder="选择开始时间" :disabled="busy" /></el-form-item>
        <el-form-item label="提交结束时间"><el-date-picker v-model="until" type="datetime" value-format="YYYY-MM-DD HH:mm:ss" placeholder="选择结束时间" :disabled="busy" /></el-form-item>
      </div>
      <el-checkbox v-model="attachments" :disabled="busy">同时打包申请材料和已上传成品</el-checkbox>
      <p class="export-hint">有可用附件时下载 ZIP，内含 Excel 与对应材料；无附件时直接下载 Excel。</p>
      <div v-if="busy || finished" class="export-progress" aria-live="polite">
        <p>{{ finished ? '下载完成' : received ? `正在下载 · ${bytes(loaded)}${total ? ` / ${bytes(total)}` : ''}` : '正在生成文件，请稍候…' }}</p>
        <el-progress :percentage="finished ? 100 : percent" :indeterminate="busy && !total" :status="finished ? 'success' : undefined" />
      </div>
      <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />
    </el-form>
    <template #footer>
      <el-button @click="cancel">{{ busy ? '取消下载' : '关闭' }}</el-button>
      <el-button type="primary" :loading="busy" @click="download">{{ error ? '重试导出' : '开始导出' }}</el-button>
    </template>
  </el-dialog>
</template>
<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { fetchBlob, saveBlob, blobErrorDetail } from '@/utils/download'
const props = defineProps({ kind: { type: String, required: true }, filters: { type: Object, default: () => ({}) }, disabled: Boolean })
const labels = { change:'信息修改申请', leave:'请假申请', evpass:'电动车通行证补办', certificate:'证明开具', submission:'报送盖章', signphoto:'签字图查看申请', archive:'完整档案查看申请', export:'学生信息导出申请', feedback:'意见反馈' }
const visible = ref(false), busy = ref(false), finished = ref(false), error = ref('')
const exportKind = ref(''), scope = ref('current'), since = ref(''), until = ref(''), attachments = ref(false)
const loaded = ref(0), total = ref(0), received = ref(false)
const percent = computed(() => total.value ? Math.min(99, Math.floor(loaded.value * 100 / total.value)) : 0)
const filters = ref({})
const filterSummary = computed(() => [filters.value.keyword ? `关键词：${filters.value.keyword}` : '', filters.value.status ? `状态：${statusLabels[filters.value.status] || filters.value.status}` : '状态：全部', filters.value.start || filters.value.end ? `提交日期：${filters.value.start || '不限'} 至 ${filters.value.end || '不限'}` : '提交日期：不限'].filter(Boolean).join('；'))
const statusLabels = { open:'待处理', closed:'已办结', pending:'待审核', accepted:'已受理', correcting:'待补正', approved:'已通过', rejected:'已驳回', revoked:'已撤销', generated:'已生成', failed:'生成失败', unread:'未读', read:'已读', replied:'已回复' }
let controller
watch([scope, since, until, attachments], () => { error.value = ''; finished.value = false })
function open() {
  exportKind.value = props.kind
  filters.value = { ...props.filters }
  scope.value = 'current'; since.value = ''; until.value = ''; attachments.value = false
  error.value = ''; finished.value = false; visible.value = true
}
function bytes(value) { return value < 1048576 ? `${(value / 1024).toFixed(1)} KB` : `${(value / 1048576).toFixed(1)} MB` }
function cancel() { controller?.abort(); visible.value = false }
function beforeClose(done) { if (!busy.value) done() }
onBeforeUnmount(() => controller?.abort())
async function download() {
  if (busy.value) return
  error.value = ''; finished.value = false
  if (scope.value === 'range' && (!since.value || !until.value || since.value > until.value)) {
    error.value = '请选择有效的提交起止时间，开始不能晚于结束'; return
  }
  const params = new URLSearchParams({ ...(scope.value === 'current' ? filters.value : {}), scope: scope.value, attachments: String(attachments.value) })
  if (scope.value === 'range') { params.set('since', since.value); params.set('until', until.value) }
  controller = new AbortController()
  const current = controller
  busy.value = true; loaded.value = 0; total.value = 0; received.value = false
  try {
    const blob = await fetchBlob(`/api/docket-exports/${exportKind.value}?${params}`, (done, size) => {
      if (current.signal.aborted) return
      received.value = true; loaded.value = done; total.value = size
    }, current.signal)
    if (current.signal.aborted) return
    const suffix = blob.type.includes('zip') ? 'zip' : 'xlsx'
    const timestamp = new Date().toLocaleString('sv-SE').replace(/[-: ]/g, '').replace(',', '')
    saveBlob(blob, `${labels[exportKind.value]}_${timestamp}.${suffix}`)
    finished.value = true
  } catch (e) {
    if (!current.signal.aborted) error.value = await blobErrorDetail(e, '导出失败，请重试')
  } finally { busy.value = false }
}
</script>
<style scoped>
.scope-options { display: flex; flex-wrap: wrap; gap: 0 12px; }
.scope-options :deep(.el-radio) { margin-right: 0; }
.export-hint { width: 100%; color: var(--el-text-color-secondary); font-size: 13px; line-height: 1.7; margin: 8px 0; }
.export-dates { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 12px; }
.export-dates :deep(.el-date-editor) { width: 100%; }
.export-progress { margin: 20px 0; }
@media (max-width: 540px) { .export-dates { grid-template-columns: minmax(0,1fr); gap: 0; } }
</style>
