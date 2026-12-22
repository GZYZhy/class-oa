<template>
  <button
    type="button"
    class="refresh-ticker"
    :class="{ busy: busy || disabled }"
    :disabled="busy || disabled"
    :title="busy ? '正在刷新' : disabled ? '当前操作中，暂不能刷新' : `${left} 秒后自动刷新，点击立即刷新`"
    aria-label="立即刷新"
    @click="refresh"
  >
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <circle class="track" cx="12" cy="12" r="9.5" />
      <circle
        class="bar"
        cx="12"
        cy="12"
        r="9.5"
        :stroke-dasharray="circumference"
        :stroke-dashoffset="(circumference * (5 - left)) / 4"
      /></svg
    ><span>{{ busy ? '·' : left }}</span>
  </button>
</template>
<script setup>
import { onMounted, onBeforeUnmount, ref, watch } from 'vue'
const props = defineProps({ busy: Boolean, paused: Boolean, disabled: Boolean })
const emit = defineEmits(['refresh'])
const circumference = 2 * Math.PI * 9.5,
  left = ref(5)
let timer
function refresh() {
  if (props.busy || props.disabled) return
  left.value = 5
  emit('refresh')
}
watch(
  () => [props.busy, props.disabled],
  ([busy, disabled]) => {
    if (!busy && !disabled) left.value = 5
  },
)
onMounted(() => {
  timer = setInterval(() => {
    if (document.hidden || props.paused || props.busy || props.disabled) {
      left.value = 5
      return
    }
    if (--left.value <= 0) refresh()
  }, 1000)
})
onBeforeUnmount(() => clearInterval(timer))
</script>
<style scoped>
.refresh-ticker {
  position: relative;
  width: 30px;
  height: 30px;
  flex: 0 0 30px;
  border: 0;
  background: transparent;
  padding: 0;
  cursor: pointer;
  color: var(--el-color-success);
}
.refresh-ticker svg {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  transform: rotate(-90deg);
  fill: none;
  stroke-width: 1.8;
}
.track {
  stroke: var(--el-border-color-light);
}
.bar {
  stroke: currentColor;
  transition: stroke-dashoffset 0.8s linear;
}
.refresh-ticker span {
  position: relative;
  display: grid;
  place-items: center;
  height: 100%;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.refresh-ticker:focus-visible {
  outline: 2px solid var(--el-color-primary);
  border-radius: 50%;
}
.busy {
  opacity: 0.55;
  cursor: wait;
}
@media (prefers-reduced-motion: reduce) {
  .bar {
    transition: none;
  }
}
</style>
