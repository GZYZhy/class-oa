<!--
  收集答卷详情（发起人/管理员）

  三个页签：答卷 / 未填名单 / 统计。打开期间每 5 秒刷新一次，结束或关闭弹窗即停。
  删除答卷只有系统管理员能做（后端 admin_required 兜底），发起班委只看和导出。
-->
<template>
  <el-dialog append-to-body
    v-model="visible"
    width="900px"
    top="5vh"
    :close-on-click-modal="false"
    @closed="stopPolling"
  >
    <!-- 标题右边挂一个倒计时小圆圈：数字是距下一轮自动刷新的秒数，点一下立刻刷 -->
    <template #header="{ titleId, titleClass }">
      <div class="cr-head-bar">
        <span
          :id="titleId"
          :class="[titleClass, 'cr-head-title']"
        >{{ dialogTitle }}</span>
        <!-- 绿色圆环当进度条：每过一秒退一格，退完刷一轮再满上 -->
        <button
          v-if="pollLeft > 0"
          type="button"
          class="cr-timer"
          :title="`${pollLeft} 秒后自动刷新，点击立即刷新`"
          @click="refreshPollNow"
        >
          <svg class="cr-timer-ring" viewBox="0 0 24 24" aria-hidden="true">
            <circle class="cr-timer-track" cx="12" cy="12" :r="RING_R" />
            <circle
              :class="['cr-timer-bar', { 'cr-timer-bar--jump': ringJump }]"
              cx="12"
              cy="12"
              :r="RING_R"
              :stroke-dasharray="RING_C"
              :stroke-dashoffset="ringOffset"
            />
          </svg>
          <span class="cr-timer-num">{{ pollLeft }}</span>
        </button>
      </div>
    </template>
    <Watermark :text="watermarkText" />
    <div v-loading="loading" class="cr-body">
      <!-- 顶部信息与操作 -->
      <div class="cr-head">
        <div class="cr-meta">
          <el-tag :type="statusTag(detail.status)" size="small">{{ statusLabel(detail.status) }}</el-tag>
          <el-tag v-if="detail.anonymous" type="warning" size="small" effect="plain">不记名</el-tag>
          <span class="cr-sub">
            应填 {{ detail.target_count ?? 0 }} 人
            · 已收 {{ detail.submitted_count ?? responses.total }} 份
            · {{ detail.submitted_people ?? 0 }} 人已填
            · 未填 {{ pending.total }} 人
            · 每人 {{ detail.submit_quota ?? 1 }} 份
          </span>
          <span v-if="detail.max_responses" class="cr-sub">
            · 限收 {{ detail.max_responses }} 份（剩 {{ detail.remaining_slots ?? 0 }}）
          </span>
        </div>
        <div class="cr-actions">
          <el-button size="small" :loading="exporting" @click="handleExport">
            {{ exportLabel }}
          </el-button>
          <el-button
            size="small"
            :disabled="!unfilledRows.length"
            @click="copyUnfilled"
          >
            复制未填名单（{{ unfilledRows.length }}）
          </el-button>
          <el-button
            size="small"
            type="primary"
            plain
            :loading="reminding === 'unfilled'"
            :disabled="!canRemind || pending.unfilled_count === 0"
            @click="handleRemind('unfilled')"
          >
            提醒未填（{{ pending.unfilled_count }}）
          </el-button>
          <el-button
            size="small"
            type="primary"
            plain
            :loading="reminding === 'partial'"
            :disabled="!canRemind || pending.partial_count === 0"
            @click="handleRemind('partial')"
          >
            提醒未填满（{{ pending.partial_count }}）
          </el-button>
        </div>
      </div>

      <el-tabs v-model="tab">
        <!-- ---------- 答卷 ---------- -->
        <el-tab-pane :label="`答卷（${responses.total}）`" name="responses">
          <div class="cr-toolbar">
            <span class="cr-sub">按提交时间排序，可切换正序 / 倒序</span>
            <div class="cr-toolbar-right">
              <el-button size="small" @click="toggleOrder">
                {{ order === 'asc' ? '时间正序' : '时间倒序' }}
              </el-button>
              <el-button
                v-if="canDelete"
                size="small"
                type="danger"
                plain
                :disabled="!selectedIds.length"
                @click="handleBatchDelete"
              >
                删除所选（{{ selectedIds.length }}）
              </el-button>
            </div>
          </div>

          <el-table
            v-loading="responseLoading"
            :data="responses.items"
            row-key="id"
            stripe
            max-height="430"
            style="width: 100%;"
            empty-text="还没有人提交答卷"
            @selection-change="(rows) => (selectedIds = rows.map((row) => row.id))"
          >
            <el-table-column v-if="canDelete" type="selection" width="44" />
            <el-table-column type="expand">
              <template #default="{ row }">
                <div class="cr-expand">
                  <CollectionAnswers
                    :questions="detail.questions"
                    :answers="row.answers"
                    :collection-id="detail.id"
                    :response-id="row.id"
                  />
                </div>
              </template>
            </el-table-column>
            <el-table-column label="序号" width="64" align="center">
              <!-- 序号是当前列表里的第几条；seq_no 是「这个人的第几份」，多人时全是 1 -->
              <template #default="{ $index }">
                {{ (page - 1) * pageSize + $index + 1 }}
              </template>
            </el-table-column>
            <el-table-column label="提交人" min-width="170">
              <template #default="{ row }">
                <template v-if="detail.anonymous">匿名</template>
                <template v-else>
                  <div>{{ row.student_name || '—' }}</div>
                  <div class="cr-sub">{{ row.student_no }}</div>
                </template>
              </template>
            </el-table-column>
            <el-table-column label="提交时间" min-width="175">
              <template #default="{ row }">{{ formatDateTime(row.submitted_at) }}</template>
            </el-table-column>
            <el-table-column label="作答" width="80" align="center">
              <template #default="{ row }">{{ row.answers.length }} 题</template>
            </el-table-column>
            <el-table-column label="用时" min-width="100" align="center">
              <template #default="{ row }">{{ formatDuration(row.duration_seconds) }}</template>
            </el-table-column>
            <el-table-column v-if="canDelete" label="操作" width="90">
              <template #default="{ row }">
                <el-button link type="danger" @click="handleDelete(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>

          <el-pagination
            v-model:current-page="page"
            v-model:page-size="pageSize"
            :page-sizes="[10, 20, 50]"
            :total="responses.total"
            layout="total, sizes, prev, pager, next"
            background
            class="cr-pager"
            @size-change="handleSizeChange"
            @current-change="loadResponses()"
          />
        </el-tab-pane>

        <!-- ---------- 未填名单 ---------- -->
        <el-tab-pane :label="`未填满（${pending.total}）`" name="pending">
          <p class="cr-sub cr-hint">
            「提醒未填」只催一份都没交的，「提醒未填满」只催交过但没填满的；
            两者都会跳过你自己和冻结账号
            <template v-if="detail.anonymous">。不记名收集不显示每个人交了几份</template>
          </p>
          <el-table
            v-loading="pendingLoading"
            :data="pending.items"
            stripe
            max-height="430"
            empty-text="所有人都填满了"
          >
            <el-table-column label="姓名" min-width="150">
              <template #default="{ row }">
                {{ row.name || '—' }}
                <el-tag v-if="row.is_self" size="small" type="info" effect="plain">我</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="student_no" label="学号" min-width="140" />
            <el-table-column label="已填" min-width="110" align="center">
              <template #default="{ row }">
                {{ row.submitted_count == null ? '—' : `${row.submitted_count} 份` }}
              </template>
            </el-table-column>
            <el-table-column label="还差" min-width="110" align="center">
              <template #default="{ row }">
                {{ row.remaining == null ? '—' : `${row.remaining} 份` }}
              </template>
            </el-table-column>
            <el-table-column label="状态" min-width="100">
              <template #default="{ row }">
                <el-tag v-if="row.frozen" type="info" size="small">已冻结</el-tag>
                <el-tag v-else-if="row.unfilled" type="danger" size="small">未填</el-tag>
                <el-tag v-else type="warning" size="small">未填满</el-tag>
              </template>
            </el-table-column>
            <el-table-column v-if="canDelete" label="操作" width="90" align="center">
              <template #default="{ row }">
                <el-button
                  link
                  type="primary"
                  size="small"
                  :disabled="!canProxyRow(row)"
                  @click="openProxy(row)"
                >
                  补录
                </el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <!-- ---------- 统计 ---------- -->
        <el-tab-pane label="统计" name="stats">
          <div v-loading="statsLoading" class="cr-stats">
            <!-- 答卷用时：旧答卷没有开始时刻，只统计升级后新提交的 -->
            <div class="cr-stat cr-duration">
              <div class="cr-stat-title"><span>答卷用时</span></div>
              <template v-if="statistics.duration?.count">
                <div class="cr-duration-row">
                  <span>平均 <b>{{ formatDuration(statistics.duration.average_seconds) }}</b></span>
                  <span>中位数 <b>{{ formatDuration(statistics.duration.median_seconds) }}</b></span>
                  <span>最短 <b>{{ formatDuration(statistics.duration.min_seconds) }}</b></span>
                  <span>最长 <b>{{ formatDuration(statistics.duration.max_seconds) }}</b></span>
                </div>
                <div class="cr-sub">共 {{ statistics.duration.count }} 份答卷记录了用时</div>
              </template>
              <div v-else class="cr-sub">还没有用时数据；只统计本次升级后提交的答卷。</div>
            </div>

            <div v-for="(item, index) in statistics.items" :key="item.question_id" class="cr-stat">
              <div class="cr-stat-title">
                <span class="question-stem">
                  {{ index + 1 }}. <span v-html="renderQuestionStem(item.title)"></span>
                </span>
                <span class="question-type-label">{{ QUESTION_TYPE_LABEL[item.qtype] || item.qtype }}</span>
                <span class="cr-sub">
                  <template v-if="item.visible_count != null && item.visible_count !== item.answered_count">
                    {{ item.visible_count }} 份可见 ·
                  </template>
                  {{ item.answered_count }} 份已答
                </span>
              </div>
              <div
                v-if="item.description"
                class="question-description"
                v-html="renderQuestionStem(item.description)"
              ></div>

              <template v-if="CHOICE_TYPES.has(item.qtype)">
                <div v-for="(option, oi) in item.options" :key="oi" class="cr-stat-row">
                  <span class="cr-stat-name">
                    <span class="cr-letter">{{ letters[oi] }}.</span> {{ option }}
                  </span>
                  <el-progress
                    :percentage="percent(item.counts?.[oi] || 0, item.answered_count)"
                    :stroke-width="12"
                    :show-text="false"
                    class="cr-stat-bar"
                  />
                  <span class="cr-stat-num">{{ item.counts?.[oi] || 0 }} 份</span>
                </div>
              </template>

              <template v-else-if="item.qtype === 'rating'">
                <div class="cr-stat-row">
                  <span class="cr-stat-name">平均分</span>
                  <span class="cr-rating">{{ item.average ?? 0 }} / 5</span>
                </div>
                <div v-for="value in [1, 2, 3, 4, 5]" :key="value" class="cr-stat-row">
                  <span class="cr-stat-name">{{ value }} 分</span>
                  <el-progress
                    :percentage="percent(item.distribution?.[String(value)] || 0, item.answered_count)"
                    :stroke-width="12"
                    :show-text="false"
                    class="cr-stat-bar"
                  />
                  <span class="cr-stat-num">{{ item.distribution?.[String(value)] || 0 }} 份</span>
                </div>
              </template>

              <template v-else-if="item.qtype === 'confirm'">
                <div class="cr-sub">
                  已确认 {{ item.confirm_count || 0 }} / {{ item.answered_count }} 份
                </div>
              </template>

              <template v-else-if="item.qtype === 'image'">
                <div class="cr-sub">共收到 {{ item.file_count || 0 }} 张图片</div>
              </template>

              <template v-else-if="item.qtype === 'file'">
                <div class="cr-sub">共收到 {{ item.file_count || 0 }} 个附件</div>
              </template>

              <template v-else>
                <div class="cr-sub">共收到 {{ item.answered_count }} 份文本，内容请在「答卷」里查看</div>
              </template>
            </div>
            <el-empty v-if="!statistics.items.length" description="还没有答卷" :image-size="80" />
          </div>
        </el-tab-pane>
      </el-tabs>
    </div>

    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
    </template>
  </el-dialog>

  <!-- 管理员补录：以指定同学身份填写一份，答卷计入该同学 -->
  <el-dialog
    v-model="proxyVisible"
    append-to-body
    :title="`补录 ${proxyTarget?.name || '同学'} 的答卷`"
    width="720px"
    top="5vh"
    :close-on-click-modal="false"
  >
    <el-alert
      type="info"
      :closable="false"
      show-icon
      class="cr-proxy-tip"
      :title="`正在为 ${proxyTarget?.name || ''}（${proxyTarget?.student_no || ''}）补录答卷`"
      description="提交后答卷计入该同学；补录动作会写入操作日志。"
    />
    <CollectBallot
      v-if="proxyVisible"
      :key="proxyKey"
      :collection="proxyCollection"
      :submitting="proxySubmitting"
      :student-no="proxyTarget?.student_no || ''"
      :proxy-name="proxyTarget?.name || ''"
      @submit="handleProxySubmit"
    />
  </el-dialog>
