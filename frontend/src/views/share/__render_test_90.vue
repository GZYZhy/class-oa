<!--
  投票外链页：/share/vote/{token}

  站内列表点「投票」也跳到这里 —— 站内站外是同一张整页，不再经过
  「投票列表 → 弹窗」两级。

  公开信息（标题、完整描述、范围、状态、时间、人数）任何人可见；
  题目、选项、作答和票数只在登录且在范围内时由后端下发。
-->
<template>
  <ShareLayout kind-label="投票" :back-to="poll?.is_login ? '/vote' : ''">
    <ShareState v-if="loading" type="loading" title="正在读取投票…" />

    <ShareState
      v-else-if="error"
      :type="notFound ? 'invalid' : 'network'"
      :title="notFound ? '' : '打不开这场投票'"
      :description="error"
      :retry="!notFound"
      @retry="load()"
    />

    <template v-else-if="poll">
      <div class="sv-wrap">
        <!-- 题目和作答要带「谁在看」的水印，和站内投票页一致 -->
        <Watermark :text="watermarkText" />

        <div class="sv-title-row">
          <h2 class="sv-title">{{ poll.title }}</h2>
          <el-tag :type="statusTag(poll.status)" size="small">{{ statusLabel(poll.status) }}</el-tag>
          <el-tag v-if="poll.anonymous" type="warning" size="small" effect="plain">不记名</el-tag>
          <el-tag v-if="poll.mode === 'ballot'" type="success" size="small" effect="plain">选票</el-tag>
        </div>

        <!-- 公开信息：标题、完整描述（Markdown）、范围、时间、人数 -->
        <div
          v-if="poll.description"
          class="sv-desc markdown-body"
          v-html="renderMarkdown(poll.description)"
        ></div>
        <div class="sv-meta">
          <span>范围：{{ poll.scope_label || '—' }}</span>
          <span>应投 {{ poll.target_count }} 人</span>
          <span v-if="poll.mode === 'ballot'">{{ poll.candidate_count }} 名候选人</span>
          <span v-else>{{ poll.question_count }} 道题</span>
          <span>{{ formatDateTime(poll.start_at) }} 起</span>
          <span>截止 {{ formatDateTime(poll.end_at) }}</span>
        </div>

        <!-- 游客：公开信息照常看，登录后才能参与 -->
        <div v-if="!poll.is_login" class="sv-cta">
          <p class="sv-tip">登录后即可查看题目并参与投票</p>
          <a :href="loginHref"><el-button type="primary" size="large">登录后参与</el-button></a>
        </div>

        <!-- 登录了但不在范围内：统一的无权限提示，公开信息仍然保留 -->
        <ShareState
          v-else-if="!poll.in_scope"
          type="forbidden"
          title="没有权限查看题目"
          description="你不在本次范围内"
          :home="false"
        />

        <!-- 范围内：能投就是整页答卷，不能投就是只读回显；
             结果一旦发布，这一页直接换成统计结果，不再叠一份自己的答卷 -->
        <template v-else>
          <template v-if="!resultsOnPage">
            <el-alert
              v-if="justVoted"
              type="success"
              :closable="false"
              show-icon
              class="sv-alert"
              title="投票已提交"
            />
            <template v-if="poll.mode === 'ballot'">
              <!-- 只读态的说明：不记名只留一句「已提交」，记名把本人选票回显出来 -->
              <el-alert
                v-if="ballotNotice"
                :type="ballotNotice.type"
                :closable="false"
                show-icon
                class="sv-alert"
                :title="ballotNotice.title"
                :description="ballotNotice.description"
              />
              <BallotPaper
                v-if="!poll.has_voted || poll.my_ballot"
                :poll="poll"
                :submission="poll.my_ballot"
                :readonly="!poll.can_vote"
                :submitting="submitting"
                @submit="handleBallotSubmit"
                @close="router.push('/vote')"
              />
            </template>
            <VoteBallot
              v-else
              :poll="poll"
              :submitting="submitting"
              @submit="handleSubmit"
              @close="router.push('/vote')"
            />
          </template>
        </template>

        <!-- 结果统计只在「结果页」出现：有管理权的人（发起人/共同管理人/管理员）
             要看结果回「投票管理」，不在这里看 -->
        <div v-if="resultsOnPage && poll.questions?.length" class="sv-results">
          <div class="sv-results-head">
            <h3 class="sv-results-title">投票结果</h3>
            <!-- 纯前端重排，不改票数：选举时先看谁领先 -->
            <el-button size="small" @click="tallySorted = !tallySorted">
              {{ tallySorted ? '按选项顺序' : '按得票排序' }}
            </el-button>
          </div>
          <p class="sv-hint">
            已投 {{ poll.voted_count }} / {{ poll.target_count }} 人。<template
              v-if="hasMultiQuestion"
              >多选题每人可选的项数不止一个，所以一道题的票数之和会大于人数</template
            >
          </p>
          <div v-for="(q, i) in poll.questions" :key="q.id" class="sv-rq">
            <div class="sv-q-title">
              <span>{{ i + 1 }}. {{ q.title }}</span>
              <el-tag v-if="q.multiple" size="small" type="info" effect="plain">多选</el-tag>
              <span class="sv-sub">共 {{ sumOf(q) }} 项选择</span>
            </div>
            <div v-for="j in tallyOrder(q, tallySorted)" :key="j" class="sv-opt">
              <span class="sv-opt-name">
                <span class="sv-opt-letter">{{ letters[j] }}.</span> {{ q.options[j] }}
              </span>
              <el-progress
                :percentage="percentOf(q, j)"
                :stroke-width="14"
                :show-text="false"
                class="sv-bar"
              />
              <span class="sv-opt-num">{{ q.tallies?.[j] ?? 0 }} 票</span>
            </div>
          </div>
        </div>

        <div v-if="resultsOnPage && poll.mode === 'ballot' && ballotResult" class="sv-results">
          <div class="sv-results-head">
            <h3 class="sv-results-title">计票结果</h3>
          </div>
          <p class="sv-hint">
            当前收到选票 {{ ballotResult.total_submissions }} 张，
            有效 {{ ballotResult.valid_count }} 张，无效 {{ ballotResult.invalid_count }} 张。
            同意率按有权表决人数（{{ ballotResult.target_count }} 人）计算。
          </p>
          <el-table :data="ballotResult.candidates" size="small" border>
            <el-table-column label="候选人" min-width="120">
              <template #default="{ row }">
                {{ row.name }}<span v-if="row.is_writein">[另选]</span>
              </template>
            </el-table-column>
            <el-table-column prop="agree" label="同意" width="80" align="center" />
            <el-table-column prop="disagree" label="不同意" width="90" align="center" />
            <el-table-column prop="abstain" label="弃权" width="80" align="center" />
            <el-table-column label="同意率" width="90" align="center">
              <template #default="{ row }">{{ row.percent }}%</template>
            </el-table-column>
          </el-table>
        </div>

        <el-alert
          v-if="poll.in_scope && poll.status === 'closed' && !poll.results_published"
          type="info"
          :closable="false"
          show-icon
          title="结果待发起人发布"
          class="sv-pending"
        />
      </div>
    </template>
  </ShareLayout>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import ShareLayout from '@/components/share/ShareLayout.vue'
