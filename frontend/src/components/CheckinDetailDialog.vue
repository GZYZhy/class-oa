<template>
  <el-dialog append-to-body v-model="visible" width="780px">
    <!-- 标题就是列表里那一列，修改按钮跟在标题后面，不再单独占一行 -->
    <template #header>
      <div class="cd-header">
        <span class="cd-header-title">{{ detail.title || '签到明细' }}</span>
        <el-button link type="primary" size="small" @click="editTitle">修改</el-button>
        <!-- 活跃期间每 5 秒自动刷新：操作或弹窗进行中时暂停，且不能手动强刷 -->
        <RefreshTicker
          v-if="pollingActive"
          :busy="refreshing"
          :disabled="refreshBlocked"
          @refresh="refreshDetail"
        />
      </div>
    </template>
    <div v-loading="loading" class="cd-body">
      <div v-if="detail.mode === 'rolling'" class="cd-line">
        <span>签到方式：滚动二维码 · {{ detail.qr_interval }}秒刷新</span>
        <el-button v-if="canManage" link type="primary" @click="openScreen">打开投屏</el-button>
      </div>
      <div class="cd-meta">
        <el-tag
          :type="detail.status === 'pending' || detail.status === 'paused' ? 'warning' : detail.status === 'ongoing' ? 'success' : 'info'"
          size="small"
        >
          {{ detail.status === 'pending' ? '未开始'
            : detail.status === 'paused' ? '已暂停'
              : detail.status === 'ongoing' ? '进行中' : '已结束' }}
        </el-tag>
        <span class="cd-sub">
          {{ detail.created_by_name }} 发布于 {{ formatDateTime(detail.created_at) }}
        </span>
      </div>
      <div v-if="detail.remark" class="cd-remark-row">
        <span class="cd-label">说明</span>
        <div
          class="cd-remark-text markdown-body"
          v-html="renderMarkdown(detail.remark)"
        ></div>
      </div>
      <div v-if="detail.start_at" class="cd-line">
        <span class="cd-label">开始时间</span>
        <span>{{ formatDateTime(detail.start_at) }}</span>
      </div>
      <div class="cd-line">
        <span class="cd-label">截止时间</span>
        <span>{{ formatDateTime(detail.end_at) }}</span>
        <span v-if="detail.closed_at" class="cd-sub">
          （已于 {{ formatDateTime(detail.closed_at) }} 结束）
        </span>
        <!-- 只有进行中才能提醒；延长只在正常时段（宽限期、迟到期内后端也会拒） -->
        <template v-if="detail.status === 'ongoing'">
          <!-- 延长是写操作，只给管理员/发起者；催一催不动结果，所有班委都能点 -->
          <el-button v-if="canManage && detail.can_extend" link type="primary" size="small" :loading="extending"
            @click="extend">
            延长5分钟
          </el-button>
          <el-button link type="warning" size="small" :loading="reminding"
            @click="remind">
            提醒未签到
          </el-button>
        </template>
      </div>
      <div v-if="detail.grace_minutes || detail.late_minutes" class="cd-line">
        <span class="cd-label">时间规则</span>
        <span>宽限 {{ detail.grace_minutes || 0 }} 分钟 · 迟到期 {{ detail.late_minutes || 0 }} 分钟</span>
        <span class="cd-sub">到 {{ formatDateTime(detail.present_until) }} 记到，{{ formatDateTime(detail.close_at) }} 关闭新签到</span>
      </div>
      <div class="cd-line">
        <span class="cd-label">签到情况</span>
        <span>{{ detail.signed_count }} / {{ detail.target_count }} 人已签</span>
        <span v-if="detail.require_photo" class="cd-sub">
          （{{ detail.camera_only ? '需现场拍照' : '需上传照片' }}）
        </span>
        <!-- 一张张点开核对太慢，有照片就给一个整包下载 -->
        <el-button
          v-if="photoCount"
          link
          type="primary"
          size="small"
          :loading="downloadingPhotos"
          @click="downloadPhotos"
        >
          下载全部照片（{{ photoCount }}）
        </el-button>
      </div>

      <!-- 地图只读展示：班委核对一下当时要求的位置和半径 -->
      <div v-if="detail.location" class="cd-location">
        <div class="cd-line">
          <span class="cd-label">签到地点</span>
          <span>{{ detail.location.name || '未命名地点' }}</span>
          <span class="cd-sub">
            允许半径 {{ detail.location.radius_m }} 米
          </span>
        </div>
        <MapPicker :model-value="{ lat: detail.location.lat, lng: detail.location.lng }"
          :radius="detail.location.radius_m" readonly />
      </div>

      <el-table :data="detail.targets" max-height="360" size="small" class="cd-table">
        <el-table-column prop="student_name" label="姓名" width="90" />
        <el-table-column prop="student_no" label="学号" width="120" />
        <el-table-column label="出勤状态" width="130">
          <template #default="{ row }">
            <!-- 结算后和点名记录一样，逐人改状态；改的是生成的那条考勤明细 -->
            <el-select
              v-if="detail.finalized_at && detail.attendance_record_id"
              :model-value="row.status"
              size="small"
              :disabled="savingStatus || !canManage"
              @change="(value) => changeStatus(row, value)"
            >
              <el-option label="到" value="present" />
              <el-option label="迟到" value="late" />
              <el-option label="请假" value="leave" />
              <el-option label="无应答" value="absent" />
            </el-select>
            <el-tag v-else-if="row.signed_at" :type="row.status === 'late' ? 'warning' : 'success'" size="small">{{ row.status === 'late' ? '迟到' : '到' }}</el-tag>
            <el-tag v-else-if="row.on_leave" type="warning" size="small">请假中</el-tag>
            <el-tag v-else type="danger" size="small" effect="plain">未签到</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="距离" width="90">
          <template #default="{ row }">
            <span v-if="row.distance_m != null">{{ row.distance_m }} 米</span>
            <span v-else class="cd-sub">—</span>
          </template>
        </el-table-column>
        <el-table-column label="签到时间" width="150">
          <template #default="{ row }">
            {{ row.signed_at ? formatDateTime(row.signed_at) : '—' }}
            <div v-if="row.arrival_at && formatDateTime(row.arrival_at) !== formatDateTime(row.signed_at)" class="cd-sub">
              进入于 {{ formatDateTime(row.arrival_at).slice(11, 16) }}
            </div>
          </template>
        </el-table-column>
        <el-table-column label="照片">
          <template #default="{ row }">
            <el-button v-if="row.photo_url" link type="primary" @click="openPhoto(row)">
              查看照片
            </el-button>
            <span v-else class="cd-sub">—</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="72" align="center">
          <template #default="{ row }">
            <el-button
              link
              type="danger"
              size="small"
              :disabled="savingStatus || !canManage || (detail.targets?.length || 0) <= 1"
              :loading="removingNo === row.student_no"
              @click="removeTarget(row)"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <p class="cd-tip">
        结算后「请假」指截止时刻持有已批准的请假；既没签到又没请假的算无应答。
        请假同学如果也签了到，按「已签到」算。
      </p>
    </div>
    <template #footer>
      <!-- 只导这一次签到：谁签了、几点签的、离多远、最终出勤状态。
           有照片时后端会连照片一起打包，按钮文案跟着说明 -->
      <el-button v-if="userStore.isAdmin" :disabled="loading || savingStatus || !detail.id" @click="previewRecordPdf">导出签到表</el-button>
      <el-button :loading="exportingDetail" @click="exportDetail">{{ exportLabel }}</el-button>
      <el-button @click="visible = false">关闭</el-button>
    </template>
  </el-dialog>

  <FileViewer v-model="recordPdf.visible" :file-url="recordPdf.url" :download-url="recordPdf.url + '?download=1'"
    :file-name="recordPdf.name" :download-name="recordPdf.name" title="考勤签到记录" />

  <!-- 看照片和看证明材料用同一个预览框：能缩放、旋转、下载 -->
  <FileViewer
    v-model="photoViewer.visible"
    :file-url="photoViewer.url"
    :file-name="photoViewer.fileName"
    :title="`${photoViewer.studentName} 的签到照片`"
  />
