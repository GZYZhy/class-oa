<script setup>
/**
 * 审核页八个 tab 共用的搜索栏：提交人（姓名/学号）+ 提交日期
 *
 * 只负责收字和发 `search` 事件，拉哪个列表由调用方决定（各 tab 的接口和分页不同）。
 * 日期范围给的是 YYYY-MM-DD，后端按自然日算、含首尾两天。
 */
import { computed } from 'vue'

const props = defineProps({
  keyword: { type: String, default: '' },
  range: { type: Array, default: null },
  // 搜什么。各 tab 能搜的列不一样（请假还能搜批号与代提交人），
  // 默认那句只写最常见的「提交人姓名或学号」，谁要多说就自己传
  placeholder: { type: String, default: '提交人姓名或学号' }
})
const emit = defineEmits(['update:keyword', 'update:range', 'search'])

// el-input / el-date-picker 要可写的 v-model，这里转成对外的 update 事件
const keywordValue = computed({
  get: () => props.keyword,
  set: (value) => emit('update:keyword', value)
})
const rangeValue = computed({
  get: () => props.range,
  set: (value) => emit('update:range', value)
})

function reset() {
  emit('update:keyword', '')
  emit('update:range', null)
  emit('search')
}
</script>

<template>
  <div class="review-search">
    <el-input
      v-model="keywordValue"
      :placeholder="placeholder"
      :aria-label="placeholder"
      clearable
      style="width: 170px"
      @keyup.enter="emit('search')"
      @clear="emit('search')"
    />
    <el-date-picker
      v-model="rangeValue"
      type="daterange"
      range-separator="至"
      start-placeholder="提交开始"
      end-placeholder="提交结束"
      value-format="YYYY-MM-DD"
      style="width: 240px"
      @change="emit('search')"
    />
    <!-- 两个按钮包在一起：窄屏换行时「查询」留在上一行、「重置」掉到下一行，
         会被当成两个不相干的按钮 -->
    <span class="review-search-actions">
      <el-button type="primary" @click="emit('search')">查询</el-button>
      <el-button @click="reset">重置</el-button>
    </span>
  </div>
</template>

<style scoped>
@media (max-width: 768px) {
  .review-search { width: 100%; }
  .review-search > .el-input { flex: 1 1 150px; }
  .review-search > :deep(.el-date-editor) { max-width: 100%; flex: 1 1 240px; }
}
.review-search {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.review-search-actions {
  display: inline-flex;
  gap: 8px;
}

/* 手机上别让 170px / 240px 的固定宽度各占一行、右边空一大片：
   关键词和按钮凑成第一行，日期范围独占第二行并撑满 */
@media (max-width: 768px) {
  .review-search {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: center;
  }

  .review-search :deep(.el-input) {
    width: 100% !important;
    grid-area: 1 / 1;
  }

  .review-search-actions {
    grid-area: 1 / 2;
  }

  .review-search :deep(.el-date-editor) {
    width: 100% !important;
    grid-area: 2 / 1 / 3 / 3;
  }
}
</style>
