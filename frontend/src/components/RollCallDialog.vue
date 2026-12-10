<template>
  <!-- 点名：选范围 → 逐个叫 → 汇总未应答名单 -->
  <el-dialog append-to-body
    v-model="visible"
    title="点名"
    width="520px"
    :close-on-click-modal="false"
    :before-close="handleBeforeClose"
    @closed="reset"
  >
    <!-- 第一步：选范围 -->
    <div v-if="step === 'scope'" v-loading="loading" class="rc-scope">
      <AttendanceSchedulePicker :model-value="selectedSchedule" align-label="按日程范围点名" :disabled="loading" @update:model-value="selectSchedule" @align="alignSchedule" />
      <p class="rc-tip">选择点名范围</p>

      <!-- 排除名单要说清楚是谁、为什么，不然「全班 34 人」对不上花名册会让人怀疑数字错了 -->
      <el-alert v-if="excluded.length" type="info" :closable="false" class="rc-excluded">
        <template #title>
          已排除 {{ excluded.length }} 名在校状态非「正常」的同学，不参与点名
        </template>
        <div class="rc-excluded-list">
          <span v-for="s in excluded" :key="s.student_no" class="rc-excluded-item">
            {{ s.name }}（{{ s.school_status || '未填' }}）
          </span>
        </div>
      </el-alert>

      <!-- 请假的人不在场，逐个点名时不会叫到，但应到人数里得算一个「请假」——
           不然「全班 34 人」点到一半变成 32 人，看着像漏了谁。
           开了「包含请假」就不一样了：他们照样会被叫到，这里只提示一句 -->
      <el-alert v-if="onLeave.length" type="info" :closable="false" class="rc-excluded">
        <template #title>
          <template v-if="includeLeave">
            有 {{ onLeave.length }} 名同学正在已批准的请假区间内，将照常点名并在姓名旁标出假别
          </template>
          <template v-else>
            有 {{ onLeave.length }} 名同学当前在已批准的请假区间内，将自动记为「请假」
          </template>
        </template>
        <div class="rc-excluded-list">
          <span v-for="s in onLeave" :key="s.student_no" class="rc-excluded-item">
            {{ s.student_name }}（{{ s.leave_type }}）
          </span>
        </div>
      </el-alert>

      <div class="rc-title">
        <p class="rc-tip">本次点名标题（可不填）</p>
        <el-input
          v-model="title"
          maxlength="200"
          clearable
          placeholder="例如：晚自习点名"
        />
      </div>

      <!-- 两个开关一行，默认都关。
           「包含请假」只在这次真有请假的人时才出现 —— 没人请假却摆一个开关，
           等于让人去猜它是干什么的 -->
      <div class="rc-switches">
        <label class="rc-switch-row">
          <el-switch v-model="showPhoto" size="small" />
          <span class="rc-switch-label">显示照片</span>
        </label>
        <label v-if="onLeave.length" class="rc-switch-row">
          <el-switch v-model="includeLeave" size="small" />
          <span class="rc-switch-label">包含请假</span>
        </label>
      </div>

      <div class="rc-scope-btns">
        <el-button size="large" :disabled="!counts.male" @click="startCall('男生')">
          <el-icon><Male /></el-icon>男生（{{ counts.male }}）
        </el-button>
        <el-button size="large" :disabled="!counts.female" @click="startCall('女生')">
          <el-icon><Female /></el-icon>女生（{{ counts.female }}）
        </el-button>
        <el-button size="large" :disabled="!counts.league" @click="startCall('共青团员')">
          <el-icon><Star /></el-icon>共青团员（{{ counts.league }}）
        </el-button>
        <el-button size="large" type="primary" :disabled="!counts.all" @click="startCall('全班')">
          <el-icon><UserFilled /></el-icon>全班（{{ counts.all }}）
        </el-button>
      </div>
      <p v-if="!loading && !counts.all" class="rc-empty">没有可点名的同学</p>
    </div>

    <!-- 第二步：逐个点名 -->
    <div v-else-if="step === 'calling' && currentStudent" class="rc-calling">
      <div class="rc-progress">
        <span class="rc-progress-text">第 {{ answers.length + 1 }} / {{ queue.length }} 位</span>
        <el-progress :percentage="progressPercent" :show-text="false" />
      </div>

      <!-- 头像：开关打开才出现。圆形，缺照片时退回姓名首字，不留一个裂图 -->
      <div v-if="showPhoto" class="rc-avatar">
        <img
          v-if="currentAvatar"
          :src="currentAvatar"
          class="rc-avatar-img"
          alt=""
          @error="onAvatarError"
        />
        <span v-else class="rc-avatar-fallback">{{ (currentStudent.name || '?').slice(0, 1) }}</span>
      </div>

      <div class="rc-name">
        {{ currentStudent.name }}
        <!-- 走读生挂个小徽标：点名的人站在这儿叫人，先知道「他不在校住」有用 -->
        <el-tag
          v-if="currentStudent.is_commuting === '是'"
          class="rc-commuting"
          size="small"
          type="warning"
          effect="plain"
        >走读</el-tag>
        <!-- 「包含请假」打开的请假生：标出假别（事假 / 病假 / 公假），
             让叫人的人知道这人是请假期间露面的 -->
        <el-tag
          v-if="currentLeave"
          class="rc-commuting"
          size="small"
          type="info"
          effect="plain"
        >{{ currentLeave.leave_type }}</el-tag>
      </div>
      <div class="rc-no">{{ currentStudent.student_no }}</div>

      <div class="rc-actions">
        <el-button size="large" type="danger" plain @click="mark(false)">无应答</el-button>
        <el-button size="large" type="warning" plain @click="mark('leave')">请假</el-button>
        <!-- 不涉及：这人压根不该被点到（走读生先走了、临时在别处办事）。
             挪出本次范围，后面的补点也不再叫他 —— 和「无应答」是两回事 -->
        <el-button size="large" plain @click="markNotInvolved">不涉及</el-button>
        <el-button size="large" :disabled="!answers.length" @click="undo">
          <el-icon><RefreshLeft /></el-icon>回退
        </el-button>
        <el-button size="large" type="success" @click="mark(true)">到</el-button>
      </div>

      <!-- 手机上没键盘，靠媒体查询隐藏 -->
      <p class="rc-keys">
        Enter = 到 · 空格 = 无应答 · ← = 回退 · L = 请假 · N = 不涉及
      </p>
    </div>

    <!-- 第三步：汇总。应到 = 逐个点到的人 + 本范围内请假的人，
         口径和「考勤记录」页完全一致（那边也是从明细里数出来的） -->
    <div v-else-if="step === 'result'" class="rc-result">
      <el-alert v-if="reportError" type="error" :closable="false" :title="reportError">
        <el-button link type="primary" :loading="reportSaving" @click="reportResult">重试保存</el-button>
        <el-button v-if="selectedSchedule && !savedId" link type="primary" :disabled="reportSaving" @click="selectedSchedule = null; reportResult()">不关联日程并保存</el-button>
      </el-alert>
      <div v-if="!absentList.length && !leaveCount" class="rc-all-present">
        <el-icon style="font-size: 40px; color: #67c23a;"><CircleCheck /></el-icon>
        <p>全部到齐（共 {{ scopeTotal }} 人）</p>
      </div>
      <template v-else>
        <p class="rc-tip">
          {{ baseScope }}应到 {{ scopeTotal }} 人，实到 {{ presentCount }} 人，请假
          {{ leaveCount }} 人，<strong :class="absentList.length ? 'rc-absent-count' : ''"
            >无应答 {{ absentList.length }} 人</strong
          >
        </p>
        <!-- 补点不是新的一场：一律并进同一场，同一个人只看最后一次判定 -->
        <p v-if="rounds > 1" class="rc-round-tip">
          第 {{ rounds }} 轮结果已计入本场，同一人以后一轮为准
        </p>
        <div v-if="absentList.length" class="rc-absent-list">
          <div v-for="item in absentList" :key="item.student_no" class="rc-absent-item">
            <span class="rc-absent-name">{{ item.name }}</span>
            <span class="rc-absent-no">{{ item.student_no }}</span>
          </div>
        </div>
      </template>
    </div>

    <template #footer>
      <el-button v-if="step === 'scope'" @click="visible = false">取消</el-button>
      <el-button v-else-if="step === 'calling'" @click="handleCancel">取消点名</el-button>
      <template v-else>
        <el-button :disabled="!absentList.length" @click="retryAbsent">重点无应答</el-button>
        <el-button @click="retryAll">重点全部</el-button>
        <el-button type="primary" @click="visible = false">完成</el-button>
      </template>
    </template>
  </el-dialog>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getStudentList } from '@/api/student'