</template>

<script setup>
function openScreen() { window.open('/#/checkin-screen/' + detail.value.id, '_blank', 'noopener,noreferrer') }

import { computed, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import MapPicker from '@/components/MapPicker.vue'
import FileViewer from '@/components/FileViewer.vue'
import RefreshTicker from '@/components/RefreshTicker.vue'
import {
  checkinPhotosExportUrl,
  extendCheckin,
  getCheckin,
  remindCheckin,
  removeCheckinTarget,
  updateCheckinTitle
} from '@/api/checkin'
import { checkinDetailExportUrl, updateAttendanceItem } from '@/api/attendance'
import { blobErrorDetail, downloadFile, fetchBlob, saveBlob } from '@/utils/download'
import { formatDateTime } from '@/utils/format'
import { renderMarkdown } from '@/utils/markdown'
import { errText } from '@/utils/request'
import { useUserStore } from '@/store/user'

const emit = defineEmits(['updated'])
const userStore = useUserStore()
const recordPdf = reactive({ visible: false, url: '', name: '' })
function previewRecordPdf() {
  if (!userStore.isAdmin || !detail.value.id) return
  recordPdf.url = `/api/checkins/${detail.value.id}/pdf`
  recordPdf.name = `${detail.value.title || '签到'}_签到记录.pdf`
  recordPdf.visible = true
}
const visible = ref(false)
const loading = ref(false)
const refreshing = ref(false)
const savingStatus = ref(false)
const removingNo = ref('')
const removingBusy = ref(false)
const extending = ref(false)
const reminding = ref(false)
const titleEditing = ref(false)
const detail = ref({ targets: [] })

// 照片预览框的状态。只是交给 FileViewer 用，不改签到数据
const photoViewer = ref({ visible: false, url: '', fileName: '', studentName: '' })
const downloadingPhotos = ref(false)
const exportingDetail = ref(false)

/**
 * 这场签到的管理权：管理员，或发布人
 *
 * 只影响延长 / 改出勤状态这些写操作；提醒、改标题、看照片、导出明细
 * 都不看它（和后端口径一致）
 */
const canManage = computed(() => {
  if (userStore.isAdmin) return true
  return !!detail.value.created_by_no &&
    detail.value.created_by_no === userStore.info?.student_no
})

/** 有人交了照片才显示整包下载；照片可能已被清理，后端会再判一次 */
const photoCount = computed(
  () => (detail.value.targets || []).filter((row) => row.photo_url).length
)

/** 活跃期间（正常时段、宽限期、迟到期）才自动刷新；未开始和已结束不轮询 */
const pollingActive = computed(() =>
  visible.value && !!detail.value.id &&
  (detail.value.status === 'ongoing' || detail.value.status === 'paused')
)

/** 这些操作/弹窗进行中时，自动刷新和手动强刷都暂停，避免覆盖手上的数据 */
const refreshBlocked = computed(() =>
  loading.value || savingStatus.value || removingBusy.value || !!removingNo.value ||
  extending.value || reminding.value || downloadingPhotos.value || exportingDetail.value ||
  titleEditing.value || photoViewer.value.visible || recordPdf.visible
)

/** 拉一次最新明细；自动和手动都走这里，失败静默等下一轮 */
async function refreshDetail() {
  if (!pollingActive.value || refreshing.value || refreshBlocked.value) return
  const id = detail.value.id
  refreshing.value = true
  try {
    const updated = await getCheckin(id)
    // 回来时弹窗已关、切换了签到，或期间开始了写操作/弹窗：丢弃过期结果
    if (!visible.value || detail.value.id !== id || refreshBlocked.value) return
    detail.value = updated
  } catch {
    /* 轮询失败静默，等下一轮 */
  } finally {
    refreshing.value = false
  }
}

/** 打包下载全部签到照片（zip，文件名用签到标题） */
async function downloadPhotos() {
  downloadingPhotos.value = true
  try {
    const title = (detail.value.title || '签到').replace(/[\\/:*?"<>|]/g, '_')
    await downloadFile(checkinPhotosExportUrl(detail.value.id), `${title}_签到照片.zip`)
  } catch (e) {
    ElMessage.error(errText(e, '下载失败'))
  } finally {
    downloadingPhotos.value = false
  }
}

/** 有人交了照片就说明会打包，按钮提前讲清楚，免得下完才发现还带了个 zip */
const exportLabel = computed(() => (photoCount.value ? '导出明细（含照片）' : '导出明细'))

/** 导出这一次签到的逐人明细：有照片时是 zip（表 + 照片），否则是 xlsx */
async function exportDetail() {
  if (!detail.value.id) return
  exportingDetail.value = true
  try {
    const title = (detail.value.title || '签到').replace(/[\\/:*?"<>|]/g, '_')
    const day = String(detail.value.closed_at || detail.value.end_at || '').slice(0, 10)
    const blob = await fetchBlob(checkinDetailExportUrl(detail.value.id))
    // 扩展名跟内容走，和收集导出一个道理：把 zip 存成 .xlsx 双击打不开
    const isZip = (blob.type || '').includes('zip')
    saveBlob(
      blob,
      `签到明细_${day || '未记录'}_${title}.${isZip ? 'zip' : 'xlsx'}`
    )
  } catch (e) {
    ElMessage.error(await blobErrorDetail(e, '导出失败'))
  } finally {
    exportingDetail.value = false
  }
}

/** 打开详情。参数是列表行也行，只用到 id */
async function open(row) {
  visible.value = true
  loading.value = true
  detail.value = { targets: [] }
  try {
    detail.value = await getCheckin(row.id)
  } catch (e) {
    ElMessage.error(errText(e, '读取签到明细失败'))
    visible.value = false
  } finally {
    loading.value = false
  }
}

/**
 * 查看签到照片
 *
 * 复用证明材料那个预览框：FileViewer 走 axios 带登录态取图，
 * 还能缩放、旋转、下载。签到页上传前统一压成 JPEG，文件名给 .jpg 即可判成图片。
 */
function openPhoto(row) {
  photoViewer.value = {
    visible: true,
    url: row.photo_url,
    fileName: `${row.student_name}_签到照片.jpg`,
    studentName: row.student_name
  }
}

/**
 * 改签到标题
 *
 * 列表的「标题」列显示的就是它，所以改完要通知父组件刷新列表。
 * 结束后也能改；标题不能为空，否则列表里认不出是哪次签到
 */
async function editTitle() {
  if (titleEditing.value) return
  titleEditing.value = true
  try {
    let value
    try {
      const res = await ElMessageBox.prompt('改签到标题', '标题', {
        confirmButtonText: '保存',
        cancelButtonText: '取消',
        inputValue: detail.value.title || '',
        inputPlaceholder: '例如：周六晚点名',
        inputPattern: /\S/,
        inputErrorMessage: '标题不能为空'
      })
      value = res.value
    } catch {
      return
    }
    const title = (value || '').trim()
    try {
      const updated = await updateCheckinTitle(detail.value.id, title)
      detail.value.title = updated.title
      ElMessage.success('标题已修改')
      emit('updated')
    } catch (e) {
      ElMessage.error(errText(e, '修改标题失败'))
    }
  } finally {
    titleEditing.value = false
  }
}

/**
 * 截止时间往后推 5 分钟
 *
 * 可以反复点；列表里那一行的截止时间也要跟着变，所以通知父组件刷新。
 */
async function extend() {
  extending.value = true
  try {
    detail.value = await extendCheckin(detail.value.id)
    ElMessage.success('已延长5分钟')
    emit('updated')
  } catch (e) {
    ElMessage.error(errText(e, '延长失败'))
  } finally {
    extending.value = false
  }
}

/** 给还没签到的人发站内信，已签到的不会再收到 */
async function remind() {
  reminding.value = true
  try {
    const res = await remindCheckin(detail.value.id)
    ElMessage.success(
      res.reminded > 0
        ? `已提醒 ${res.reminded} 名未签到的同学`
        : '没有未签到的同学'
    )
  } catch (e) {
    ElMessage.error(errText(e, '提醒失败'))
  } finally {
    reminding.value = false
  }
}

/**
 * 改某人结算后的出勤状态
 *
 * 不新开接口：读写的就是结算生成的那条考勤明细，
 * 这样「点名记录」和「签到详情」看到的是同一份数据。
 */
async function changeStatus(row, status) {
  if (status === row.status) return
  savingStatus.value = true
  try {
    const record = await updateAttendanceItem(
      detail.value.attendance_record_id, row.student_no, status
    )
    // 以服务端返回的明细为准，避免两边各改各的
    const byNo = Object.fromEntries((record.items || []).map((i) => [i.student_no, i.status]))
    for (const target of detail.value.targets) {
      if (byNo[target.student_no]) target.status = byNo[target.student_no]
    }
    ElMessage.success('已修改')
    // 结算后的签到行显示的就是这四个计数，改完要让列表跟着变
    emit('updated')
  } catch (e) {
    ElMessage.error(errText(e, '修改失败'))
  } finally {
    savingStatus.value = false
  }
}

const STATUS_TEXT = { present: '到', late: '迟到', leave: '请假', absent: '无应答' }

/**
 * 把一个人从这次签到范围里移除，不可恢复
 *
 * 未结算：删掉他的签到目标，他之后不能再签；已签的连同签到记录和照片一起删。
 * 已结算：结算生成的考勤明细也会同步删掉，范围标记与计数据此重算。
 */
async function removeTarget(row) {
  if (!canManage.value) return ElMessage.warning('只有管理员或这场签到的发起者可以移出范围')
  if ((detail.value.targets?.length || 0) <= 1) return ElMessage.warning('范围里最后一位同学不能删除')
  const name = row.student_name ? `${row.student_name}（${row.student_no}）` : row.student_no
  const parts = []
  if (row.signed_at) {
    parts.push(`他的签到记录${row.photo_url ? '和签到照片' : ''}会一并删除`)
  } else {
    parts.push('移出后他不能再签到')
  }
  if (detail.value.finalized_at && detail.value.attendance_record_id) {
    const text = STATUS_TEXT[row.status] || row.status || '—'
    parts.push(`结算后的出勤状态（${text}）也会一并删除`)
  }
  const remaining = Math.max(0, (detail.value.targets?.length || 0) - 1)
  parts.push(`范围标记会改为「${remaining}人」`)
  if (removingBusy.value) return
  removingBusy.value = true
  try {
    try {
      await ElMessageBox.confirm(
        `确定把「${name}」从本次签到范围中移除吗？${parts.join('，')}。此操作不可修改、不可恢复。`,
        '移出签到范围',
        { confirmButtonText: '确定删除', cancelButtonText: '取消', type: 'warning' }
      )
    } catch {
      return
    }
    removingNo.value = row.student_no
    try {
      detail.value = await removeCheckinTarget(detail.value.id, row.student_no)
      ElMessage.success('已移出签到范围')
      emit('updated')
    } catch (e) {
      ElMessage.error(errText(e, '移出范围失败'))
    } finally {
      removingNo.value = ''
    }
  } finally {
    removingBusy.value = false
  }
}

defineExpose({ open })
</script>

<style scoped>
.cd-header {
  display: flex;
  align-items: center;
  gap: 6px;
}

.cd-header-title {
  font-size: var(--el-dialog-title-font-size);
  line-height: var(--el-dialog-font-line-height);
  color: var(--el-text-color-primary);
}

.cd-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.cd-meta {
  display: flex;
  align-items: center;
  gap: 8px;
}

.cd-sub {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.cd-label {
  margin-right: 8px;
  color: var(--el-text-color-secondary);
}

.cd-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
  font-size: 14px;
}

.cd-remark-row {
  display: flex;
  align-items: flex-start;
  gap: 4px;
}

.cd-remark-text {
  flex: 1;
  color: var(--el-text-color-regular);
  line-height: 1.6;
}

/* 轻量 Markdown：只补排版 */
.cd-remark-text :deep(p) {
  margin: 4px 0;
}

.cd-remark-text :deep(ul),
.cd-remark-text :deep(ol) {
  margin: 4px 0;
  padding-left: 1.4em;
}

.cd-remark-text :deep(blockquote) {
  margin: 6px 0;
  padding: 2px 10px;
  border-left: 3px solid var(--el-border-color);
  color: var(--el-text-color-secondary);
}

.cd-remark-text :deep(code) {
  padding: 1px 4px;
  border-radius: 3px;
  background: var(--el-fill-color-light);
  font-size: 0.92em;
}

.cd-remark-text :deep(a) {
  color: var(--el-color-primary);
}

.cd-location {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.cd-table {
  margin-top: 4px;
}

.cd-tip {
  margin: 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  line-height: 1.6;
}
</style>
