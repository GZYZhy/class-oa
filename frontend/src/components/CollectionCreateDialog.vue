<!--
  发起 / 编辑收集

  和投票出卷弹窗分开：收集有七种题型、每人份数、竞争名额，字段形状差别很大。
  有答卷或已经开始后，题目结构、份数、记名、开始提醒锁定（后端同样校验）；
  标题、描述、截止时间仍可改。
-->
<template>
  <el-dialog append-to-body
    v-model="visible"
    :title="isEdit ? '编辑收集' : '发起收集'"
    width="min(94vw, 780px)"
    :close-on-click-modal="false"
  >
    <div class="cc-body">
      <el-form label-width="90px">
        <el-form-item label="标题" required>
          <el-input
            v-model="form.title"
            maxlength="200"
            show-word-limit
            placeholder="例如：入党推优材料收集"
          />
        </el-form-item>
        <el-form-item label="详细说明">
          <el-input
            v-model="form.description"
            type="textarea"
            :rows="3"
            maxlength="2000"
            show-word-limit
            placeholder="写清背景与要求，支持 Markdown"
          />
          <div class="cc-tip">支持 Markdown（标题、列表、加粗、链接、图片）</div>
        </el-form-item>
        <el-form-item label="开始时间" required>
          <el-date-picker
            v-model="form.start_at"
            type="datetime"
            format="YYYY-MM-DD HH:mm"
            value-format="YYYY-MM-DD HH:mm"
            placeholder="选过去的时间 = 立刻开始"
            style="width: 100%;"
            :disabled="!timeEdit.start_at"
          />
        </el-form-item>
        <el-form-item label="截止时间" required>
          <el-date-picker
            v-model="form.end_at"
            type="datetime"
            format="YYYY-MM-DD HH:mm"
            value-format="YYYY-MM-DD HH:mm"
            placeholder="到点自动结束"
            style="width: 100%;"
            :disabled="!timeEdit.end_at"
          />
        </el-form-item>
        <div v-if="isEdit && !timeEdit.start_at" class="cc-tip cc-tip-block">
          已经开始，开始时间改不了了；截止时间还能调
        </div>
        <el-form-item label="是否记名">
          <el-switch
            v-model="form.anonymous"
            active-text="不记名"
            inactive-text="记名"
            :disabled="structuralLocked"
          />
          <div class="cc-tip">
            {{ form.anonymous
              ? '不记名：管理端看答卷时不显示姓名/学号'
              : '记名：管理端能看到每份答卷是谁交的' }}
          </div>
        </el-form-item>
        <el-form-item label="开始提醒">
          <el-switch
            v-model="form.notify_on_start"
            active-text="提醒"
            inactive-text="不提醒"
            :disabled="notifyLocked"
          />
          <div class="cc-tip">
            到开始时间发送一次提醒
          </div>
          <div v-if="notifyLocked" class="cc-tip">已开始或已提醒，不可修改</div>
        </el-form-item>
        <el-form-item label="允许撤回">
          <el-switch
            v-model="form.allow_withdraw"
            active-text="允许"
            inactive-text="不允许"
            :disabled="isEdit && editingStatus === 'closed'"
          />
          <div class="cc-tip">
            答题人可在进行中撤回并重填；结束后定稿，开关不再生效
          </div>
        </el-form-item>
        <el-form-item label="每人份数">
          <el-input-number
            v-model="form.submit_quota"
            :min="1"
            :max="50"
            :disabled="structuralLocked"
          />
          <span class="cc-inline-tip">每人最多可填几份</span>
        </el-form-item>
        <el-form-item label="竞争填写">
          <el-switch
            v-model="competition"
            active-text="限收"
            inactive-text="不限"
            :disabled="structuralLocked"
            @change="onCompetitionChange"
          />
          <template v-if="competition">
            <span class="cc-inline-tip">只收前</span>
            <el-input-number
              v-model="form.max_responses"
              :min="Math.max(1, form.submit_quota)"
              :max="9999"
              :disabled="structuralLocked"
            />
            <span class="cc-inline-tip">份（删除答卷释放名额）</span>
          </template>
        </el-form-item>
      </el-form>

      <h4 class="cc-h">
        可填写范围
        <span v-if="isEdit" class="cc-count">共 {{ editTargetCount }} 人 · 不能改</span>
        <span v-else class="cc-count">已选 {{ form.targets.length }} / 共 {{ roster.length }} 人</span>
      </h4>
      <template v-if="!isEdit">
        <div class="cc-scope-btns">
          <el-button size="small" @click="selectAll">全班</el-button>
          <el-button size="small" @click="selectCommittee">仅班委</el-button>
          <el-button size="small" @click="selectLeague">仅团员</el-button>
          <el-button size="small" @click="form.targets = []">全不选</el-button>
        </div>
        <StudentBatchInput v-model="form.targets" :rows="roster" />
        <div v-loading="rosterLoading" class="cc-roster">
          <el-checkbox-group v-model="form.targets">
            <el-checkbox
              v-for="student in roster"
              :key="student.student_no"
              :value="student.student_no"
              class="cc-roster-item"
            >
              {{ student.name }}
              <span class="cc-no">{{ student.student_no }}</span>
              <el-tag v-if="student.committee" size="small" type="warning" effect="plain">班委</el-tag>
            </el-checkbox>
          </el-checkbox-group>
        </div>
      </template>

      <h4 class="cc-h">
        题目
        <span class="cc-count">{{ form.questions.length }} 道</span>
      </h4>
      <!-- 复用旧收集：只搬题目；能管理的那场，可填写范围也一起带过来 -->
      <div v-if="!isEdit" class="cc-reuse">
        <el-select
          v-model="reuseId"
          filterable
          clearable
          :loading="reuseLoading"
          placeholder="从之前的收集复制题目（可选）"
          no-data-text="没有可复用的收集"
          style="width: 100%;"
          @change="reuseQuestions"
        >
          <el-option
            v-for="item in reuseCollections"
            :key="item.id"
            :value="item.id"
            :label="`${item.title}（${item.question_count} 题 · ${item.scope_label || '—'}）`"
          />
        </el-select>
      </div>
      <div v-for="(question, index) in form.questions" :key="index" class="cc-q">
        <div class="cc-q-head">
          <span class="cc-q-index">第 {{ index + 1 }} 题</span>
          <el-input
            v-model="question.title"
            type="textarea"
            :autosize="{ minRows: 1, maxRows: 5 }"
            maxlength="500"
            placeholder="题干"
            :disabled="structuralLocked"
            class="cc-q-title"
          />
          <el-select
            v-model="question.qtype"
            style="width: 140px;"
            :disabled="structuralLocked"
            @change="onTypeChange(question, index)"
          >
            <el-option
              v-for="type in QUESTION_TYPES"
              :key="type.value"
              :label="type.label"
              :value="type.value"
            />
          </el-select>
          <el-checkbox v-model="question.required" :disabled="structuralLocked">
            必答
          </el-checkbox>
          <el-button
            link
            type="danger"
            :disabled="structuralLocked || form.questions.length <= 1"
            @click="removeQuestion(index)"
          >
            删除
          </el-button>
        </div>

        <el-input
          v-model="question.description"
          type="textarea"
          :autosize="{ minRows: 1, maxRows: 4 }"
          maxlength="1000"
          placeholder="题目说明（可选，支持 Markdown）"
          :disabled="structuralLocked"
          class="cc-q-desc"
        />

        <div v-if="UPLOAD_TYPES.has(question.qtype)" class="cc-upload-settings">
          <div class="cc-upload-count">
            <label :for="`upload-limit-${index}`">最多上传</label>
            <el-input-number :id="`upload-limit-${index}`" v-model="question.max_files"
              size="small" :min="1" :step="1" :precision="0" :disabled="structuralLocked" />
            <span>{{ question.qtype === 'image' ? '张' : '个' }}</span>
          </div>
          <div v-if="question.qtype === 'image'" class="cc-upload-switches">
            <div class="cc-upload-toggle">
              <label :for="`whiten-mode-${index}`">扫描处理</label>
              <el-switch :id="`whiten-mode-${index}`" v-model="question.whiten_mode"
                active-value="prompt" inactive-value="off" aria-label="扫描处理" :disabled="structuralLocked" />
            </div>
            <div class="cc-upload-toggle">
              <label :for="`camera-only-${index}`" title="禁用相册；电脑使用摄像头">仅限拍摄</label>
              <el-switch :id="`camera-only-${index}`" v-model="question.camera_only"
                aria-label="仅限拍摄" :disabled="structuralLocked" />
            </div>
          </div>
        </div>

        <template v-if="CHOICE_TYPES.has(question.qtype)">
          <div v-for="(option, oi) in question.options" :key="oi" class="cc-opt">
            <span class="cc-letter">{{ letters[oi] }}.</span>
            <el-input
              v-model="question.options[oi]"
              placeholder="选项内容"
              :disabled="structuralLocked"
            />
            <el-button
              link
              type="danger"
              :disabled="structuralLocked || question.options.length <= 2"
              @click="removeOption(index, oi)"
            >
              删除
            </el-button>
          </div>
          <div class="cc-opt-actions">
            <el-button
              size="small"
              :disabled="structuralLocked || question.options.length >= 26"
              @click="question.options.push('')"
            >
              添加选项
            </el-button>
            <template v-if="question.qtype === 'multiple'">
              <span class="cc-inline-tip">最多选</span>
              <el-input-number
                v-model="question.max_choices"
                :min="2"
                :max="Math.max(2, question.options.length)"
                size="small"
                :disabled="structuralLocked"
              />
              <span class="cc-inline-tip">项</span>
            </template>
            <el-button
              v-if="index > 0 && !question.visible_if"
              size="small"
              :disabled="structuralLocked"
              @click="addVisibleCondition(question, index)"
            >
              添加显示条件
            </el-button>
          </div>
        </template>
        <div v-else class="cc-opt-actions">
          <span class="cc-tip">{{ typeHint(question) }}</span>
          <el-button
            v-if="index > 0 && !question.visible_if"
            size="small"
            :disabled="structuralLocked"
            @click="addVisibleCondition(question, index)"
          >
            添加显示条件
          </el-button>
        </div>

        <!-- 显示条件：点击按钮后才展开条件框，只能引用前面的题 -->
        <template v-if="index > 0">
          <div v-if="question.visible_if" class="cc-logic">
            <span class="cc-logic-label">显示条件</span>
            <el-select
              :model-value="question.visible_if.question_index"
              size="small"
              :disabled="structuralLocked"
              class="cc-logic-source"
              @change="(value) => onVisibleSourceChange(question, index, value)"
            >
              <el-option
                v-for="src in logicSourceOptions(index)"
                :key="src.index"
                :label="`第 ${src.index + 1} 题：${questionShortTitle(src.question, src.index)}`"
                :value="src.index"
              />
            </el-select>
            <template v-if="sourceQuestion(question)">
              <span class="cc-inline-tip">当该题</span>
              <el-select
                v-model="question.visible_if.op"
                size="small"
                :disabled="structuralLocked"
                class="cc-logic-op"
              >
                <el-option
                  v-for="op in opsForSource(question)"
                  :key="op"
                  :label="visibleIfOpLabel(sourceQuestion(question).qtype, op)"
                  :value="op"
                />
              </el-select>
              <template v-if="isChoiceSource(question)">
                <el-select
                  v-if="sourceQuestion(question).qtype === 'single'"
                  :model-value="question.visible_if.values[0]"
                  size="small"
                  :disabled="structuralLocked"
                  class="cc-logic-values"
                  @update:model-value="(value) => (question.visible_if.values = [value])"
                >
                  <el-option
                    v-for="(option, oi) in sourceQuestion(question).options"
                    :key="oi"
                    :label="`${letters[oi]}. ${option || '未填选项'}`"
                    :value="oi"
                  />
                </el-select>
                <el-select
                  v-else
                  :model-value="question.visible_if.values"
                  multiple
                  collapse-tags
                  collapse-tags-tooltip
                  size="small"
                  :disabled="structuralLocked"
                  class="cc-logic-values"
                  @update:model-value="(value) => (question.visible_if.values = value)"
                >
                  <el-option
                    v-for="(option, oi) in sourceQuestion(question).options"
                    :key="oi"
                    :label="`${letters[oi]}. ${option || '未填选项'}`"
                    :value="oi"
                  />
                </el-select>
              </template>
              <template v-else-if="isRatingSource(question)">
                <el-select
                  :model-value="question.visible_if.values[0]"
                  size="small"
                  :disabled="structuralLocked"
                  class="cc-logic-rating"
                  @update:model-value="(value) => (question.visible_if.values = [value])"
                >
                  <el-option
                    v-for="value in ratingChoices"
                    :key="value"
                    :label="`${value} 分`"
                    :value="value"
                  />
                </el-select>
              </template>
              <span class="cc-inline-tip">时，才显示本题</span>
              <el-button
                link
                type="danger"
                size="small"
                :disabled="structuralLocked"
                @click="question.visible_if = null"
              >
                移除
              </el-button>
            </template>
          </div>
        </template>
      </div>
      <el-button
        :disabled="structuralLocked || form.questions.length >= 200"
        @click="form.questions.push(blankQuestion())"
      >
        添加题目
      </el-button>

      <div v-if="structuralLocked" class="cc-tip cc-tip-block">
        已经开始或有答卷后，题目、份数、记名方式和开始提醒改不了了；标题、描述和截止时间仍可改
      </div>
    </div>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="handleSubmit">
        {{ isEdit ? '保存修改' : '发起收集' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  createCollection,
  getCollection,
  getCollections,
  getCollectionTargets,
  updateCollection
} from '@/api/collection'
import { getRoster } from '@/api/vote'
import { canEditTimes, POLL_LETTERS as letters } from '@/utils/poll'
import {
  CHOICE_TYPES,
  UPLOAD_TYPES,
  QUESTION_TYPES,
  RATING_MAX,
  RATING_MIN,
  VISIBLE_IF_OPS,
  blankForm,
  blankQuestion,
  formFromCollection,
  hasQuestionContent,
  questionsFromCollection,
  visibleIfOpLabel
} from '@/utils/collection'
import { isLeagueMember, scopeFromRows } from '@/utils/roster'
import StudentBatchInput from '@/components/StudentBatchInput.vue'
import { errText } from '@/utils/request'

const emit = defineEmits(['saved'])

const visible = ref(false)
const submitting = ref(false)
const rosterLoading = ref(false)
const roster = ref([])

const editingId = ref(null)
const isEdit = computed(() => editingId.value !== null)
const editingStatus = ref('pending')
const editTargetCount = ref(0)
const editingNotified = ref(false)
const timeEdit = computed(() => canEditTimes(editingStatus.value))
/** 已经开始（或有答卷）：题目结构、份数、记名登录锁定 */
const structuralLocked = computed(() => isEdit.value && editingStatus.value !== 'pending')
const notifyLocked = computed(() => structuralLocked.value || editingNotified.value)

const form = reactive(blankForm())
const competition = ref(false)

/** 可复用的旧收集（只留题目数 > 0 的） */
const reuseCollections = ref([])
const reuseLoading = ref(false)
const reuseId = ref(null)
/** 名单加载的 promise：复用范围要等名单回来，才能过滤掉已不在校的学号 */
let rosterPromise = null

function reset() {
  Object.assign(form, blankForm())
  competition.value = false
  reuseCollections.value = []
  reuseLoading.value = false
  reuseId.value = null
  editingId.value = null
  editingStatus.value = 'pending'
  editTargetCount.value = 0
  editingNotified.value = false
}

function open() {
  reset()
  visible.value = true
  rosterPromise = fetchRoster()
  fetchReuseCollections()
}

async function openForEdit(row) {
  reset()
  try {
    const collection = await getCollection(row.id)
    Object.assign(form, blankForm(), formFromCollection(collection))
    editingId.value = collection.id
    editingStatus.value = collection.status || 'pending'
    editTargetCount.value = collection.target_count || 0
    editingNotified.value = !!collection.start_notified_at
    competition.value = !!collection.max_responses
    roster.value = []
    visible.value = true
  } catch (e) {
    ElMessage.error(errText(e, '读取收集失败'))
  }
}

async function fetchRoster() {
  rosterLoading.value = true
  try {
    const { items } = await getRoster()
    roster.value = items
    form.targets = items.map((student) => student.student_no)
  } catch (e) {
    ElMessage.error(errText(e, '读取名单失败'))
  } finally {
    rosterLoading.value = false
  }
}

function selectAll() {
  form.targets = roster.value.map((student) => student.student_no)
}
function selectCommittee() {
  form.targets = roster.value.filter((student) => student.committee).map((s) => s.student_no)
}
function selectLeague() {
  form.targets = roster.value.filter(isLeagueMember).map((s) => s.student_no)
}

/** 打开竞争填写时，总数至少得容得下每人份数 */
function onCompetitionChange(enabled) {
  if (enabled && form.max_responses < form.submit_quota) {
    form.max_responses = form.submit_quota
  }
}

/** 拉可见的旧收集（最近 100 场，和投票复用同一个上限） */
async function fetchReuseCollections() {
  reuseLoading.value = true
  try {
    const { items } = await getCollections({ page: 1, page_size: 100 })
    reuseCollections.value = (items || []).filter((item) => item.question_count > 0)
  } catch {
    reuseCollections.value = []
  } finally {
    reuseLoading.value = false
  }
}

/**
 * 选中一份旧收集 → 替换题目；能管理它时把可填写范围也带过来
 *
 * 标题、时间、份数、记名方式仍是这一场的新决定。范围只对发起人/管理员开放，
 * 所以不归你管的旧收集只复制题目。
 */
async function reuseQuestions(id) {
  if (!id) return
  const selected = reuseCollections.value.find((item) => item.id === id)
  const willReuseScope = !!selected?.can_manage

  const hasContent = form.questions.length > 1 || form.questions.some(hasQuestionContent)
  const scopeTouched = form.targets.length !== roster.value.length
  if (hasContent || (willReuseScope && scopeTouched)) {
    try {
      await ElMessageBox.confirm(
        `复制会覆盖当前题目${willReuseScope ? '，并用这场收集的可填写范围替换当前勾选' : ''}。继续吗？`,
        '覆盖现有内容？',
        { type: 'warning', confirmButtonText: '覆盖', cancelButtonText: '取消' }
      )
    } catch {
      reuseId.value = null
      return
    }
  }

  reuseLoading.value = true
  try {
    const detail = await getCollection(id)
    form.questions = questionsFromCollection(detail)

    let scopeCopied = false
    if (willReuseScope) {
      try {
        const data = await getCollectionTargets(id)
        if (rosterPromise) await rosterPromise
        const targets = scopeFromRows(data.items, roster.value)
        if (targets.length) {
          form.targets = targets
          scopeCopied = true
        }
      } catch {
        // 范围复制失败不影响题目；下面统一说明
      }
    }

    const count = form.questions.length
    if (scopeCopied) {
      ElMessage.success(
        `已复制「${detail.title || '这场收集'}」的 ${count} 道题和 ${form.targets.length} 人的可填写范围`
      )
    } else if (willReuseScope) {
      ElMessage.success(
        `已复制 ${count} 道题；旧范围里没有当前仍在名单的同学，请手动选择`
      )
    } else {
      ElMessage.success(
        `已复制 ${count} 道题；你不在管理者名单里，可填写范围没有复制`
      )
    }
  } catch (e) {
    reuseId.value = null
    ElMessage.error(errText(e, '读取这场收集的题目失败'))
  } finally {
    reuseLoading.value = false
  }
}

function onTypeChange(question, index = form.questions.indexOf(question)) {
  if (CHOICE_TYPES.has(question.qtype)) {
    if (!question.options?.length) question.options = ['', '']
    question.max_choices = Math.min(Math.max(question.max_choices || 2, 2), question.options.length)
  } else {
    question.options = []
    question.max_choices = 1
  }
  // 题型变了，引用它的显示条件的运算符/选项都可能失效，直接清掉更清楚
  form.questions.forEach((target, targetIndex) => {
    if (targetIndex > index && target.visible_if?.question_index === index) {
      target.visible_if = null
    }
  })
}

// ---------- 题目显示条件 ----------

function questionShortTitle(question, index) {
  const title = (question?.title || '').trim()
  if (!title) return `第 ${index + 1} 题`
  return title.length > 16 ? `${title.slice(0, 16)}…` : title
}

function logicSourceOptions(index) {
  return form.questions.slice(0, index).map((question, sourceIndex) => ({
    index: sourceIndex,
    question
  }))
}

function sourceQuestion(question) {
  const index = question?.visible_if?.question_index
  return Number.isInteger(index) ? form.questions[index] || null : null
}

function opsForSource(question) {
  const source = sourceQuestion(question)
  return source ? VISIBLE_IF_OPS[source.qtype] || [] : []
}

function isChoiceSource(question) {
  const source = sourceQuestion(question)
  return !!source && CHOICE_TYPES.has(source.qtype)
}

function isRatingSource(question) {
  const source = sourceQuestion(question)
  return !!source && source.qtype === 'rating'
}

function addVisibleCondition(question, index) {
  if (index <= 0) return
  onVisibleSourceChange(question, index, index - 1)
}

const ratingChoices = Array.from(
  { length: RATING_MAX - RATING_MIN + 1 },
  (_, index) => RATING_MIN + index
)

function onVisibleSourceChange(question, index, sourceIndex) {
  if (sourceIndex === null || sourceIndex === undefined || sourceIndex === '') {
    question.visible_if = null
    return
  }
  if (sourceIndex >= index) {
    question.visible_if = null
    return
  }
  const source = form.questions[sourceIndex]
  const op = (VISIBLE_IF_OPS[source?.qtype] || [])[0] || 'filled'
  let values = []
  if (CHOICE_TYPES.has(source?.qtype)) values = [0]
  else if (source?.qtype === 'rating') values = [3]
  question.visible_if = { question_index: sourceIndex, op, values }
}

function removeQuestion(index) {
  form.questions.splice(index, 1)
  form.questions.forEach((question) => {
    const cond = question.visible_if
    if (!cond) return
    if (cond.question_index === index) {
      question.visible_if = null
    } else if (cond.question_index > index) {
      cond.question_index -= 1
    }
  })
}

function removeOption(questionIndex, optionIndex) {
  const question = form.questions[questionIndex]
  question.options.splice(optionIndex, 1)
  if (!CHOICE_TYPES.has(question.qtype)) return
  // 引用这道题选项的条件里，被删的下标同步移除、后面的下标前移
  form.questions.forEach((target, targetIndex) => {
    if (targetIndex <= questionIndex || target.visible_if?.question_index !== questionIndex) return
    const values = target.visible_if.values || []
    target.visible_if.values = values
      .filter((value) => value !== optionIndex)
      .map((value) => (value > optionIndex ? value - 1 : value))
    if (!target.visible_if.values.length) target.visible_if = null
  })
}

function typeHint(question) {
  const qtype = question.qtype
  if (qtype === 'confirm') return '确认题：只有一个复选框，题干就是需要确认的表述'
  if (qtype === 'short_text') return '短文本：最多 200 字'
  if (qtype === 'long_text') return '长文本：最多 2000 字'
  if (qtype === 'image') return `JPG / PNG / WebP，单张 10MB，自动压缩${question.whiten_mode !== 'off' ? '；逐张选择，可用原图' : ''}`
  if (qtype === 'file') {
    return '图片 / 音视频 / 文档 / 压缩包，单个 50MB'
  }
  if (qtype === 'rating') return '评分：1–5 分'
  return ''
}

function buildQuestions() {
  return form.questions.map((question) => {
    const choice = CHOICE_TYPES.has(question.qtype)
    const image = question.qtype === 'image'
    return {
      title: question.title.trim(),
      description: (question.description || '').trim(),
      qtype: question.qtype,
      required: question.required,
      max_files: UPLOAD_TYPES.has(question.qtype) ? question.max_files : null,
      // 白化和「只允许现场拍」只对图片题成立：附件题传的是 PDF/压缩包。
      // 后端也会再归零一次，这里显式给值是为了请求体自解释
      whiten_mode: image && question.whiten_mode !== 'off' ? 'prompt' : 'off',
      camera_only: image ? !!question.camera_only : false,
      options: choice ? question.options.map((option) => option.trim()) : [],
      max_choices:
        question.qtype === 'multiple'
          ? Math.min(question.max_choices || 2, question.options.length)
          : choice
            ? 1
            : null,
      visible_if: question.visible_if
        ? {
            question_index: question.visible_if.question_index,
            op: question.visible_if.op,
            values: [...(question.visible_if.values || [])]
          }
        : null
    }
  })
}

function firstError() {
  if (!form.title.trim()) return '请填写标题'
  if (!form.start_at) return '请选择开始时间'
  if (!form.end_at) return '请选择截止时间'
  if (form.end_at <= form.start_at) return '截止时间必须晚于开始时间'
  if (!isEdit.value && !form.targets.length) return '至少要选一名可填写的同学'
  if (!form.questions.length) return '至少一道题'
  for (let i = 0; i < form.questions.length; i += 1) {
    const question = form.questions[i]
    if (UPLOAD_TYPES.has(question.qtype) && (!Number.isInteger(question.max_files) || question.max_files < 1)) {
      return `第 ${i + 1} 题的最大上传数量须为正整数`
    }
    if (!question.title.trim()) return `第 ${i + 1} 题还没写题干`
    if (CHOICE_TYPES.has(question.qtype)) {
      const options = question.options.map((option) => option.trim())
      if (options.length < 2) return `第 ${i + 1} 题至少要有两个选项`
      if (options.some((option) => !option)) return `第 ${i + 1} 题有空白选项`
      if (new Set(options).size !== options.length) return `第 ${i + 1} 题有重复的选项`
      if (question.qtype === 'multiple' && (question.max_choices || 0) > options.length) {
        return `第 ${i + 1} 题的「最多选几项」不能超过选项数`
      }
    }
    const cond = question.visible_if
    if (cond) {
      if (!Number.isInteger(cond.question_index) || cond.question_index < 0 || cond.question_index >= i) {
        return `第 ${i + 1} 题的显示条件只能引用它前面的题目`
      }
      const source = form.questions[cond.question_index]
      if (!(VISIBLE_IF_OPS[source.qtype] || []).includes(cond.op)) {
        return `第 ${i + 1} 题的显示条件与第 ${cond.question_index + 1} 题的题型不匹配`
      }
      if (CHOICE_TYPES.has(source.qtype)) {
        const values = cond.values || []
        if (!values.length) return `第 ${i + 1} 题请选择显示条件的选项`
        if (source.qtype === 'single' && values.length !== 1) {
          return `第 ${i + 1} 题的显示条件只能选一个选项`
        }
        if (values.some((value) => !Number.isInteger(value) || value < 0 || value >= source.options.length)) {
          return `第 ${i + 1} 题的显示条件引用了不存在的选项`
        }
      }
      if (source.qtype === 'rating') {
        const values = cond.values || []
        if (values.length !== 1 || !Number.isInteger(values[0]) ||
          values[0] < RATING_MIN || values[0] > RATING_MAX) {
          return `第 ${i + 1} 题的显示条件要选一个 ${RATING_MIN}–${RATING_MAX} 的分数`
        }
      }
    }
  }
  if (form.submit_quota < 1) return '每人份数至少 1'
  if (competition.value && form.max_responses < form.submit_quota) {
    return '竞争总份数不能小于每人可填份数'
  }
  return ''
}

async function handleSubmit() {
  const problem = firstError()
  if (problem) return ElMessage.warning(problem)

  submitting.value = true
  try {
    const questions = buildQuestions()
    const maxResponses = competition.value ? form.max_responses : 0
    if (isEdit.value) {
      const payload = {
        title: form.title.trim(),
        description: form.description.trim()
      }
      if (timeEdit.value.start_at) payload.start_at = form.start_at
      if (timeEdit.value.end_at) payload.end_at = form.end_at
      if (!structuralLocked.value) {
        payload.anonymous = form.anonymous
        payload.submit_quota = form.submit_quota
        payload.max_responses = maxResponses
        payload.questions = questions
      }
      if (!notifyLocked.value) payload.notify_on_start = form.notify_on_start
      payload.allow_withdraw = form.allow_withdraw
      await updateCollection(editingId.value, payload)
      ElMessage.success('已保存')
    } else {
      await createCollection({
        title: form.title.trim(),
        description: form.description.trim(),
        anonymous: form.anonymous,
        allow_withdraw: form.allow_withdraw,
        start_at: form.start_at,
        end_at: form.end_at,
        notify_on_start: form.notify_on_start,
        submit_quota: form.submit_quota,
        max_responses: maxResponses,
        targets: [...form.targets],
        questions
      })
      ElMessage.success(
        form.notify_on_start ? '已发起，开始时将提醒范围内的同学' : '已发起'
      )
    }
    visible.value = false
    emit('saved')
  } catch (e) {
    ElMessage.error(errText(e, isEdit.value ? '保存失败' : '发起失败'))
  } finally {
    submitting.value = false
  }
}

defineExpose({ open, openForEdit })
</script>

<style scoped>
.cc-body {
  max-height: 68vh;
  overflow-y: auto;
  padding-right: 6px;
}

.cc-h {
  margin: 22px 0 10px;
  font-size: 15px;
  color: var(--el-text-color-primary);
}

.cc-count {
  margin-left: 8px;
  font-size: 12px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}

.cc-tip {
  margin-top: 4px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}

.cc-tip-block {
  margin-top: 12px;
  padding: 8px 10px;
  border-radius: 6px;
  background: var(--el-fill-color-light);
}

.cc-inline-tip {
  margin: 0 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.cc-reuse {
  margin-bottom: 12px;
}

.cc-scope-btns {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}

.cc-roster {
  max-height: 180px;
  overflow-y: auto;
  padding: 8px 12px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}

.cc-roster :deep(.el-checkbox-group) {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
}

.cc-roster-item {
  margin-right: 0;
}

.cc-no {
  margin: 0 6px 0 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.cc-q {
  margin-bottom: 12px;
  padding: 12px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.cc-q-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: nowrap;
}

.cc-q-head > * {
  flex: none;
}

.cc-q-index {
  flex: none;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-regular);
}

.cc-q-title {
  flex: 1 1 0;
  min-width: 120px;
}

.cc-q-desc {
  margin-top: 8px;
}

.cc-opt {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
}

.cc-letter {
  display: inline-block;
  min-width: 1.5em;
  flex: none;
}

.cc-opt-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
}
.cc-upload-settings { display: grid; gap: 10px; margin-top: 12px; }
.cc-upload-count, .cc-upload-switches, .cc-upload-toggle { display: flex; align-items: center; }
.cc-upload-count { gap: 8px; }
.cc-upload-count :deep(.el-input-number) { width: 112px; }
.cc-upload-switches { flex-wrap: wrap; gap: 12px 28px; }
.cc-upload-toggle { gap: 12px; }
.cc-upload-toggle label { cursor: pointer; }
.cc-logic {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 8px;
  padding: 6px 8px;
  border-radius: 4px;
  background: var(--el-fill-color-lighter);
}

.cc-logic-label {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.cc-logic-source {
  width: 165px;
}

.cc-logic-op {
  width: 115px;
}

.cc-logic-values {
  width: 150px;
  max-width: 180px;
}

.cc-logic-rating {
  width: 88px;
}
</style>