import AttendanceSchedulePicker from '@/components/AttendanceSchedulePicker.vue'
import { scheduleReference } from '@/utils/attendance-schedule'
import { createAttendance, mergeAttendanceRecords } from '@/api/attendance'
import { getLeaveList } from '@/api/leave'
// 名单规则与抽签共用，规则说明见 utils/roster.js
import { onLeaveNow, pickByScope, splitByLeave, splitBySchoolStatus } from '@/utils/roster'

// 上报成功后通知父组件（考勤页）刷新列表，新记录当场可见
const emit = defineEmits(['saved'])

const visible = ref(false)
const loading = ref(false)

// scope=选范围，calling=逐个点名，result=汇总
const step = ref('scope')
const baseScope = ref('全班')
const selectedSchedule = ref(null)
function selectSchedule(event) {
  selectedSchedule.value = event
  if (event) title.value = event.title
}
const title = ref('')
const roster = ref([])   // 能参与点名的名单（open 时一次性拉回，已滤掉在校状态非正常的）
const excluded = ref([]) // 被滤掉的人，只用来在第一步提示一句
const queue = ref([])    // 这一轮要点的人
const answers = ref([])  // 与 queue 一一对应：true=到，false=无应答，'leave'=请假

// 两个开关，都默认关
// 显示照片：叫到人时在姓名上方显示圆形头像。读不到照片的人退回姓名首字
const showPhoto = ref(false)
// 包含请假：请假的同学也排进队列，名字旁标出假别。
// 关着的时候他们不进队列，直接按「请假」落库（原来的口径）
const includeLeave = ref(false)

