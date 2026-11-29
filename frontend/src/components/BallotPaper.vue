<template>
  <div class="bp-paper">
    <div class="bp-head">
      <div v-if="ballot.org_name" class="bp-org">{{ ballot.org_name }}</div>
      <h3 class="bp-title">{{ ballot.ballot_title || poll?.title }}</h3>
      <div v-if="ballot.subtitle" class="bp-subtitle">{{ ballot.subtitle }}</div>
      <!-- 记名的选票才印；不记名时后端不下发 submission，这里连一行都不出现 -->
      <div v-if="voterName" class="bp-voter">投票人姓名：{{ voterName }}</div>
    </div>

    <div class="bp-scroll">
      <table v-for="(block, blockIndex) in candidateBlocks" :key="blockIndex" class="bp-table">
        <tbody>
          <tr>
            <th class="bp-label">候选人</th>
            <th v-for="candidate in block.candidates" :key="candidate.id">
              {{ candidate.name }}
            </th>
          </tr>
          <tr class="bp-symbol-row">
            <th class="bp-label">符号</th>
            <td v-for="candidate in block.candidates" :key="candidate.id">
              <el-radio-group
                v-if="!readonly"
                v-model="marks[String(candidate.id)]"
                size="small"
                class="bp-symbols"
                @change="handleMarkChange(candidate)"
              >
                <el-radio-button value="agree" title="同意">○</el-radio-button>
                <el-radio-button value="disagree" title="不同意">×</el-radio-button>
                <el-radio-button value="abstain" title="弃权">空</el-radio-button>
              </el-radio-group>
              <strong v-else class="bp-mark">{{ symbol(marks[String(candidate.id)]) }}</strong>
            </td>
          </tr>
          <tr v-if="block.slots.length" class="bp-writein-label">
            <th class="bp-label">另选他人</th>
            <td v-for="(slot, slotIndex) in block.slots" :key="`name-${slot.order}`">
              <el-input
                v-model="slot.name"
                :disabled="readonly || !writeinAllowed(block.candidates[slotIndex])"
                maxlength="50"
                :placeholder="writeinAllowed(block.candidates[slotIndex])
                  ? '姓名(非必填)'
                  : '须上方为×'"
              />
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="ballot.instructions" class="bp-instructions">
      <div class="bp-instructions-title">选票填写说明：</div>
      <p v-for="(line, index) in instructions" :key="index">{{ line }}</p>
    </div>

    <div class="bp-date">{{ endDateText }}</div>

    <div v-if="!readonly && showFooter" class="bp-footer">
      <el-button @click="$emit('close')">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="handleSubmit">提交选票</el-button>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

const props = defineProps({
  poll: { type: Object, default: null },
  submission: { type: Object, default: null },
  readonly: { type: Boolean, default: false },
  showFooter: { type: Boolean, default: true },
  submitting: { type: Boolean, default: false }
})
const emit = defineEmits(['submit', 'close'])

const ballot = computed(() => props.poll?.ballot || {})
/** 票面右上角的投票人姓名：记名票的 submission 自带 student_name
 * （分享页是本人，管理页是选中的那个人），不记名时压根没有 submission，
 * 这里自然为空，一行都不出现 —— 不靠父组件费心传 */
const voterName = computed(() =>
  props.poll?.anonymous ? '' : props.submission?.student_name || ''
)
const candidates = computed(() => ballot.value.candidates || [])
const instructions = computed(() =>
  String(ballot.value.instructions || '').split('\n').map((line) => line.trim()).filter(Boolean)
)
const writeinSlots = reactive([])
const marks = reactive({})
/** 一行最多 5 名候选人，多了另起一张表，保证每格的符号按钮不折行 */
const MAX_COLUMNS_PER_BLOCK = 5
const columnsPerBlock = computed(() =>
  Math.max(1, Math.min(MAX_COLUMNS_PER_BLOCK, candidates.value.length))
)

/** 候选人多时均衡分块，每块重复三行（候选人/符号/另选）
 *
 * 每块表格都是 width:100%，所以最后一块不满 4 人时单元格自动变宽、整行居中，
 * 不会挤在左边留一条空列。
 */
const candidateBlocks = computed(() => {
  const total = candidates.value.length
  if (!total) return []
  const maxCols = columnsPerBlock.value
  const blockCount = Math.ceil(total / maxCols)
  const base = Math.floor(total / blockCount)
  const extra = total % blockCount
  const sizes = [
    ...Array.from({ length: extra }, () => base + 1),
    ...Array.from({ length: blockCount - extra }, () => base)
  ]
  let start = 0
  return sizes.map((size) => {
    const block = {
      candidates: candidates.value.slice(start, start + size),
      slots: writeinSlots.slice(start, start + size)
    }
    start += size
    return block
  })
})

const endDateText = computed(() => {
  const value = props.poll?.end_at
  if (!value) return '　　年　　月　　日'
  const date = new Date(value)
  return `${date.getFullYear()}年${date.getMonth() + 1}月${date.getDate()}日`
})

function reset() {
  Object.keys(marks).forEach((key) => delete marks[key])
  candidates.value.forEach((candidate) => {
    marks[String(candidate.id)] = 'abstain'
  })
  writeinSlots.splice(0, writeinSlots.length)
  // 另选栏固定等于候选人数，和纸质示例一致；不再单独选符号
  for (let order = 1; order <= candidates.value.length; order += 1) {
    writeinSlots.push({ order, name: '' })
  }

  const submitted = props.submission
  if (submitted) {
    ;(submitted.marks || []).forEach((mark) => {
      if (mark.candidate_id) {
        marks[String(mark.candidate_id)] = mark.mark
      } else if (mark.writein_order) {
        const slot = writeinSlots.find((row) => row.order === mark.writein_order)
        if (slot) slot.name = mark.candidate_name || ''
      }
    })
  }
}

