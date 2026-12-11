<template>
  <el-form class="student-record-search" @submit.prevent="$emit('search')">
    <el-input :model-value="modelValue" :placeholder="placeholder" :aria-label="placeholder" clearable @update:model-value="$emit('update:modelValue', $event)" @clear="$emit('search')" />
    <el-button type="primary" @click="$emit('search')">查询</el-button>
    <el-button @click="$emit('reset')">重置</el-button>
  </el-form>
</template>
<script setup>
defineProps({ modelValue: { type: String, default: '' }, placeholder: { type: String, default: '输入关键词' } })
defineEmits(['update:modelValue', 'search', 'reset'])
</script>
<style scoped>
.student-record-search { display: flex; gap: 8px; margin: 8px 0 16px; }
.student-record-search .el-input { flex: 1; min-width: 0; }
.student-record-search .el-button + .el-button { margin-left: 0; }
</style>