// 本场累计结果：学号 → present / absent / leave。
// 「重点无应答」「重点全部」都是同一场的下一轮，后一轮直接盖掉前一轮，
// 不另起一场 —— 否则列表里一次点名会裂成两三行，应到人数也跟着翻倍
const results = ref(new Map())
// 本场范围内所有人（含请假），汇总的「应到」以它为准
const scopeStudents = ref([])
// 本次被「不涉及」挪出范围的人（学号）。他们既不算应到、也不算无应答，
// 后面的「重点全部」也不能再把他们叫回来 —— 所以这份名单要活到本场结束
const skippedNos = ref(new Set())
// 这一场已经落库的 id：第一轮走创建，之后每轮都并进它
const reportError = ref('')
const reportSaving = ref(false)
const savedId = ref(null)
// 这是本场的第几轮，只在界面上提示一句
const rounds = ref(1)

// 请假联动
const onLeave = ref([]) // 当前处在已批准请假区间内的人（第一步提示用）
// 学号 → 请假记录。每次开点都要拿它求交集，所以要留住
const leaveByNoRef = ref(new Map())

const counts = computed(() => ({
  male: pickByScope(roster.value, '男生').length,
  female: pickByScope(roster.value, '女生').length,
  league: pickByScope(roster.value, '共青团员').length,
  all: roster.value.length
}))

/** 当前要点到的人；answers 的长度天然就是进度指针，回退只需 pop */
const currentStudent = computed(() => queue.value[answers.value.length])

/** 当前这人在请假区间内吗（「包含请假」打开时用来挂假别徽标） */
const currentLeave = computed(() => {
  const s = currentStudent.value
  return s ? leaveByNoRef.value.get(s.student_no) || null : null
})

/**
 * 头像优先级：**自备证件照 → 高考照片**，都没有就返回空串（画姓名首字）。
 *
 * 不用实地采集照：那是班委无权查看的敏感照片（后端对班委直接 403），
 * 点名页把它放出来既越权、又会是一个裂图。
 */
const AVATAR_ORDER = ['id', 'gaokao']

// 加载失败的头像（学号）：换照片前一直当没有，免得反复请求一个 404
const brokenAvatars = ref(new Set())

const currentAvatar = computed(() => {
  const s = currentStudent.value
  if (!s?.id || brokenAvatars.value.has(s.student_no)) return ''
  const type = AVATAR_ORDER.find((t) => s[`${t}_photo`])
  if (!type) return ''
  // v 传文件名：换了照片文件名就变，浏览器不会拿缓存里那张接着显示
  return `/api/students/${s.id}/photo?type=${type}&v=${encodeURIComponent(s[`${type}_photo`])}`
})

