<template>
  <div class="attendance-schedule-picker">
    <div class="schedule-picker-head"><span>关联日程（选填）</span><el-date-picker v-model="day" type="date" value-format="YYYY-MM-DD" placeholder="日程日期" :clearable="false" @change="load" /></div>
    <el-select :model-value="selectedKey" filterable clearable :loading="loading" placeholder="选择这一天的日程" @change="choose" style="width: 100%;">
      <el-option v-for="event in options" :key="keyOf(event)" :value="keyOf(event)" :label="`${event.all_day ? '全天' : event.start_time.slice(11, 16)} ${event.title}（${event.target_student_nos.length}人）`" />
    </el-select>
    <div v-if="error" class="schedule-picker-note" role="alert">{{ error }} <el-button link type="primary" @click="load">重试</el-button></div>
    <div v-else-if="modelValue" class="schedule-picker-note">
      已关联 {{ modelValue.target_student_nos.length }} 人的日程场次
      <el-button v-if="alignLabel" link type="primary" :disabled="disabled || !modelValue.target_student_nos.length" @click="$emit('align', modelValue)">{{ alignLabel }}</el-button>
    </div>
  </div>
</template>
<script setup>
import { computed, onMounted, ref } from 'vue'
import { getAttendanceScheduleOptions } from '@/api/schedule'
import { errText } from '@/utils/request'
const props = defineProps({ modelValue: { type: Object, default: null }, alignLabel: { type: String, default: '' }, disabled: Boolean })
const emit = defineEmits(['update:modelValue', 'align'])
const today = new Date()
const day = ref(`${today.getFullYear()}-${String(today.getMonth()+1).padStart(2,'0')}-${String(today.getDate()).padStart(2,'0')}`)
const options = ref([]), loading = ref(false), error = ref('')
let generation = 0
const keyOf = (event) => `${event.id}:${event.instance_date}`
const selectedKey = computed(() => props.modelValue ? keyOf(props.modelValue) : '')
async function load() {
  const id = ++generation
  loading.value = true
  error.value = ''
  options.value = []
  emit('update:modelValue', null)
  try { const data = await getAttendanceScheduleOptions(day.value); if (id === generation) options.value = data }
  catch (e) { if (id === generation) error.value = errText(e, '日程读取失败') }
  finally { if (id === generation) loading.value = false }
}
function choose(key) { emit('update:modelValue', options.value.find(event => keyOf(event) === key) || null) }
onMounted(load)
</script>
<style scoped>
.attendance-schedule-picker { display: grid; gap: 8px; padding: 12px 14px; margin-bottom: 16px; border-radius: 12px; background: var(--el-fill-color-light); }
.schedule-picker-head { display: flex; gap: 10px; align-items: center; justify-content: space-between; font-size: 13px; }
.schedule-picker-head :deep(.el-date-editor) { width: 150px; flex-shrink: 0; }
.schedule-picker-note { color: var(--el-text-color-secondary); font-size: 12px; line-height: 1.6; }
@media (max-width: 380px) { .schedule-picker-head { flex-wrap: wrap; } }
</style>