import ShareState from '@/components/share/ShareState.vue'
import VoteBallot from '@/components/VoteBallot.vue'
import BallotPaper from '@/components/BallotPaper.vue'
import Watermark from '@/components/Watermark.vue'
import { getBallotResult, getPollShareInfo, submitBallot, votePoll } from '@/api/vote'
import { useWatermark } from '@/composables/useWatermark'
import { markdownPreview } from '@/utils/collection'
import { formatDateTime } from '@/utils/format'
import { renderMarkdown } from '@/utils/markdown'
import { errText } from '@/utils/request'
import {
  POLL_LETTERS as letters,
  percentOf,
  statusLabel,
  statusTag,
  sumOf,
  tallyOrder
} from '@/utils/poll'
import { applyShareMeta, resetShareMeta } from '@/utils/share-meta'
import { attachSharePath, detachSharePath, sharePath, shareUrl } from '@/utils/share-url'

const route = useRoute()
const router = useRouter()
const watermarkText = useWatermark()

const token = computed(() => String(route.params.token || ''))
const loading = ref(false)
const error = ref('')
const notFound = ref(false)
const poll = ref({"id":1,"share_token":"1.abcdef","title":"要不要聚餐","description":"","anonymous":false,"status":"closed","start_at":"2026-10-21T10:00:00","end_at":"2026-10-21T18:00:00","scope_label":"全班","question_count":2,"target_count":3,"voted_count":0,"is_login":true,"in_scope":true,"is_target":true,"has_voted":true,"results_visible":false,"can_manage":false,"can_vote":false,"questions":[{"id":1,"title":"单选","multiple":false,"max_choices":1,"options":["甲","乙"],"my_choices":[0],"tallies":null},{"id":2,"title":"多选","multiple":true,"max_choices":2,"options":["丙","丁"],"my_choices":[0],"tallies":null}]})
const submitting = ref(false)
const justVoted = ref(false)
const ballotResult = ref(null)
/** 结果是否按得票从多到少排；只是看的习惯，换一场不用重设 */
const tallySorted = ref(false)