function onAvatarError() {
  const no = currentStudent.value?.student_no
  if (!no) return
  // Set 本身不是响应式的，换一个新 Set 才触发重新渲染
  brokenAvatars.value = new Set([...brokenAvatars.value, no])
}

const progressPercent = computed(() =>
  queue.value.length ? Math.round((answers.value.length / queue.value.length) * 100) : 0
)

const scopeTotal = computed(() => scopeStudents.value.length)

/**
 * 汇总一律看本场的累计结果，而不是这一轮的 queue/answers：
 * 补点之后名单里不该再出现「第一轮已经答到、第二轮没被叫到」的人
 */
const absentList = computed(() =>
  scopeStudents.value.filter((s) => results.value.get(s.student_no) === 'absent')
)
const presentCount = computed(
  () => scopeStudents.value.filter((s) => results.value.get(s.student_no) === 'present').length
)
const leaveCount = computed(
  () => scopeStudents.value.filter((s) => results.value.get(s.student_no) === 'leave').length
)

function open() {
  reset()
  visible.value = true
  fetchRoster()
}

function reset() {
  step.value = 'scope'
  baseScope.value = '全班'
  title.value = ''
  selectedSchedule.value = null
  roster.value = []   // 一并清掉，否则拉取失败时会拿着上一轮的人数误报
  excluded.value = []
  queue.value = []
  answers.value = []
  onLeave.value = []
  scopeStudents.value = []
  results.value = new Map()
  skippedNos.value = new Set()
  savedId.value = null
  reportError.value = ''
  rounds.value = 1
  leaveByNoRef.value = new Map()
  // 两个开关每次都回到默认关：它们是「这一次想怎么点」的临时选择，
  // 不该因为上次开过就一直开着（照片还要多拉几十张图）
  showPhoto.value = false
  includeLeave.value = false
  brokenAvatars.value = new Set()
}

/** 一次性拉全量名单 + 已批准的请假：后端 page_size 上限 500，够全班用，无需分页 */
async function fetchRoster() {
  loading.value = true
  try {
    const [res, leaves] = await Promise.all([
      getStudentList({ page: 1, page_size: 500, sort_by: 'student_no', sort_order: 'asc' }),
      // 请假列表是班委及以上才看得到，点名本来就只有班委点得了，权限对得上。
      // 复用现成接口，不另开一个「查谁在请假」的接口 —— 那要把区间比较写两遍
      getLeaveList({ status: 'approved' })
    ])
    // 过滤只在这里做一次，roster 只装能点名的人。counts 和 queue 都是从 roster
    // 出来的，所以按钮上的数字和实际叫到的人不会对不上
    const { active, excluded: skipped } = splitBySchoolStatus(res.items || [])
    roster.value = active
    excluded.value = skipped

    // 只看「此刻正落在请假区间内」的，判定规则见 utils/roster.js
    const leaveByNo = onLeaveNow(active, leaves, Date.now())
    onLeave.value = [...leaveByNo.values()]
    leaveByNoRef.value = leaveByNo
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '读取学生名单失败')
  } finally {
    loading.value = false
  }
}

function alignSchedule() {
  if (!selectedSchedule.value || !roster.value.some(s => selectedSchedule.value.target_student_nos.includes(s.student_no))) {
    ElMessage.warning('日程参与人不在当前可点名名单中')
    return
  }
  startCall('日程范围')
}

function startCall(picked) {
  baseScope.value = picked
  // 从选范围进去就是新的一场：累计结果、已落库 id、轮次全部重来。
  // 「不涉及」的名单也跟着清零 —— 那是上一场的判断，不该带到新场次
  results.value = new Map()
  skippedNos.value = new Set()
  savedId.value = null
  reportError.value = ''
  rounds.value = 1
  beginRound()
}

