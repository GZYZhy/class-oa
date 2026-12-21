<template>
  <div class="attendance">
    <!-- 和审核审批一样整页一张卡片：标题、筛选和列表都在里面 -->
    <div class="page-card">
      <div class="at-head">
        <h3 class="page-title">考勤记录</h3>
        <div class="at-actions">
          <!-- 点名：从学生信息页挪过来的，结果就落在本页的列表里 -->
          <el-button @click="rollCallRef?.open()">
            <el-icon><Pointer /></el-icon>点名
          </el-button>
          <el-button type="primary" @click="createRef?.open()">
            <el-icon><Plus /></el-icon>发布签到
          </el-button>
          <el-button @click="fullAttendanceVisible = true">
            <el-icon><CircleCheck /></el-icon>全勤
          </el-button>
          <el-button @click="importVisible = true">
            <el-icon><Upload /></el-icon>导入
          </el-button>
          <el-button @click="openExport">
            <el-icon><Download /></el-icon>导出
          </el-button>
          <!-- 勾选后才可用：一句确认删掉，省得一条条点 -->
          <el-button
            type="danger"
            plain
            :disabled="!selection.length"
            @click="handleBatchDelete"
          >
            批量删除<template v-if="selection.length">（{{ selection.length }}）</template>
          </el-button>
        </div>
      </div>

      <!-- 点名和签到共用一套筛选：两类记录都按列表里那一列标题搜。
           不挂标签，输入框自己的提示字就够，整条栏更紧凑 -->
      <div class="at-filter">
        <el-input
          v-model="keyword"
          placeholder="搜索标题"
          clearable
          class="at-search"
          @keyup.enter="handleSearch"
          @clear="handleSearch"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-date-picker
          v-model="dateRange"
          type="daterange"
          range-separator="至"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
          value-format="YYYY-MM-DD"
          class="at-range"
        />
        <el-button type="primary" @click="handleSearch">
          <el-icon><Search /></el-icon>查询
        </el-button>
        <el-button @click="handleReset">
          <el-icon><Refresh /></el-icon>重置
        </el-button>
      </div>

      <!-- 列表 -->
      <ListFeedback :error="loadError" :loading="loading" @retry="fetchList()" />

    <el-table v-show="!loadError"
        ref="tableRef"
        v-loading="loading"
        :data="rows"
        :row-key="rowKey"
        stripe
        class="at-table"
        style="margin-top: 12px;"
        empty-text="还没有考勤或签到记录"
        @selection-change="handleSelectionChange"
      >
        <!-- 跨页保留勾选：导出一份记录时不用一页一页地重选 -->
        <el-table-column type="selection" width="46" :reserve-selection="true" fixed="left" />
        <!-- 前面几列都窄一点、单行：日期已经带了年月日，时间列只写时刻 -->
        <el-table-column prop="date" label="日期" width="112" />
        <el-table-column label="类型" width="70">
          <template #default="{ row }">
            <el-tag
              :type="row.type === 'checkin' ? 'success' : row.type === 'import' ? 'warning' : 'primary'"
              size="small"
              effect="plain"
            >
              {{ row.type === 'checkin' ? '签到' : row.type === 'import' ? '导入' : '点名' }}
            </el-tag>
          </template>
        </el-table-column>
        <!-- 标题：点名的备注、签到的标题都放这一列（搜索也搜它）。
             签到自己的补充说明在明细里，不丢 -->
        <el-table-column
          label="标题"
          min-width="140"
          show-overflow-tooltip
          align="left"
          class-name="at-title-cell"
        >
          <template #default="{ row }">
            <span v-if="row.type === 'checkin'">{{ row.title }}</span>
            <span v-else-if="row.remark">{{ row.remark }}</span>
            <span v-else class="at-empty">—</span>
          </template>
        </el-table-column>
        <!-- 范围：后端统一成标准简语「全班 / 团员 / 班委 / x人」 -->
        <el-table-column label="范围" width="90">
          <template #default="{ row }">
            <span>{{ row.scope_label || (row.type === 'checkin' ? `${row.target_count}人` : row.title) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="时间" width="70">
          <template #default="{ row }">
            <!-- 只写时刻；日期已经在左边那一列了 -->
            <span>{{ formatClock(row.type === 'checkin' ? (row.start_at || row.time) : row.time) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="operator_name" label="发起人" width="90" />
        <el-table-column label="出勤情况" width="360" class-name="at-counts-cell">
          <template #default="{ row }">
            <!-- 点名，以及结算后的签到：标准计数。签到结算后本行直接换成
                 这个格式，不再另生成一条「点名」行。
                 实到 = 到 + 迟到（迟到的人确实到了），迟到再单独列出来 -->
            <template v-if="row.type === 'attendance' || row.type === 'import' || row.status === 'ended'">
              <span>应到 {{ row.total }}</span>
              <span class="at-sep">·</span>
              <span>实到 {{ row.present + (row.late || 0) }}</span>
              <span class="at-sep">·</span>
              <span :class="{ 'at-late': row.late }">迟到 {{ row.late || 0 }}</span>
              <span class="at-sep">·</span>
              <span :class="{ 'at-warn': row.leave }">请假 {{ row.leave }}</span>
              <span class="at-sep">·</span>
              <span :class="{ 'at-danger': row.absent }">无应答 {{ row.absent }}</span>
            </template>
            <!-- 未开始 / 进行中的签到：实时人数，明细里有逐人情况 -->
            <template v-else>
              <span :class="{ 'at-done': row.signed_count > 0 }">
                已签 {{ row.signed_count }} / {{ row.target_count }}
              </span>
              <el-tag
                :type="checkinStatusType(row.status)"
                size="small"
                class="at-tag"
              >
                {{ checkinStatusLabel(row.status) }}
              </el-tag>
            </template>
          </template>
        </el-table-column>
        <!-- 操作列固定在右边。窄屏上 300px 的固定列会盖住大半个表格，
             所以只保留一个主操作，其余收进「更多」下拉，宽度也跟着收窄。
             这档取 1100 而不是 768：iPad 竖屏是 810/820/834，按桌面宽度摆
             三个按钮的话，固定列会横在右下角挡掉大半个表 -->
        <el-table-column label="操作" :width="compactOps ? 132 : 300" fixed="right">
          <template #default="{ row }">
            <div class="at-ops">
              <template v-if="compactOps">
                <el-button link type="primary" size="small" @click="primaryAction(row).run()">
                  {{ primaryAction(row).label }}
                </el-button>
                <el-dropdown
                  v-if="restActions(row).length"
                  trigger="click"
                  @command="(action) => action.run()"
                >
                  <el-button link type="primary" size="small">
                    更多<el-icon><ArrowDown /></el-icon>
                  </el-button>
                  <template #dropdown>
                    <el-dropdown-menu>
                      <!-- command 绑的是 action 对象本身：按行算出来的数组，
                           绑下标容易点错项 -->
                      <el-dropdown-item
                        v-for="action in restActions(row)"
                        :key="action.label"
                        :command="action"
                      >
                        <!-- 删除 / 结束跟别的项长得一样容易点错，标红 -->
                        <span :class="{ 'at-op-danger': action.type === 'danger' }">
                          {{ action.label }}
                        </span>
                      </el-dropdown-item>
                    </el-dropdown-menu>
                  </template>
                </el-dropdown>
              </template>
              <template v-else>
                <el-button
                  v-for="action in rowOps(row)"
                  :key="action.label"
                  link
                  :type="action.type"
                  @click="action.run()"
                >
                  {{ action.label }}
                </el-button>
              </template>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <el-pagination
        v-model:current-page="currentPage"
        v-model:page-size="pageSize"
        :page-sizes="[10, 20, 50, 100]"
        :total="total"
        layout="total, sizes, prev, pager, next, jumper"
        background
        class="at-pager"
        @size-change="handleSizeChange"
        @current-change="() => fetchList()"
      />
    </div>

    <!-- 点名明细：逐个改状态。当天点错了、事后有人说「我其实到了」都在这儿改 -->
    <el-dialog append-to-body v-model="detailVisible" :title="detailTitle" width="560px">
      <!-- 这次点名的标题也带进来：翻明细时看得到「为什么这次状态长这样」 -->
      <div v-if="detail.remark" class="at-remark">{{ detail.remark }}</div>
      <!-- 不是「到」的自动排前面，翻明细第一眼就是要处理的人 -->
      <el-table v-loading="detailLoading" :data="detailRows" max-height="420">
        <el-table-column prop="student_name" label="姓名" />
        <el-table-column prop="student_no" label="学号" width="130" />
        <el-table-column label="状态" width="120">
          <template #default="{ row }">
            <el-select
              :model-value="row.status"
              size="small"
              :disabled="detailSaving || !detailCanManage"
              @change="(value) => changeStatus(row, value)"
            >
              <el-option label="到" value="present" />
              <el-option label="迟到" value="late" />
              <el-option label="请假" value="leave" />
              <el-option label="无应答" value="absent" />
            </el-select>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="80" align="center">
          <template #default="{ row }">
            <el-button
              link
              type="danger"
              size="small"
              :disabled="detailSaving || !detailCanManage || (detail.items?.length || 0) <= 1"
              :loading="detailRemoving === row.student_no"
              @click="removeItem(row)"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <template #footer>
        <!-- 只导这一次点名：抬头有日期/范围/应到实到，下面逐人状态 -->
        <el-button v-if="userStore.isAdmin" :disabled="detailLoading || detailSaving || !detail.id" @click="previewRecordPdf">导出签到表</el-button>
        <el-button :loading="detailExporting" @click="exportDetail">导出明细</el-button>
        <el-button @click="detailVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <!-- 签到详情：标题、说明、地点、要求和逐人签到情况，结束后同样能打开 -->
    <CheckinDetailDialog ref="checkinDetailRef" @updated="() => fetchList()" />
    <FileViewer v-model="recordPdf.visible" :file-url="recordPdf.url" :download-url="recordPdf.url + '?download=1'"
      :file-name="recordPdf.name" :download-name="recordPdf.name" title="考勤签到记录" />

    <CheckinCreateDialog ref="createRef" @saved="() => fetchList()" />

    <!-- 点名弹窗：点完上报成功就刷新列表，新记录当场可见 -->
    <RollCallDialog ref="rollCallRef" @saved="() => fetchList()" />

    <FullAttendanceDialog v-model="fullAttendanceVisible" />
    <AttendanceImportDialog v-model="importVisible" @imported="fetchList()" />

    <!-- 导出：要么导勾选的，要么导当前筛选结果。两者含的记录不同，先说清楚条数 -->
    <el-dialog append-to-body v-model="exportVisible" title="导出考勤与签到" width="480px">
      <el-radio-group v-model="exportMode" class="at-export-modes">
        <el-radio value="selected" :disabled="!selection.length">
          只导出选中的记录（{{ selection.length }} 条）
        </el-radio>
        <el-radio value="filtered">导出当前筛选结果（{{ total }} 条）</el-radio>
      </el-radio-group>
      <p class="at-tip">
        一个文件两个工作表：点名与签到结算后的明细都在「考勤记录」，
        「签到记录」放每人的签到时间、距离和请假情况。
      </p>
      <template #footer>
        <el-button @click="exportVisible = false">取消</el-button>
        <el-button type="primary" :loading="exporting" @click="doExport">导出</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import ListFeedback from '@/components/ListFeedback.vue'
import { useLatestRequest } from '@/composables/useLatestRequest'
import { usePageState } from '@/composables/usePageState'
import { useRoute } from 'vue-router'
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import FileViewer from '@/components/FileViewer.vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import CheckinCreateDialog from '@/components/CheckinCreateDialog.vue'
import CheckinDetailDialog from '@/components/CheckinDetailDialog.vue'
import FullAttendanceDialog from '@/components/FullAttendanceDialog.vue'
import AttendanceImportDialog from '@/components/AttendanceImportDialog.vue'
import RollCallDialog from '@/components/RollCallDialog.vue'
import {
  attendanceDetailExportUrl,
  attendanceExportUrl,
  batchDeleteAttendance,
  deleteAttendance,
  getAttendance,
  getAttendanceOverview,
  removeAttendanceItem,
  updateAttendanceItem,
  updateAttendanceRemark
} from '@/api/attendance'
import {
  closeCheckin,
  deleteCheckin,
  pauseCheckin,
  resumeCheckin
} from '@/api/checkin'
import { useIsMobile } from '@/composables/useIsMobile'
import { useUserStore } from '@/store/user'
import { blobErrorDetail, downloadFile } from '@/utils/download'
import { formatDateTime } from '@/utils/format'
import { errText } from '@/utils/request'

// 窄屏 + 平板竖屏下操作列固定在右边，宽度一大就把日期、类型这些关键列压在
// 遮罩下面，所以只直显一个主操作，其余收进「更多」下拉。
// 阈值用 1100：iPad 竖屏（810/820/834）也算「摆不下三个按钮」的那档
const route = useRoute()
const compactOps = useIsMobile(1100)
const MOBILE_PRIMARY = '明细'

/** 时间列只保留时刻：2026-10-19 19:25 → 19:25（日期已经在左边那一列） */
function formatClock(value) {
  const text = formatDateTime(value)
  return text === '-' ? '-' : text.slice(11, 16)
}

const loading = ref(false)
const loadError = ref('')
const listRequest = useLatestRequest()
const exporting = ref(false)
const rows = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)
const dateRange = ref(null)
// 关键词搜两类记录的标题（点名取 remark、签到取 title）。和日期范围是「并且」的关系
const keyword = ref('')
usePageState('Attendance', { currentPage, pageSize, keyword, dateRange }, loading)

const tableRef = ref(null)
const selection = ref([])
const createRef = ref(null)
const checkinDetailRef = ref(null)
const rollCallRef = ref(null)
const userStore = useUserStore()

const exportVisible = ref(false)
const exportMode = ref('filtered')
const fullAttendanceVisible = ref(false)
const importVisible = ref(false)

const recordPdf = reactive({ visible: false, url: '', name: '' })
function previewRecordPdf() {
  if (!userStore.isAdmin || !detail.value.id) return
  recordPdf.url = `/api/attendance/${detail.value.id}/pdf`
  recordPdf.name = `${detail.value.remark || '点名'}_签到记录.pdf`
  recordPdf.visible = true
}
const detailVisible = ref(false)
const detailLoading = ref(false)
const detailSaving = ref(false)
const detailRemoving = ref('')
const detailExporting = ref(false)
const detail = ref({ items: [], call_date: '', scope: '' })

const detailTitle = computed(() => {
  if (!detail.value.id) return '点名明细'
  if (detail.value.scope === '导入') return `${detail.value.call_date} ${detail.value.scope_label} 导入明细`
  return `${detail.value.call_date} ${detail.value.scope_label || detail.value.scope} 点名明细`
})

/**
 * 明细的展示顺序：不是「到」的往前放，其余按原顺序（接口按学号排）
 *
 * 翻明细就是为了找那几个没到的人删改状态，默认一路往下扒拉不现实；
 * sort 在 V8 里是稳定的，所以组内仍是学号序。改完状态 detail 会整体换新，
 * 这层 computed 跟着重排，刚改成「到」的人当场沉到后半段。
 */
const detailRows = computed(() => {
  const items = detail.value.items || []
  return [...items].sort(
    (a, b) => (a.status === 'present' ? 1 : 0) - (b.status === 'present' ? 1 : 0)
  )
})

/**
 * 这一场是不是「我」能管理的
 *
 * 与后端同一口径：管理员，或这场记录的发起者。只读的明细、导出不看它；
 * 删除 / 改状态 / 暂停 / 延长 / 结束这些写操作才看。
 * 催促和改标题不在这里 —— 那两件事所有班委都能做。
 */
function canManage(row) {
  if (userStore.isAdmin) return true
  return !!row.operator_no && row.operator_no === userStore.info?.student_no
}

const detailCanManage = computed(() => canManage(detail.value))

/** 点名的 id 和签到的 id 各自独立，加前缀才不会撞到一起（跨页勾选靠它） */
function rowKey(row) {
  return `${row.type}-${row.id}`
}

/**
 * 一行能做的操作。桌面端按顺序平铺，窄屏取第一项直显、其余进下拉，
 * 两处共用这一份，免得两边漏改。
 */
function rowOps(row) {
  // 只读入口（明细 / 链接）人人有；写操作只留给管理员或发起者。
  // 催促和改标题不在这个列表里 —— 它们不改变考勤结果，仍然所有班委可用
  const manage = canManage(row)
  if (row.type === 'attendance' || row.type === 'import') {
    const ops = [
      { label: '明细', type: 'primary', run: () => openDetail(row) },
      { label: '标题', type: 'primary', run: () => handleRemark(row) }
    ]
    if (manage) ops.push({ label: '删除', type: 'danger', run: () => handleDelete(row) })
    return ops
  }
  const ops = [
    // 和刚发布完是同一个弹窗：链接 + 大二维码，方便再投屏或复制
    { label: '链接', type: 'primary', run: () => createRef.value?.openShare(row) },
    { label: '明细', type: 'primary', run: () => openCheckinDetail(row) }
  ]
  if (!manage) return ops
  if (row.status === 'ongoing') {
    ops.push({ label: '暂停', type: 'warning', run: () => handleTogglePauseCheckin(row) })
  } else if (row.status === 'paused') {
    ops.push({ label: '恢复', type: 'success', run: () => handleTogglePauseCheckin(row) })
  }
  ops.push({ label: '删除', type: 'danger', run: () => handleDeleteCheckin(row) })
  // 未开始的也能取消：发布错了，按结束走同一条结算路径
  if (row.status !== 'ended') {
    ops.push({ label: '结束', type: 'danger', run: () => handleCloseCheckin(row) })
  }
  return ops
}

function primaryAction(row) {
  const ops = rowOps(row)
  return ops.find((op) => op.label === MOBILE_PRIMARY) || ops[0]
}

function restActions(row) {
  const primary = primaryAction(row)
  return rowOps(row).filter((op) => op.label !== primary.label)
}

async function fetchList(quiet = false) {
  const requestId = listRequest.start()
  if (!quiet) loadError.value = ''
  if (!quiet) loading.value = true
  try {
    const params = { page: currentPage.value, page_size: pageSize.value }
    if (dateRange.value?.length === 2) {
      params.start = dateRange.value[0]
      params.end = dateRange.value[1]
    }
    if (keyword.value.trim()) params.keyword = keyword.value.trim()
    const res = await getAttendanceOverview(params)
    if (!listRequest.isCurrent(requestId)) return
    loadError.value = ''
    rows.value = res.items || []
    total.value = res.total || 0
  } catch (e) {
    // 后台静默刷新失败不打扰用户，下一次轮询会再试
    if (!quiet && listRequest.isCurrent(requestId)) loadError.value = errText(e, '读取考勤记录失败')
  } finally {
    if (!quiet && listRequest.isCurrent(requestId)) loading.value = false
  }
}

function handleSearch() {
  currentPage.value = 1
  fetchList()
}

function handleReset() {
  dateRange.value = null
  keyword.value = ''
  handleSearch()
}

function handleSizeChange() {
  currentPage.value = 1
  fetchList()
}

function handleSelectionChange(selected) {
  selection.value = selected
}

/** 有未结束的签到时定时刷新：到点自动变成进行中，人数也是实时变的 */
let refreshTimer = null
function startAutoRefresh() {
  refreshTimer = setInterval(() => {
    const running = rows.value.some((r) => r.type === 'checkin' && r.status !== 'ended')
    if (running && document.visibilityState === 'visible' && !loading.value) fetchList(true)
  }, 30000)
}

async function openDetail(row) {
  detailVisible.value = true
  detailLoading.value = true
  detail.value = { items: [], call_date: row.date, scope: row.title }
  try {
    detail.value = await getAttendance(row.id)
  } catch (e) {
    ElMessage.error(errText(e, '读取明细失败'))
    detailVisible.value = false
  } finally {
    detailLoading.value = false
  }
}

function openCheckinDetail(row) {
  checkinDetailRef.value?.open(row)
}

/** 导出当前这一场点名的明细（后端按人汇总成一张带抬头的表） */
async function exportDetail() {
  if (!detail.value.id) return
  detailExporting.value = true
  try {
    const day = detail.value.call_date || '点名'
    const scope = detail.value.scope_label || detail.value.scope || ''
    const name = `点名明细_${day}${scope ? `_${scope}` : ''}.xlsx`
      .replace(/[\\/:*?"<>|]/g, '_')
    await downloadFile(attendanceDetailExportUrl(detail.value.id), name)
  } catch (e) {
    ElMessage.error(await blobErrorDetail(e, '导出失败'))
  } finally {
    detailExporting.value = false
  }
}

/** 改一个人的状态。改完列表上的计数也要跟着变，所以两边都刷一次 */
async function changeStatus(item, status) {
  if (status === item.status) return
  detailSaving.value = true
  try {
    detail.value = await updateAttendanceItem(detail.value.id, item.student_no, status)
    ElMessage.success('已修改')
    fetchList()
  } catch (e) {
    ElMessage.error(errText(e, '修改失败'))
  } finally {
    detailSaving.value = false
  }
}

const STATUS_TEXT = { present: '到', late: '迟到', leave: '请假', absent: '无应答' }

/**
 * 把一个人从这次考勤范围里移除（不是改成无应答，而是本次不应算他）
 *
 * 不可恢复：确认后他的明细行被删、范围标记改成剩余人数；签到结算生成的考勤
 * 由签到明细自己的入口处理，后端也会拦住这里。
 */
async function removeItem(item) {
  if (!detailCanManage.value) return ElMessage.warning('只有管理员或这场点名的发起者可以移出范围')
  if ((detail.value.items?.length || 0) <= 1) return ElMessage.warning('范围里最后一位同学不能删除')
  const name = item.student_name ? `${item.student_name}（${item.student_no}）` : item.student_no
  const remaining = Math.max(0, (detail.value.items?.length || 0) - 1)
  const statusText = STATUS_TEXT[item.status] || item.status || ''
  try {
    await ElMessageBox.confirm(
      `确定把「${name}」从本次考勤范围中移除吗？他当前的明细（${statusText}）会被删除，`
      + `范围标记会改为「${remaining}人」。此操作不可修改、不可恢复。`,
      '移出考勤范围',
      { confirmButtonText: '确定删除', cancelButtonText: '取消', type: 'warning' }
    )
  } catch {
    return
  }
  detailRemoving.value = item.student_no
  try {
    detail.value = await removeAttendanceItem(detail.value.id, item.student_no)
    ElMessage.success('已移出考勤范围')
    fetchList()
  } catch (e) {
    ElMessage.error(errText(e, '移出范围失败'))
  } finally {
    detailRemoving.value = ''
  }
}

/**
 * 给这次点名写标题
 *
 * 存的还是 AttendanceRecord.remark 那一列，只是列表里统一叫「标题」。
 * 整条替换：填什么存什么，清空就没了（后端没有单独的删除接口）。
 * 不改明细里的任何状态，所以不用刷明细弹窗，只刷列表
 */
async function handleRemark(row) {
  let value
  try {
    const res = await ElMessageBox.prompt('给这次点名写个标题（留空即清掉）', '标题', {
      confirmButtonText: '保存',
      cancelButtonText: '取消',
      inputValue: row.remark || '',
      inputPlaceholder: '例如：学院临时集合，迟到 5 人',
      inputValidator: (v) => (v || '').trim().length <= 200 || '最多 200 字'
    })
    value = res.value
  } catch {
    // 取消：ElMessageBox 用 reject 表达取消，不是错误
    return
  }
  const remark = (value || '').trim()
  try {
    await updateAttendanceRemark(row.id, remark)
    ElMessage.success(remark ? '标题已保存' : '标题已清掉')
    fetchList()
  } catch (e) {
    ElMessage.error(errText(e, '保存标题失败'))
  }
}

async function handleDelete(row) {
  if (!canManage(row)) return ElMessage.warning('只有管理员或这场点名的发起者可以删除')
  try {
    await ElMessageBox.confirm(
      `确定删除「${row.date} ${row.title}」这条考勤记录吗？明细会一起删掉。`
      + '若它由签到自动生成，那次签到和链接也会一并删除。',
      '提示',
      { confirmButtonText: '确定删除', cancelButtonText: '取消', type: 'warning' }
    )
  } catch {
    return
  }
  try {
    await deleteAttendance(row.id)
    ElMessage.success('已删除')
    // 删掉当前页最后一条时要往前退一页，否则会停在空页上
    if (rows.value.length === 1 && currentPage.value > 1) currentPage.value -= 1
    fetchList()
  } catch (e) {
    ElMessage.error(errText(e, '删除失败'))
  }
}

/** 删除签到。结算生成的考勤记录会一起删，链接随即失效 */
async function handleDeleteCheckin(row) {
  if (!canManage(row)) return ElMessage.warning('只有管理员或这场签到的发起者可以删除')
  try {
    await ElMessageBox.confirm(
      `确定删除「${row.title}」这次签到吗？链接会失效，已结算的考勤记录也会一起删掉。`,
      '提示',
      { confirmButtonText: '确定删除', cancelButtonText: '取消', type: 'warning' }
    )
  } catch {
    return
  }
  try {
    await deleteCheckin(row.id)
    ElMessage.success('已删除')
    if (rows.value.length === 1 && currentPage.value > 1) currentPage.value -= 1
    fetchList()
  } catch (e) {
    ElMessage.error(errText(e, '删除失败'))
  }
}

/**
 * 批量删除勾选的记录
 *
 * 勾选跨页保留，所以删完直接清空勾选并刷新当前页；后端把签到生成的考勤
 * 连签到一起删，这里只负责说清楚后果。若当前页的记录被删光，回退一页
 */
async function handleBatchDelete() {
  if (!selection.value.length) return
  // 整批都得起本人发起：混进一条别人的就整批拒绝，别删一半留一半
  const locked = selection.value.filter((row) => !canManage(row))
  if (locked.length) {
    return ElMessage.warning(
      `选中的记录里有 ${locked.length} 条不是你发起的，不能删除`
    )
  }
  const checkinCount = selection.value.filter((r) => r.type === 'checkin').length
  const recordCount = selection.value.length - checkinCount
  const parts = []
  if (recordCount) parts.push(`${recordCount} 条点名记录`)
  if (checkinCount) parts.push(`${checkinCount} 条签到`)
  try {
    await ElMessageBox.confirm(
      `确定删除选中的${parts.join('、')}吗？`
      + (checkinCount
        ? '签到的链接会失效，照片以及结算生成的考勤一并删除。'
        : '')
      + '删除后不可恢复。',
      '批量删除',
      { confirmButtonText: '确定删除', cancelButtonText: '取消', type: 'warning' }
    )
  } catch {
    return
  }
  const onPage = rows.value.filter((row) =>
    selection.value.some((picked) => rowKey(picked) === rowKey(row))
  ).length
  try {
    const res = await batchDeleteAttendance({
      recordIds: selection.value
        .filter((r) => r.type === 'attendance' || r.type === 'import')
        .map((r) => r.id),
      checkinIds: selection.value.filter((r) => r.type === 'checkin').map((r) => r.id)
    })
    ElMessage.success(`已删除 ${res.deleted} 条记录`)
    tableRef.value?.clearSelection()
    selection.value = []
    if (onPage >= rows.value.length && currentPage.value > 1) currentPage.value -= 1
    fetchList()
  } catch (e) {
    ElMessage.error(errText(e, '批量删除失败'))
  }
}

/**
 * 提前结束并结算
 *
 * 结束不是「关掉入口」这么简单：它会立刻生成考勤记录，之后就不能再签了。
 * 所以给一次确认，并说清后果
 */
const CHECKIN_STATUS_LABELS = {
  pending: '未开始',
  paused: '已暂停',
  ongoing: '进行中',
  ended: '已结束'
}
const CHECKIN_STATUS_TYPES = {
  pending: 'warning',
  paused: 'warning',
  ongoing: 'success',
  ended: 'info'
}

function checkinStatusLabel(status) {
  return CHECKIN_STATUS_LABELS[status] || status
}

function checkinStatusType(status) {
  return CHECKIN_STATUS_TYPES[status] || 'info'
}

/** 暂停 / 恢复：暂停不是结束，恢复后还能接着签；到点没恢复会照常结算 */
async function handleTogglePauseCheckin(row) {
  if (!canManage(row)) return ElMessage.warning('只有管理员或这场签到的发起者可以暂停 / 恢复')
  const pausing = row.status === 'ongoing'
  const tip = pausing
    ? '暂停期间谁都不能签到；到截止时间还没恢复的话，会照常自动结束并结算。'
    : '恢复后范围内的人又能接着签到。'
  try {
    await ElMessageBox.confirm(
      `${tip}确定${pausing ? '暂停' : '恢复'}「${row.title}」吗？`,
      pausing ? '暂停签到' : '恢复签到',
      { type: 'warning', confirmButtonText: pausing ? '暂停' : '恢复', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    await (pausing ? pauseCheckin : resumeCheckin)(row.id)
    ElMessage.success(pausing ? '已暂停' : '已恢复')
    fetchList()
  } catch (e) {
    ElMessage.error(errText(e, pausing ? '暂停失败' : '恢复失败'))
  }
}

async function handleCloseCheckin(row) {
  if (!canManage(row)) return ElMessage.warning('只有管理员或这场签到的发起者可以结束')
  try {
    await ElMessageBox.confirm(
      `确定结束「${row.title}」吗？结束后立即结算，还没签的同学不能再签。`,
      '结束签到',
      { type: 'warning', confirmButtonText: '结束并结算', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    await closeCheckin(row.id)
    ElMessage.success('已结束并结算')
    fetchList()
  } catch (e) {
    ElMessage.error(errText(e, '结束失败'))
  }
}

function openExport() {
  // 勾了东西就默认导勾选的，否则导当前筛选结果
  exportMode.value = selection.value.length ? 'selected' : 'filtered'
  exportVisible.value = true
}

/**
 * 按选中的模式下载
 *
 * 必须走 downloadFile（带登录态、会被 401 拦截器接住），
 * 直接用 <a href> 拿到的是一个 401 的 JSON 还当成文件存下来。
 * 存盘名要自己拼：走 blob 拿不到响应头里的名字
 */
async function doExport() {
  const start = dateRange.value?.[0] || null
  const end = dateRange.value?.[1] || null
  let url
  let filename
  if (exportMode.value === 'selected' && selection.value.length) {
    url = attendanceExportUrl({
      recordIds: selection.value
        .filter((r) => r.type === 'attendance' || r.type === 'import')
        .map((r) => r.id),
      checkinIds: selection.value.filter((r) => r.type === 'checkin').map((r) => r.id)
    })
    filename = `考勤与签到_选中${selection.value.length}条.xlsx`
  } else {
    url = attendanceExportUrl({ start, end, keyword: keyword.value.trim() || undefined })
    filename = `考勤与签到_${start || '全部'}_${end || '全部'}.xlsx`
  }
  exporting.value = true
  try {
    await downloadFile(url, filename)
    exportVisible.value = false
  } catch (e) {
    ElMessage.error(await blobErrorDetail(e, '导出失败'))
  } finally {
    exporting.value = false
  }
}

onMounted(() => {
  const linkedRecord = Number(route.query.record)
  if (Number.isInteger(linkedRecord) && linkedRecord > 0) openDetail({ id: linkedRecord })
  fetchList()
  startAutoRefresh()
})

onBeforeUnmount(() => {
  clearInterval(refreshTimer)
})
</script>

<style scoped>
.attendance {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.at-pager {
  margin-top: 16px;
  justify-content: flex-end;
}

.at-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}

.at-actions {
  display: flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: 6px;
  max-width: 100%;
  overflow-x: auto;
}

/* 五个按钮排一行：宽度跟内容走，不再用 112px 的固定宽把第五个挤下去 */
.at-actions :deep(.el-button) {
  flex: 0 0 auto;
  min-width: 0;
  height: 34px;
  padding: 0 10px;
  font-size: 13px;
  justify-content: center;
  white-space: nowrap;
}

.at-actions :deep(.el-button .el-icon) {
  margin-right: 6px;
}

.at-actions :deep(.el-button--primary) {
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.26);
}

/* 筛选栏整条摆在浅色底上，不再用表单项标签撑出好几行 */
.at-filter {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 14px;
  padding: 10px 12px;
  border-radius: 6px;
  background: var(--el-fill-color-lighter);
}

.at-search {
  width: 240px;
}

.at-range {
  width: 280px;
}

@media (max-width: 640px) {
  /* 搜索自己占一行；日期和查询 / 重置挤在同一行 */
  .at-filter {
    gap: 6px;
  }

  .at-search {
    width: 100%;
  }

  .at-range {
    flex: 1 1 110px;
    width: auto;
    min-width: 110px;
  }

  .at-filter .el-button {
    flex: 0 0 auto;
    margin-left: 0;
    padding: 0 8px;
  }
}

/* 除标题外都不折行；标题列仍走 show-overflow-tooltip 的省略号 */
.at-table :deep(.el-table__cell:not(.at-title-cell) .cell) {
  white-space: nowrap;
}

/* 五个计数挤在一行，字号收一档才放得下 */
.at-counts-cell :deep(.cell) {
  font-size: 13px;
}

.at-late {
  color: var(--el-color-primary);
}

.at-warn {
  color: var(--el-color-warning);
  font-weight: 600;
}

.at-danger {
  color: var(--el-color-danger);
  font-weight: 600;
}

.at-done {
  color: var(--el-color-success);
  font-weight: 600;
}

.at-tag {
  margin-left: 8px;
}

/* 操作列里的按钮不折行，宁可整列宽一点 */
.at-ops {
  white-space: nowrap;
}

/* 与 compactOps 共用 1100px 断点：固定列收窄后，把「主操作 + 更多」居中排一行。
   el-dropdown 里那层按钮不是相邻的 el-button，自带外边距不生效，改用 gap */
@media (max-width: 1100px) {
  .at-ops {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
  }
}

/* 下拉里的危险项（删除 / 结束）标红，和「明细」这类区分开 */
.at-op-danger {
  color: var(--el-color-danger);
}

.at-sep {
  margin: 0 4px;
  color: var(--el-text-color-placeholder);
}

.at-empty {
  color: var(--el-text-color-placeholder);
}

.at-remark {
  margin-bottom: 10px;
  padding: 8px 12px;
  border-radius: 4px;
  background: var(--el-fill-color-light);
  color: var(--el-text-color-regular);
  line-height: 1.5;
}

.at-tip {
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  line-height: 1.6;
}

.at-export-modes {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 12px;
}
</style>