</template>

<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import CollectionAnswers from '@/components/CollectionAnswers.vue'
import CollectBallot from '@/components/CollectBallot.vue'
import Watermark from '@/components/Watermark.vue'
import {
  batchDeleteCollectionResponses,
  collectionExportUrl,
  deleteCollectionResponse,
  getCollection,
  getCollectionPending,
  getCollectionResponses,
  getCollectionStatistics,
  remindCollection,
  submitCollectionResponse
} from '@/api/collection'
import { useWatermark } from '@/composables/useWatermark'
import {
  CHOICE_TYPES,
  QUESTION_TYPE_LABEL,
  UPLOAD_TYPES,
  statusLabel,
  statusTag
} from '@/utils/collection'
import { formatDateTime, formatDuration } from '@/utils/format'
import { POLL_LETTERS as letters } from '@/utils/poll'
import { renderQuestionStem } from '@/utils/markdown'
import { blobErrorDetail, fetchBlob, saveBlob } from '@/utils/download'
import { errText } from '@/utils/request'
import { copyText } from '@/utils/clipboard'
import { useUserStore } from '@/store/user'

/** 自动刷新的间隔秒数：标题右边的小圆圈每秒减一，数到 1 刷一轮再回到 5，
 *  答卷/未填/统计一起刷 */