/** 按 baseScope 把整个范围点一遍：第一轮和「重点全部」共用 */
function beginRound() {
  const inScope = (baseScope.value === '日程范围' && selectedSchedule.value ? roster.value.filter(s => selectedSchedule.value.target_student_nos.includes(s.student_no)) : pickByScope(roster.value, baseScope.value))
    // 「不涉及」的人已经挪出本场范围：重开一轮不许把他们叫回来
    .filter((s) => !skippedNos.value.has(s.student_no))

  // 请假的先拆出来。splitByLeave 内部会和 inScope 求交集 —— 不然选「男生」时
  // 请假的女生也会被算进来
  const { calling, onLeave: leaving } = splitByLeave(inScope, leaveByNoRef.value)
  // 应到始终是范围里的人：请假的人算不算「被叫到」由开关决定，但他们一直是应到
  scopeStudents.value = inScope
  answers.value = []

  if (includeLeave.value) {
    // 包含请假：请假的人也排进队列，逐个叫，到不到由点名的人当场判断
    // （请了假却来了就该记「到」）。他们的假别由徽标标出来，不预先定状态
    queue.value = inScope
  } else {
    queue.value = calling
    // 关着的时候：请假的人先记成请假，补点不会叫到他们，汇总里仍算进应到
    for (const s of leaving) results.value.set(s.student_no, 'leave')
  }

  // 没人可点（整个范围都在请假、或都被判了「不涉及」）就直接出汇总，
  // 否则会卡在第二步不动
  if (!queue.value.length) {
    finish()
    return
  }
  step.value = 'calling'
}

/** 记一个人的结果；记满自动进汇总。'leave' 也占一个进度位 */
function mark(answered) {
  if (!currentStudent.value) return
  answers.value.push(
    answered === 'leave' ? 'leave' : answered === false ? false : true
  )
  if (answers.value.length >= queue.value.length) finish()
}

function undo() {
  if (!answers.value.length) return
  answers.value.pop()
}

/**
 * 「不涉及」：把这名同学从本次点名范围里挪出去
 *
 * 和「无应答」不是一回事 —— 无应答是「叫了但没答」，会在汇总里列出来；
 * 不涉及是「这次压根不该算他」，所以：
 *   - 从 queue 里摘掉当前这一位（进度指针不动，下一位自然顶上来）；
 *   - 从 scopeStudents 里摘掉，汇总的「应到」跟着少一人；
 *   - 记进 skippedNos，「重点全部」重开一轮时也跳过他们。
 *
 * 补点时如果库里已经有他的明细（第一轮点到过），上报时一并让后端删掉，
 * 否则他会以旧状态留在明细里，和这边的「应到」对不上。
 */
function markNotInvolved() {
  const s = currentStudent.value
  if (!s) return
  skippedNos.value.add(s.student_no)
  queue.value.splice(answers.value.length, 1)
  scopeStudents.value = scopeStudents.value.filter((x) => x.student_no !== s.student_no)
  results.value.delete(s.student_no)
  // 摘掉的是队尾最后一位时，这一轮就点完了
  if (!queue.value.length) finish()
}

function finish() {
  // 这一轮的结果记进本场累计表：同一个人后一轮直接覆盖前一轮
  queue.value.forEach((s, i) => {
    results.value.set(s.student_no, statusOf(answers.value[i]))
  })
  step.value = 'result'
  reportResult()
}

/** 界面上的三种回答（到 / 无应答 / 请假）→ 库里的状态码 */
function statusOf(answered) {
  return answered === false ? 'absent' : answered === 'leave' ? 'leave' : 'present'
}

/** 这一轮要上报的明细 */
function roundRecords() {
  const rows = queue.value.map((s, i) => ({
    student_no: s.student_no,
    name: s.name,
    status: statusOf(answers.value[i])
  }))
  // 第一轮还得把自动请假的人一起带上，否则这条记录的「应到」会少人；
  // 补点时不用再发 —— 后端没提到的学号维持原状态
  if (!savedId.value) {
    for (const [no, status] of results.value) {
      if (status !== 'leave' || rows.some((row) => row.student_no === no)) continue
      const s = scopeStudents.value.find((item) => item.student_no === no)
      if (s) rows.push({ student_no: s.student_no, name: s.name, status: 'leave' })
    }
  }
  return rows
}

/** 上报落库：结果已经在界面上了，上报失败只提示，不回滚界面 */
async function reportResult() {
  const records = roundRecords()
  // 已经从范围里挪出去的人，库里若还留着明细就删掉（第一轮点到过才会有）
  const removed = [...skippedNos.value]
  // 第一轮一个都没记下（全被「不涉及」挪走了）：没有可建的一场，什么都不发
  if (!savedId.value && !records.length) return
  if (!records.length && !removed.length) return
  if (reportSaving.value) return
  reportSaving.value = true
  reportError.value = ''
  try {
    // 第一轮建一场新的；之后每轮都并进这一场，不再新建记录
    if (savedId.value) {
      await mergeAttendanceRecords(savedId.value, { records, removed })
    } else {
      const created = await createAttendance({
        schedule: scheduleReference(selectedSchedule.value),
        scope: baseScope.value,
        remark: title.value.trim(),
        records
      })
      savedId.value = created?.id ?? null
    }
    emit('saved')
  } catch (e) {
    reportError.value = e?.response?.data?.detail || '点名结果保存失败'
    ElMessage.error(reportError.value)
  } finally { reportSaving.value = false }
}