watch(() => [props.poll, props.submission], reset, { immediate: true })

function symbol(mark) {
  return { agree: '○', disagree: '×', abstain: '' }[mark] || ''
}

function writeinAllowed(candidate) {
  return !!candidate && marks[String(candidate.id)] === 'disagree'
}

function effectiveWriteins() {
  return writeinSlots.filter((slot) => {
    const index = slot.order - 1
    return writeinAllowed(candidates.value[index]) && slot.name.trim()
  })
}

function agreeCount() {
  return candidates.value.filter((c) => marks[String(c.id)] === 'agree').length +
    effectiveWriteins().length
}

async function validateOvervote() {
  const limit = ballot.value.max_winners || 1
  if (agreeCount() > limit && !props.readonly) {
    ElMessage.warning(`同意人数已超过应选人数 ${limit}，提交后会记为无效票`)
  }
}

function handleMarkChange(candidate) {
  const index = candidates.value.findIndex((item) => item.id === candidate.id)
  if (index >= 0 && !writeinAllowed(candidate)) {
    const slot = writeinSlots[index]
    if (slot) slot.name = ''
  }
  validateOvervote()
}

async function handleSubmit() {
  const invalidWritein = writeinSlots.find(
    (slot) => slot.name.trim() && !writeinAllowed(candidates.value[slot.order - 1])
  )
  if (invalidWritein) {
    return ElMessage.warning('只有上方候选人为不同意时，才能填写另选他人')
  }
  const count = agreeCount()
  const limit = ballot.value.max_winners || 1
  if (!count) {
    try {
      await ElMessageBox.confirm('这张选票没有同意任何人，确定提交吗？', '提交确认', {
        type: 'warning', confirmButtonText: '仍然提交', cancelButtonText: '再想想'
      })
    } catch {
      return
    }
  } else if (count > limit) {
    try {
      await ElMessageBox.confirm(
        `同意 ${count} 人，超过应选 ${limit} 人，提交后会记为无效票。确定提交吗？`,
        '选票无效提示',
        { type: 'warning', confirmButtonText: '仍然提交', cancelButtonText: '返回修改' }
      )
    } catch {
      return
    }
  }

  emit('submit', {
    marks: [
      ...candidates.value.map((candidate) => ({
        candidate_id: candidate.id,
        mark: marks[String(candidate.id)] || 'abstain'
      })),
      ...effectiveWriteins().map((slot) => ({
        candidate_id: null,
        candidate_name: slot.name.trim(),
        writein_order: slot.order
      }))
    ]
  })
}
</script>

<style scoped>
.bp-paper {
  color: var(--el-text-color-primary);
}
.bp-head {
  text-align: center;
  margin-bottom: 14px;
}
.bp-org {
  font-size: 15px;
  font-weight: 600;
  line-height: 1.7;
}
.bp-title {
  margin: 2px 0;
  font-size: 22px;
  line-height: 1.6;
}
.bp-subtitle {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.bp-voter {
  margin-top: 6px;
  font-size: 13px;
  font-weight: 600;
}
.bp-scroll {
  /* 滚动只是兜底：默认 100% 缩放下表格要整张看得见，不出现滚动条。
     浏览器放大（Ctrl+ +）、平板竖屏、半屏分屏确实会比表格还窄时，才从这里横向滚，
     绝不裁掉后半张选票。max-width 兜住父容器，不让表格把弹窗顶宽 */
  overflow: auto;
  max-width: 100%;
  min-width: 0;
  -webkit-overflow-scrolling: touch;
  /* 滚到表格尽头别把外面的页面带着一起滚 */
  overscroll-behavior: contain;
}
.bp-table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  /* 下限只按「○/×/空 三个按钮横着排不折行」算，不按好看算：
     72px 标签列 + 5 列 × 99px，每列刚好容下三个按钮（约 87px）+ 单元格内边距。
     最窄的默认场景是分享页卡片（640 − 28×2 = 584px），570 < 584，
     所以电脑、平板竖屏、手机上打开都是铺满不滚动；再窄才交给上面的滚动兜底 */
  min-width: 570px;
}
.bp-table + .bp-table {
  margin-top: 8px;
}
.bp-table th,
.bp-table td {
  border: 1px solid var(--el-border-color);
  padding: 6px 4px;
  text-align: center;
  font-size: 13px;
  word-break: break-all;
}
.bp-label {
  width: 72px;
  background: var(--el-fill-color-light);
  font-weight: 500;
}
.bp-symbol-row td {
  height: 58px;
}
.bp-symbols {
  display: inline-flex;
  flex-wrap: nowrap;
}
.bp-symbols :deep(.el-radio-button__inner) {
  padding: 5px 9px;
  white-space: nowrap;
}
.bp-mark {
  font-size: 22px;
  font-weight: 500;
}
.bp-instructions {
  margin-top: 14px;
  font-size: 12px;
  line-height: 1.8;
}
.bp-instructions-title {
  font-weight: 600;
}
.bp-instructions p {
  margin: 2px 0;
  text-indent: 2em;
}
.bp-date {
  margin-top: 20px;
  text-align: right;
}
.bp-date-input {
  width: 180px;
}
.bp-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 18px;
}
</style>
