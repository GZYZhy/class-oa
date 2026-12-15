<template>
  <el-avatar :key="src" :size="34" :src="src" class="user-avatar" @error="fallback">
    {{ initial }}
  </el-avatar>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
const props = defineProps({ info: { type: Object, required: true } })
const emit = defineEmits(['invalid'])
const qqFailed = ref(false)
const src = computed(() => (!qqFailed.value && props.info.qq_avatar) || props.info.avatar || '')
const initial = computed(() => (props.info.name || '?').slice(0, 1))
watch(() => [props.info.student_no, props.info.qq_avatar, props.info.avatar], () => { qqFailed.value = false })
function fallback() {
  // 先按原逻辑从 QQ 头像回退到档案照片；照片也加载失败时，很可能是同浏览器
  // 多标签/切换账号后页面信息还是旧账号、而 Cookie 已是新账号（接口按 u 校验会 404）。
  // 通知外层重新同步一次登录信息，避免一直显示旧账号或错人。
  if (!qqFailed.value && props.info.qq_avatar) {
    qqFailed.value = true
  } else {
    emit('invalid')
  }
  return true
}
</script>