/** 汇总后重开一轮：只点刚才无应答的人，结果并进同一场 */
function retryAbsent() {
  const absent = [...absentList.value]
  if (!absent.length) return
  rounds.value += 1
  queue.value = absent
  answers.value = []
  step.value = 'calling'
}

/** 汇总后按原范围重新点全部（已批准请假仍自动记请假），同样并进这一场 */
function retryAll() {
  rounds.value += 1
  beginRound()
}

// 点了半天再关掉等于白点，先问一句
async function confirmDiscard() {
  if (step.value !== 'calling' || !answers.value.length) return true
  try {
    await ElMessageBox.confirm(
      `已经点了 ${answers.value.length} 人，现在关闭会丢失这些记录。确定关闭吗？`,
      '提示',
      { confirmButtonText: '确定关闭', cancelButtonText: '继续点名', type: 'warning' }
    )
    return true
  } catch {
    return false
  }
}

async function handleCancel() {
  if (await confirmDiscard()) visible.value = false
}

/** 右上角的 × 也要走同一个确认，否则它会绕过取消按钮的拦截 */
async function handleBeforeClose(done) {
  if (await confirmDiscard()) done()
}

/**
 * 键盘快捷键：Enter = 到，空格 = 无应答，← = 回退，L = 请假，N = 不涉及。
 *
 * **空格给的是「无应答」而不是「到」**：空格是打字时最容易误按的键，一旦误触
 * 就漏记一个人的出勤。弹窗里没有任何输入框，空格不会和打字冲突，但仍要
 * preventDefault —— 否则浏览器会把它当翻页，按一下页面跟着滚一屏。
 *
 * 手机上没键盘，提示行由 CSS 隐藏。
 */
function handleKeydown(e) {
  if (!visible.value || step.value !== 'calling') return
  if (e.key === 'Enter') {
    e.preventDefault()
    mark(true)
  } else if (e.key === ' ') {
    e.preventDefault()
    mark(false)
  } else if (e.key === 'ArrowLeft') {
    e.preventDefault()
    undo()
  } else if (e.key === 'l' || e.key === 'L') {
    e.preventDefault()
    mark('leave')
  } else if (e.key === 'n' || e.key === 'N') {
    e.preventDefault()
    markNotInvolved()
  }
}

onMounted(() => window.addEventListener('keydown', handleKeydown))
onUnmounted(() => window.removeEventListener('keydown', handleKeydown))

// 让父组件通过 ref 调用 open()
defineExpose({ open })
</script>

<style scoped>
.rc-tip {
  margin: 0 0 14px 0;
  font-size: 14px;
  color: var(--el-text-color-regular);
}

/* 补点说明：不是新的一场，只是一句话提示 */
.rc-round-tip {
  margin: -6px 0 14px 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.rc-excluded {
  margin-bottom: 14px;
}

/* 提示条里的长句与长名单必须能在框内折行。
   `.el-alert` 自带 `overflow: hidden` —— 内容一旦比框宽，就被直接切掉，
   既没有滚动条也不会报错：标题停在半个字上、名单后面几个名字凭空消失。
   实测「内容比框宽」的成因是 flex 子项默认 `min-width: auto`（不肯缩到内容宽
   以下），各家引擎对这个自动最小宽度的实现并不一致，所以这里显式给 0，
   不把「能不能收缩」交给引擎自己判断 */
.rc-excluded :deep(.el-alert__content) {
  min-width: 0;
  flex: 1 1 auto;
}

.rc-excluded :deep(.el-alert__title) {
  /* 万一别处给了 nowrap，这一句也不至于被锁成一行伸到框外 */
  white-space: normal;
  overflow-wrap: anywhere;
}

/* 姓名列表：每项不拆开，项与项之间换行。
   **用 flex-wrap 而不是靠 inline 自然折行** —— 项与项之间没有空格，
   换行位置全凭引擎对「相邻行内元素之间能否断行」的处理，各浏览器不一致；
   flex-wrap 是明确的规则：装不下就换行，容器永远不会比父级宽 */
.rc-excluded-list {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 10px;
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.7;
  min-width: 0;
}

.rc-excluded-item {
  /* 姓名与括号里的假别不能被拆到两行 */
  white-space: nowrap;
  min-width: 0;
}

.rc-title {
  margin-bottom: 16px;
}

.rc-title .rc-tip {
  margin-bottom: 8px;
}

/* 两个开关：开关在左、说明在右。窄屏也不会挤成一团 —— 文字那一块可以缩 */
/* 两个开关并排一行。位数不定（「包含请假」没人请假时不出现），
   flex 排布下少了那个也不会留空位 */
.rc-switches {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 28px;
  margin-bottom: 18px;
}

.rc-switch-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  cursor: pointer;
  user-select: none;
  -webkit-user-select: none;
}

