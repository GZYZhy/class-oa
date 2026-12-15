<template>
  <section class="scan-preparation" role="status" aria-live="polite" aria-label="正在准备扫描">
    <strong>正在准备扫描</strong>
    <p>首次使用需下载扫描资源，请稍作等待。</p>
    <div class="preparation-stage"><span>{{ label }}</span><span v-if="preparation.total">{{ percent }}%</span></div>
    <el-progress :percentage="percent" :show-text="false" :indeterminate="!preparation.total" :stroke-width="5" />
    <div v-if="maySkip" class="preparation-actions">
      <span>也可以先用原图继续</span>
      <el-button size="small" @pointerdown="chooseOriginal" @click="chooseOriginal">直接上传原图</el-button>
    </div>
  </section>
</template>

<script setup>
import { computed, ref, onBeforeUnmount } from 'vue'
import { uploadOriginal } from '@/utils/documentScan'
const props = defineProps({ preparation: { type: Object, required: true } })
const id = props.preparation.id
const maySkip = ref(false)
const timer = setTimeout(() => { maySkip.value = true }, 10001)
const percent = computed(() => props.preparation.total ? Math.min(100, Math.round(props.preparation.loaded / props.preparation.total * 100)) : 0)
const label = computed(() => ({
  opencv: '下载图像引擎', wasm: '下载识别运行库', model: '下载纸张模型',
  initializing: '初始化扫描引擎', locating: '自动定位纸张'
})[props.preparation.stage] || '准备扫描')
function chooseOriginal(event) {
  if (event.type === 'pointerdown' && event.button !== 0) return
  // 在按下时锁定选择，避免按下到 click 之间资源就绪、按钮消失而丢掉用户意图。
  // 键盘激活走 click；重复事件由服务按 job id 幂等处理。
  uploadOriginal(id)
}
onBeforeUnmount(() => clearTimeout(timer))
</script>

<style scoped>
.scan-preparation { position: fixed; z-index: 4000; right: max(16px, env(safe-area-inset-right)); bottom: max(16px, env(safe-area-inset-bottom)); width: min(380px, calc(100vw - 32px)); box-sizing: border-box; padding: 18px; border: 1px solid var(--el-border-color); border-radius: 14px; background: var(--el-bg-color-overlay); box-shadow: var(--el-box-shadow-light); color: var(--el-text-color-primary); }
.scan-preparation strong { font-size: 15px; }
.scan-preparation p { margin: 8px 0 16px; color: var(--el-text-color-secondary); font-size: 13px; line-height: 1.6; }
.preparation-stage, .preparation-actions { display: flex; align-items: center; justify-content: space-between; gap: 12px; font-size: 13px; }
.preparation-stage { margin-bottom: 8px; }
.preparation-actions { margin-top: 14px; color: var(--el-text-color-secondary); }
</style>