/**
 * 这一页是不是「结果页」：在范围内 + 结果已对外发布。
 *
 * 判据必须是 results_published（已结束 + 发起人点过发布）而不是 results_visible：
 * 后者对发起人/共同管理人/管理员恒为 true（他们随时能看实时票数），拿它当开关
 * 会让管理者一开场就看到统计、反而投不了票 —— 这一页对管理者和普通人必须一样：
 * 无权限给无权限、能投给题目、投过/结束未发布给回执、发布了给统计。
 */
const resultsOnPage = computed(() =>
  !!(poll.value?.in_scope && poll.value?.results_published)
)

/** 整卷有没有多选题：没有就别挂「票数之和会大于人数」那句，单选题看不出来 */
const hasMultiQuestion = computed(() =>
  (poll.value?.questions || []).some((q) => q.multiple)
)

/**
 * 选票只读态的说明句：能填时什么都不说，不能填时按「投没投过 + 记名与否」决定说哪句。
 * 不记名票后端根本不下发本人选票，所以这里只给一句「已提交」，不假装回显。
 */
const ballotNotice = computed(() => {
  const p = poll.value
  if (!p || p.mode !== 'ballot' || p.can_vote) return null
  // 刚交完由顶部那条「选票已提交」负责，别重复挂
  if (justVoted.value) return null
  const closed = p.status === 'closed'
  if (p.has_voted && p.anonymous) {
    return {
      type: closed ? 'info' : 'success',
      title: closed ? '不记名选票提交后不再提供查看' : '选票已提交',
      description: ''
    }
  }
  if (p.has_voted) {
    return {
      type: 'info',
      title: closed ? '以下是你当时提交的选票' : '你已经提交过选票，不能改票',
      description: ''
    }
  }
  const title = {
    pending: '到时间后才能填写',
    locked: '等发起人解锁后才能继续',
    closed: '你没有提交选票'
  }[p.status] || '当前不能填写选票'
  return { type: 'info', title, description: '' }
})

const loginHref = computed(() => `#/login?redirect=${encodeURIComponent(route.fullPath)}`)

/** 卡片摘要：和站内分享弹窗、服务端 meta 用同一套口径 */
function cardOf(data) {
  const tail = [
    statusLabel(data.status),
    data.scope_label,
    data.anonymous ? '不记名' : '记名',
    `应投 ${data.target_count} 人`,
    data.mode === 'ballot' ? `${data.candidate_count || 0} 名候选人` : `${data.question_count} 道题`,
    `截止 ${formatDateTime(data.end_at)}`
  ]
    .filter(Boolean)
    .join(' · ')
  const description = data.description ? `${markdownPreview(data.description, 60)}｜${tail}` : tail
  return {
    title: `投票：${data.title || '投票表决'}`,
    description,
    url: shareUrl('vote', token.value)
  }
}

async function load() {
  if (!token.value) {
    loading.value = false
    notFound.value = true
    error.value = '链接不完整，请向发布人重新要一次投票链接'
    return
  }

  loading.value = true
  error.value = ''
  notFound.value = false
  try {
    const data = await getPollShareInfo(token.value)
    poll.value = data
    justVoted.value = false
    ballotResult.value = null
    if (data.mode === 'ballot' && data.results_published) {
      try {
        ballotResult.value = await getBallotResult(data.id)
      } catch {
        // 结果接口失败不影响选票填写
      }
    }

    applyShareMeta({ ...cardOf(data), index: true })
    // 站内 hash 地址补成真实路径，转发时爬虫才能读到 meta
    attachSharePath(sharePath('vote', token.value))
  } catch (e) {
    if (e?.response?.status === 404) {
      notFound.value = true
      error.value = '这场投票不存在、已删除，或链接已失效'
    } else {
      error.value = '网络不稳定，请稍后重试'
    }
  } finally {
    loading.value = false
  }
}