.rc-switch-label {
  font-size: 14px;
  white-space: nowrap;
  color: var(--el-text-color-primary);
}

.rc-scope-btns {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.rc-scope-btns .el-button {
  width: 100%;
  margin-left: 0;
}

.rc-empty {
  margin: 16px 0 0;
  text-align: center;
  color: var(--el-text-color-secondary);
  font-size: 14px;
}

/* ---- 逐个点名 ---- */
.rc-calling {
  text-align: center;
}

/* 头像：圆形。图片和「姓名首字」两种回退都占同一个圆，切换时不会跳高度 */
.rc-avatar {
  display: flex;
  justify-content: center;
  margin-bottom: 12px;
}

.rc-avatar-img,
.rc-avatar-fallback {
  width: 88px;
  height: 88px;
  border-radius: 50%;
  object-fit: cover;
  /* 证件照常见浅底，加一圈细边免得和弹窗背景糊在一起 */
  border: 2px solid var(--el-border-color-lighter);
  background: var(--el-fill-color-light);
}

/* 没有照片时用姓名首字顶上：不显示裂图，也不留一块空白 */
.rc-avatar-fallback {
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 34px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
}

.rc-progress {
  margin-bottom: 18px;
}

.rc-progress-text {
  display: block;
  margin-bottom: 6px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.rc-name {
  font-size: 30px;
  font-weight: 600;
  letter-spacing: 4px;
  color: var(--el-text-color-primary);
}

/* 「走读」小徽标：名字是 30px、带 4px 字距，徽标得自己把这两样拉回来，
   否则会跟着变大、字也被撑开。垂直位置压在姓名的基线上方一点，不顶乱行高 */
.rc-commuting {
  margin-left: 8px;
  vertical-align: middle;
  font-size: 12px;
  font-weight: 400;
  letter-spacing: 0;
}

.rc-no {
  margin-top: 6px;
  font-size: 14px;
  color: var(--el-text-color-secondary);
}

.rc-actions {
  display: flex;
  justify-content: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 22px;
}

.rc-actions .el-button {
  margin-left: 0;
}

.rc-keys {
  margin: 16px 0 0;
  font-size: 12px;
  color: var(--el-text-color-disabled);
}

/* ---- 汇总 ---- */
.rc-all-present {
  padding: 12px 0;
  text-align: center;
  color: #67c23a;
}

.rc-all-present p {
  margin: 10px 0 0;
  font-size: 16px;
}

.rc-absent-count {
  color: #f56c6c;
}

.rc-absent-list {
  max-height: 260px;
  overflow-y: auto;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 4px;
}

.rc-absent-item {
  display: flex;
  justify-content: space-between;
  padding: 10px 14px;
  font-size: 14px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.rc-absent-item:last-child {
  border-bottom: none;
}

.rc-absent-name {
  font-weight: 500;
}

.rc-absent-no {
  color: var(--el-text-color-secondary);
}

@media (max-width: 768px) {
  .rc-name {
    font-size: 26px;
  }

  /* 手机上没有物理键盘，快捷键提示只会占地方 */
  .rc-keys {
    display: none;
  }

  /* 五个按钮在整屏宽的弹窗里挤成一行会窄得点不准，改成两列：
     (无应答 请假) / (不涉及 回退) / 到（独占一行，主操作，拇指好按） */
  .rc-actions {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
  }

  .rc-actions .el-button {
    width: 100%;
  }

  .rc-actions .el-button:last-child {
    grid-column: 1 / -1;
    height: 48px;
  }
}
</style>