const POLL_SECONDS = 5

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  collection: { type: Object, default: () => ({}) }
})
const emit = defineEmits(['update:modelValue'])

const userStore = useUserStore()
const watermarkText = useWatermark()

const visible = computed({
  get: () => props.modelValue,
  set: (value) => emit('update:modelValue', value)
})
const canDelete = computed(() => userStore.isAdmin)

/** 弹窗标题：详情还没回来时先用列表里那条的标题兜着 */
const dialogTitle = computed(
  () => `${detail.value.title || props.collection?.title || '收集'} · 答卷详情`
)

// 管理员补录：待填名单里选一个人，以他的身份提交一份（收集结束后也可用）
const proxyVisible = ref(false)
const proxySubmitting = ref(false)
const proxyTarget = ref(null)
const proxyKey = ref(0)
const proxyCollection = computed(() => ({
  ...detail.value,
  // 用于表单里的「第几份」确认文案
  my_submitted_count: proxyTarget.value?.submitted_count || 0,
  allow_withdraw: false
}))

function canProxyRow(row) {
  return (
    canDelete.value &&
    ['open', 'closed'].includes(detail.value.status) &&
    !detail.value.cap_reached
  )
}

function openProxy(row) {
  proxyTarget.value = row
  proxyKey.value += 1
  proxyVisible.value = true
}