async function handleSubmit(answers) {
  submitting.value = true
  try {
    await votePoll(poll.value.id, { answers })
    ElMessage.success('投票成功，谢谢参与')
    justVoted.value = true
    // 重新取一次分享信息：投过之后 can_vote / has_voted / 目标人数都以服务端为准
    poll.value = await getPollShareInfo(token.value)
    applyShareMeta({ ...cardOf(poll.value), index: true })
  } catch (e) {
    ElMessage.error(errText(e, '投票失败'))
  } finally {
    submitting.value = false
  }
}

async function handleBallotSubmit(payload) {
  submitting.value = true
  try {
    await submitBallot(poll.value.id, payload)
    ElMessage.success('选票已提交')
    justVoted.value = true
    poll.value = await getPollShareInfo(token.value)
    if (poll.value.mode === 'ballot' && poll.value.results_published) {
      ballotResult.value = await getBallotResult(poll.value.id)
    }
    applyShareMeta({ ...cardOf(poll.value), index: true })
  } catch (e) {
    ElMessage.error(errText(e, '选票提交失败'))
  } finally {
    submitting.value = false
  }
}

onMounted(load)
watch(token, (next, prev) => {
  if (next && next !== prev) load()
})
onUnmounted(() => {
  detachSharePath('/share/vote/')
  resetShareMeta()
})
</script>

<style scoped>
.sv-wrap {
  /* 水印的定位基准 */
  position: relative;
}

.sv-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.sv-title {
  margin: 0;
  font-size: 20px;
  line-height: 1.5;
  color: var(--el-text-color-primary);
}

.sv-desc {
  margin-top: 10px;
  color: var(--el-text-color-regular);
  line-height: 1.7;
}

/* 轻量 Markdown：只补排版，不引入富文本样式库 */
.sv-desc :deep(h1),
.sv-desc :deep(h2),
.sv-desc :deep(h3) {
  margin: 12px 0 6px;
  font-size: 16px;
  line-height: 1.5;
}

.sv-desc :deep(p) {
  margin: 6px 0;
}

.sv-desc :deep(ul),
.sv-desc :deep(ol) {
  margin: 6px 0;
  padding-left: 1.4em;
}

.sv-desc :deep(blockquote) {
  margin: 8px 0;
  padding: 4px 10px;
  border-left: 3px solid var(--el-border-color);
  color: var(--el-text-color-secondary);
}

.sv-desc :deep(code) {
  padding: 1px 4px;
  border-radius: 3px;
  background: var(--el-fill-color-light);
  font-size: 0.92em;
}

.sv-desc :deep(a) {
  color: var(--el-color-primary);
}

.sv-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  margin: 12px 0 18px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.sv-cta {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 16px 0 8px;
}

.sv-tip {
  margin: 0;
  color: var(--el-text-color-secondary);
}

.sv-alert {
  margin-bottom: 12px;
}

.sv-pending {
  margin-top: 16px;
}

.sv-results {
  margin-top: 24px;
  padding-top: 18px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.sv-results-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 8px;
}

.sv-results-title {
  margin: 0;
  font-size: 16px;
  color: var(--el-text-color-primary);
}

.sv-hint {
  margin: 0 0 14px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  line-height: 1.6;
}

.sv-rq {
  margin-bottom: 18px;
}

.sv-q-title {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 8px;
  font-weight: 600;
}

.sv-sub {
  font-size: 12px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}

.sv-opt {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 6px;
}

.sv-opt-name {
  width: 190px;
  flex: none;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sv-opt-letter {
  display: inline-block;
  min-width: 1.5em;
}

.sv-bar {
  flex: 1;
}

.sv-opt-num {
  width: 52px;
  flex: none;
  text-align: right;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

@media (max-width: 560px) {
  .sv-opt-name {
    width: 120px;
  }
}
</style>
