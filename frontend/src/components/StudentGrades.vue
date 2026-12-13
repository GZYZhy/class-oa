<template>
  <el-collapse v-model="opened" class="detail-collapse student-grades" @change="onToggle">
    <el-collapse-item name="grades">
      <template #title><span class="grade-section-title"><el-icon><Reading /></el-icon>考试成绩</span></template>
      <StudentRecordSearch v-model="keyword" placeholder="搜索考试名称" @search="search" @reset="resetSearch" />
      <ListFeedback :error="error" :loading="loading" @retry="load" />
      <div v-loading="loading" class="grade-history">
        <article v-for="exam in items" :key="exam.test_id" class="grade-exam">
          <header class="grade-exam-heading">
            <div><h5>{{ exam.name }}</h5><time>{{ exam.tested_at }}</time></div>
            <el-button link type="primary" @click="openExam(exam)">查看考试明细<el-icon><TopRight /></el-icon></el-button>
          </header>
          <p v-if="exam.remark" class="grade-exam-remark">{{ exam.remark }}</p>
          <el-table v-if="!isMobile" :data="exam.scores" size="small" stripe border>
            <el-table-column prop="subject" label="科目" min-width="120" />
            <el-table-column label="成绩" min-width="120"><template #default="{ row }"><span :class="valueClass(row)">{{ displayValue(row) }}</span></template></el-table-column>
            <el-table-column label="结果" width="90" align="center"><template #default="{ row }"><el-tag v-if="row.mode === 'score' && row.passed !== null" :type="row.passed ? 'success' : 'danger'" size="small">{{ row.result }}</el-tag><span v-else>—</span></template></el-table-column>
            <el-table-column label="个人百分位" width="120" align="center"><template #default="{ row }">{{ rankText(row) }}</template></el-table-column>
          </el-table>
          <ul v-else class="grade-subjects">
            <li v-for="score in exam.scores" :key="score.subject_id">
              <strong>{{ score.subject }}</strong><span :class="valueClass(score)">{{ displayValue(score) }}</span>
              <span v-if="score.mode === 'score' && score.passed !== null" class="grade-subject-note">{{ score.result }}</span>
              <span v-if="score.rank_percent !== null" class="grade-subject-note">{{ rankText(score) }}</span>
            </li>
          </ul>
        </article>
        <el-empty v-if="!loading && !error && !items.length" :description="appliedKeyword ? '没有找到相关成绩' : '还没有成绩记录'" :image-size="60" />
      </div>
      <el-pagination v-if="total > pageSize" v-model:current-page="page" :page-size="pageSize" :total="total" layout="total, prev, pager, next" :pager-count="5" size="small" class="grade-pager" @current-change="load" />
    </el-collapse-item>
  </el-collapse>
</template>
<script setup>
import { ref, watch } from 'vue'
import { Reading, TopRight } from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'
import { getStudentGrades } from '@/api/grade'
import { useLatestRequest } from '@/composables/useLatestRequest'
import { useIsMobile } from '@/composables/useIsMobile'
import { errText } from '@/utils/request'
import ListFeedback from '@/components/ListFeedback.vue'
import StudentRecordSearch from '@/components/StudentRecordSearch.vue'
const props = defineProps({ studentId: { type: Number, required: true }, active: Boolean })
const router = useRouter(), isMobile = useIsMobile(), latest = useLatestRequest()
const opened = ref([]), keyword = ref(''), appliedKeyword = ref(''), loading = ref(false), error = ref('')
const items = ref([]), total = ref(0), page = ref(1), pageSize = 10
watch(() => [props.studentId, props.active], () => {
  latest.start(); opened.value = []; keyword.value = ''; appliedKeyword.value = ''
  items.value = []; total.value = 0; page.value = 1; loading.value = false; error.value = ''
})
function onToggle(names) { if (names.includes('grades')) load() }
function search() { appliedKeyword.value = keyword.value.trim(); page.value = 1; load() }
function resetSearch() { keyword.value = ''; search() }
async function load() {
  if (!props.active || !opened.value.includes('grades')) return
  const requestId = latest.start(), studentId = props.studentId
  loading.value = true; error.value = ''; items.value = []
  try {
    const data = await getStudentGrades(studentId, { keyword: appliedKeyword.value, page: page.value, page_size: pageSize })
    if (!latest.isCurrent(requestId) || props.studentId !== studentId || !props.active) return
    items.value = data.items; total.value = data.total
    if (!items.value.length && total.value && page.value > 1) { page.value = 1; await load() }
  } catch (e) {
    if (latest.isCurrent(requestId) && props.active) error.value = errText(e, '加载考试成绩失败')
  } finally { if (latest.isCurrent(requestId)) loading.value = false }
}
function displayValue(score) {
  if (!score.value) return '未录入'
  return score.mode === 'score' && score.passed !== null ? `${score.value} / ${score.full_score}` : score.value
}
function valueClass(score) { return score.passed === false || ['缺考', '违纪'].includes(score.value) ? 'grade-value-danger' : score.passed === true ? 'grade-value-success' : '' }
function rankText(score) { return score.rank_percent === null ? '—' : `排在前 ${score.rank_percent}%` }
function openExam(exam) { window.open(router.resolve({ path: '/grades', query: { test: exam.test_id } }).href, '_blank', 'noopener') }
</script>
<style scoped>
.grade-section-title { display: inline-flex; gap: 8px; align-items: center; font-size: 15px; font-weight: 600; }
.grade-history { min-height: 80px; }
.grade-exam { padding: 14px; margin-bottom: 14px; border: 1px solid var(--el-border-color-lighter); border-radius: 12px; background: var(--el-fill-color-blank); }
.grade-exam-heading { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; margin-bottom: 10px; }
.grade-exam-heading > div { min-width: 0; }
.grade-exam-heading h5 { margin: 0 0 4px; font-size: 14px; overflow-wrap: anywhere; }
.grade-exam-heading time, .grade-exam-remark, .grade-subject-note { color: var(--el-text-color-secondary); font-size: 12px; }
.grade-exam-heading .el-button { flex-shrink: 0; }
.grade-exam-remark { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; }
.grade-value-danger { color: var(--el-color-danger); }
.grade-value-success { color: var(--el-color-success); }
.grade-subjects { list-style: none; padding: 0; margin: 0; }
.grade-subjects li { display: grid; grid-template-columns: minmax(0,1fr) auto; gap: 6px 12px; padding: 10px 0; border-top: 1px solid var(--el-border-color-lighter); overflow-wrap: anywhere; }
.grade-pager { margin-top: 12px; justify-content: center; }
@media (max-width: 480px) { .grade-exam { padding: 10px; } .grade-exam-heading { flex-wrap: wrap; gap: 4px; } }
</style>