async function handleProxySubmit(answers) {
  if (!proxyTarget.value) return
  proxySubmitting.value = true
  try {
    await submitCollectionResponse(
      detail.value.id,
      answers,
      null,
      proxyTarget.value.student_no
    )
    ElMessage.success(`已为 ${proxyTarget.value.name || '该同学'} 补录`)
    proxyVisible.value = false
    await refreshAll()
  } catch (e) {
    ElMessage.error(errText(e, '补录失败'))
  } finally {
    proxySubmitting.value = false
  }
}

const loading = ref(false)
const tab = ref('responses')
const detail = ref({})
const responses = reactive({ total: 0, items: [] })
const responseLoading = ref(false)
const page = ref(1)
const pageSize = ref(20)
const order = ref('asc')
const selectedIds = ref([])

const pending = reactive({
  total: 0,
  items: [],
  unfilled_count: 0,
  partial_count: 0
})
const pendingLoading = ref(false)
/** 一份都没交且未冻结的人；交过但没填满的不算，冻结账号也不算 */
const unfilledRows = computed(() =>
  pending.items.filter((row) => row.unfilled && !row.frozen)
)
function copyUnfilled() {
  if (!unfilledRows.value.length) return ElMessage.info('没有未填人员')
  copyText(unfilledRows.value.map((row) => `${row.student_no} ${row.name}`).join('\n'))
}
const statistics = ref({ items: [], duration: {} })
const statsLoading = ref(false)

