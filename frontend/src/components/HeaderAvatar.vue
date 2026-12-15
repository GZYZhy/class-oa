<template>
  <el-avatar :key="src" :size="34" :src="src" class="user-avatar" @error="fallback">
    {{ initial }}
  </el-avatar>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
const props = defineProps({ info: { type: Object, required: true } })
const qqFailed = ref(false)
const src = computed(() => (!qqFailed.value && props.info.qq_avatar) || props.info.avatar || '')
const initial = computed(() => (props.info.name || '?').slice(0, 1))
watch(() => [props.info.student_no, props.info.qq_avatar, props.info.avatar], () => { qqFailed.value = false })
function fallback() {
  if (!qqFailed.value && props.info.qq_avatar) qqFailed.value = true
  return true
}
</script>