const exporting = ref(false)
/** 哪个提醒按钮正在发请求：'' / unfilled / partial */
const reminding = ref('')

const canRemind = computed(
  () => detail.value.status === 'open' && !detail.value.cap_reached
)

let timer = null
let loadSeq = 0

async function init() {
  if (!props.collection?.id) return
  const seq = ++loadSeq
  loading.value = true
  tab.value = 'responses'
  page.value = 1
  order.value = 'asc'
  selectedIds.value = []
  try {
    detail.value = await getCollection(props.collection.id)
    if (seq !== loadSeq) return
    await Promise.all([loadResponses(true), loadPending(true), loadStats(true)])
    startPolling()
  } catch (e) {
    ElMessage.error(errText(e, '读取答卷失败'))
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

async function loadResponses(silent = false) {
  if (!detail.value.id) return
  responseLoading.value = !silent
  if (!silent) selectedIds.value = []
  try {
    const data = await getCollectionResponses(detail.value.id, {
      page: page.value,
      page_size: pageSize.value,
      order: order.value
    })
    responses.items = data.items || []
    responses.total = data.total || 0
  } catch (e) {
    if (!silent) ElMessage.error(errText(e, '读取答卷失败'))
  } finally {
    responseLoading.value = false
  }
}

async function loadPending(silent = false) {
  if (!detail.value.id) return
  pendingLoading.value = !silent
  try {
    const data = await getCollectionPending(detail.value.id)
    pending.items = data.items || []
    pending.total = data.total || 0
    pending.unfilled_count = data.unfilled_count || 0
    pending.partial_count = data.partial_count || 0
  } catch (e) {
    if (!silent) ElMessage.error(errText(e, '读取未填名单失败'))
  } finally {
    pendingLoading.value = false
  }
}

async function loadStats(silent = false) {
  if (!detail.value.id) return
  statsLoading.value = !silent
  try {
    const data = await getCollectionStatistics(detail.value.id)
    statistics.value = {
      items: data.items || [],
      duration: data.duration || {}
    }
  } catch (e) {
    if (!silent) ElMessage.error(errText(e, '读取统计失败'))
  } finally {
    statsLoading.value = false
  }
}

/** 定时刷新：顺带更新状态与计数（别人正在提交时页面上能看见） */
async function refreshAll() {
  if (!visible.value || !detail.value.id) return
  try {
    detail.value = await getCollection(detail.value.id)
    // 勾选着答卷时不替换表格内容：分页数据一换，选中状态和眼见的行会对不上，
    // 批量删除就有可能删到用户没看见的行。取消勾选后下一轮自然恢复刷新
    const jobs = [loadPending(true), loadStats(true)]
    if (!selectedIds.value.length) jobs.push(loadResponses(true))
    await Promise.all(jobs)
    if (detail.value.status === 'closed') stopPolling()
  } catch (e) {
    /* 轮询失败静默，等下一轮 */
  }
}

/** 剩余秒数；0 表示不刷新（收集已结束或弹窗已关），圆圈也随之隐藏 */
const pollLeft = ref(0)
/** 圆环半径与周长（描边 3，落在 24 见方的圆里正好） */
const RING_R = 9.5
const RING_C = 2 * Math.PI * RING_R
/** 数字 5 是满环、数到 1 正好退干净 —— 所以分母是 4 段而不是 5 段，
 *  按 5 段算的话停在 1 时环上还剩五分之一，看着像没走完 */
const ringOffset = computed(
  () => RING_C * ((POLL_SECONDS - pollLeft.value) / (POLL_SECONDS - 1))
)
/** 刷完把环填满的那一下不要动画：那是新的一轮开始，不该看着它慢慢长回去 */
const ringJump = ref(false)
watch(pollLeft, (next, prev) => {
  if (next <= prev) return
  ringJump.value = true
  // 等这一帧的样式算完再撤掉，早了会被合并进同一帧、又动起来
  setTimeout(() => {
    ringJump.value = false
  }, 50)
})

/** 手上正有要花时间的活儿时不自动刷新（点圆圈手动刷还是照常响应） */
function pollBusy() {
  return exporting.value || !!reminding.value || proxyVisible.value
}

function startPolling() {
  stopPolling()
  // 弹窗已经关了就别再起：刷新是异步的，回来时可能弹窗早关了
  if (!visible.value || !detail.value.id) return
  if (detail.value.status === 'closed') return
  pollLeft.value = POLL_SECONDS
  timer = setInterval(() => {
    pollLeft.value -= 1
    if (pollLeft.value > 0) return
    pollLeft.value = POLL_SECONDS
    // 导出、提醒、补录都要人盯着数据慢慢操作，中途换掉名单/表格会打断手上的事，
    // 这一轮先跳过
    if (pollBusy()) return
    // 刷完再决定要不要继续：这一轮里收集可能刚好结束，结束了就不该再刷
    refreshAll().then(startPolling)
  }, 1000)
}

/** 点小圆圈：不等倒计时，立刻刷一轮 */
async function refreshPollNow() {
  if (!pollLeft.value) return
  pollLeft.value = POLL_SECONDS
  await refreshAll()
  startPolling()
}

function stopPolling() {
  if (timer) {
    clearInterval(timer)
    timer = null
  }
  pollLeft.value = 0
}

function percent(count, total) {
  if (!total) return 0
  return Math.min(100, Math.round((count / total) * 100))
}

function toggleOrder() {
  order.value = order.value === 'asc' ? 'desc' : 'asc'
  page.value = 1
  loadResponses()
}

function handleSizeChange() {
  page.value = 1
  loadResponses()
}

async function handleDelete(row) {
  const who = detail.value.anonymous ? `第 ${row.seq_no} 份答卷` : `${row.student_name || row.student_no} 的第 ${row.seq_no} 份答卷`
  try {
    await ElMessageBox.confirm(
      `删除「${who}」后不可恢复；竞争收集会同时释放一个名额。确定删除吗？`,
      '删除答卷',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    await deleteCollectionResponse(detail.value.id, row.id)
    ElMessage.success('已删除')
    selectedIds.value = []
    await refreshAll()
  } catch (e) {
    ElMessage.error(errText(e, '删除失败'))
  }
}

async function handleBatchDelete() {
  const ids = [...selectedIds.value]
  if (!ids.length) return
  try {
    await ElMessageBox.confirm(
      `确定删除选中的 ${ids.length} 份答卷吗？删除后不可恢复；竞争收集会释放相应名额。`,
      '批量删除',
      { type: 'warning', confirmButtonText: `删除 ${ids.length} 份`, cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    const res = await batchDeleteCollectionResponses(detail.value.id, ids)
    ElMessage.success(`已删除 ${res.deleted} 份`)
    selectedIds.value = []
    await refreshAll()
  } catch (e) {
    ElMessage.error(errText(e, '批量删除失败'))
  }
}

/** 有图片/附件题时后端会打成 zip（答卷.xlsx + 文件），按钮文案跟着说清楚 */
const hasUploadQuestions = computed(
  () => (detail.value.questions || []).some((q) => UPLOAD_TYPES.has(q.qtype))
)
const exportLabel = computed(() => (hasUploadQuestions.value ? '导出（含文件）' : '导出 Excel'))

async function handleExport() {
  exporting.value = true
  try {
    const base = (detail.value.title || '收集').replace(/[\\/:*?"<>|]/g, '_')
    const blob = await fetchBlob(collectionExportUrl(detail.value.id, order.value))
    // 扩展名跟内容走：有文件的是 zip，纯文本答卷仍是 xlsx。
    // 不能用固定名 —— 把 zip 存成 .xlsx 的话双击打不开，用户只会以为导出坏了
    const isZip = (blob.type || '').includes('zip')
    saveBlob(blob, `${base}.${isZip ? 'zip' : 'xlsx'}`)
  } catch (e) {
    ElMessage.error(await blobErrorDetail(e, '导出失败'))
  } finally {
    exporting.value = false
  }
}

/** scope: unfilled 只催一份没交的；partial 只催交过但没填满的 */
async function handleRemind(scope) {
  const count = scope === 'unfilled' ? pending.unfilled_count : pending.partial_count
  if (!count) {
    return ElMessage.info(
      scope === 'unfilled' ? '没有一份都没交的人了' : '没有交过但还没填满的人了'
    )
  }
  const who = scope === 'unfilled' ? '还没填过任何一份的' : '交过但还没填满的'
  const title = scope === 'unfilled' ? '提醒未填' : '提醒未填满'
  try {
    await ElMessageBox.confirm(
      `会给${who} ${count} 人各推一条提醒，可能打扰到他们。确定提醒吗？`,
      title,
      { type: 'warning', confirmButtonText: '提醒', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  reminding.value = scope
  try {
    const { reminded } = await remindCollection(detail.value.id, scope)
    ElMessage.success(`已提醒 ${reminded} 人`)
    // 提醒不改答卷，只刷新未填名单；不动表格就不会把用户的勾选弄丢
    await loadPending(true)
  } catch (e) {
    ElMessage.error(errText(e, '提醒失败'))
  } finally {
    reminding.value = ''
  }
}

watch(visible, (open) => {
  if (open) init()
  else stopPolling()
})

onBeforeUnmount(stopPolling)
</script>

<style scoped>
/* 标题行：标题 + 倒计时圆圈。右侧留出关闭按钮的位置 */
.cr-head-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1;
  min-width: 0;
  padding-right: 28px;
}

/* 标题过长就省略，别把圆环和关闭按钮挤出去 */
.cr-head-title {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 倒计时圆环：数字压在中间，绿色描边每秒退一格，退完刷一轮再满上 */
.cr-timer {
  position: relative;
  flex: none;
  width: 24px;
  height: 24px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--el-text-color-regular);
  cursor: pointer;
}

.cr-timer-ring {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  /* 从 12 点开始退，不然起点在 3 点方向看着别扭 */
  transform: rotate(-90deg);
}

.cr-timer-track {
  fill: none;
  stroke: var(--el-border-color-lighter);
  stroke-width: 3;
}

.cr-timer-bar {
  fill: none;
  stroke: var(--el-color-success);
  stroke-width: 3;
  stroke-linecap: round;
  /* 每秒走一格是跳变，补一段过渡才像进度条在退 */
  transition: stroke-dashoffset 1s linear;
}

/* 刷新后环直接满上，不走那 1 秒的「长回去」过程 */
.cr-timer-bar--jump {
  transition: none;
}

.cr-timer-num {
  position: relative;
  font-size: 11px;
  line-height: 24px;
}

.cr-timer:hover .cr-timer-bar {
  stroke: var(--el-color-success-dark-2);
}

.cr-timer:hover .cr-timer-num {
  color: var(--el-color-success-dark-2);
}

.cr-body {
  min-height: 260px;
}

.cr-head {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 8px;
  margin-bottom: 8px;
}

.cr-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.cr-sub {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  line-height: 1.6;
}

.cr-actions {
  display: flex;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 8px;
}

/* 依赖 flex gap 控制间距，别再叠 Element Plus 自带的按钮左外边距 */
.cr-actions .el-button {
  margin-left: 0;
}

.cr-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}

.cr-toolbar-right {
  display: flex;
  gap: 8px;
}

.cr-pager {
  margin-top: 12px;
  justify-content: flex-end;
}

.cr-expand {
  padding: 4px 18px 8px 48px;
  background: var(--el-fill-color-lighter);
}

.cr-hint {
  margin: 0 0 10px;
}

.cr-proxy-tip {
  margin-bottom: 14px;
}

.cr-stats {
  max-height: 440px;
  overflow-y: auto;
  padding-right: 4px;
}

.cr-stat {
  margin-bottom: 20px;
  padding-bottom: 14px;
  border-bottom: 1px dashed var(--el-border-color-lighter);
}

.cr-stat:last-child {
  border-bottom: none;
}

.cr-stat-title {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 8px;
  font-weight: 600;
}

.cr-stat-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 6px;
}

.cr-stat-name {
  width: 180px;
  flex: none;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cr-letter {
  display: inline-block;
  min-width: 1.5em;
}

.cr-stat-bar {
  flex: 1;
}

.cr-stat-num {
  width: 64px;
  flex: none;
  text-align: right;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.cr-rating {
  font-size: 18px;
  font-weight: 600;
  color: var(--el-color-primary);
}

.cr-duration-row {
  display: flex;
  align-items: center;
  gap: 20px;
  flex-wrap: wrap;
  margin-bottom: 6px;
  font-size: 13px;
}

.cr-duration-row b {
  color: var(--el-color-primary);
  font-weight: 600;
}
</style>
