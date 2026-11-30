<!--
  提亮前后对比

  提亮是「默认帮忙做，但留了反悔的口子」——那用户就得先看见效果才能决定要不要
  反悔。并排两图，一眼就够，不做滑块那种花活（手机上调滑块体验很差）。

  用法：
    <WhitenPreviewDialog v-model="previewVisible" :origin="originalFile" :whitened="whitenedFile" />
-->
<template>
  <el-dialog
    v-model="visible"
    title="提亮效果对比"
    width="min(94vw, 720px)"
    append-to-body
  >
    <div class="wp-grid">
      <figure class="wp-item">
        <img v-if="originUrl" :src="originUrl" alt="原图" />
        <div v-else class="wp-empty">没有原图</div>
        <figcaption>原图</figcaption>
      </figure>
      <figure class="wp-item">
        <img v-if="whitenedUrl" :src="whitenedUrl" alt="提亮后" />
        <div v-else class="wp-empty">这张没有提亮</div>
        <figcaption>提亮后</figcaption>
      </figure>
    </div>
    <div class="wp-tip">
      提亮只压阴影、抹平纸色，不裁边、不旋转。看着不合适就在外面切回「原图」。
    </div>
    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  origin: { type: [File, Blob], default: null },
  whitened: { type: [File, Blob], default: null }
})
const emit = defineEmits(['update:modelValue'])

const visible = computed({
  get: () => props.modelValue,
  set: (value) => emit('update:modelValue', value)
})

const originUrl = ref('')
const whitenedUrl = ref('')

/** 换成新的 blob 就把旧的 URL 收掉，否则来回切几次就漏一堆 */
function cycle(key, file) {
  const current = key === 'origin' ? originUrl : whitenedUrl
  if (current.value) URL.revokeObjectURL(current.value)
  current.value = file ? URL.createObjectURL(file) : ''
}

watch(
  () => [props.origin, props.whitened],
  ([origin, whitened]) => {
    cycle('origin', origin)
    cycle('whitened', whitened)
  },
  { immediate: true }
)

// 弹窗关了也留着 URL 没意义，一并回收；下次打开重算
watch(visible, (open) => {
  if (!open) {
    cycle('origin', null)
    cycle('whitened', null)
  } else {
    cycle('origin', props.origin)
    cycle('whitened', props.whitened)
  }
})
</script>

<style scoped>
.wp-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.wp-item {
  margin: 0;
  text-align: center;
}
.wp-item img {
  width: 100%;
  max-height: 56vh;
  object-fit: contain;
  background: #f5f5f7;
  border-radius: 8px;
  border: 1px solid var(--el-border-color-lighter);
}
.wp-item figcaption {
  margin-top: 6px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.wp-empty {
  height: 220px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--el-text-color-placeholder);
  background: #f5f5f7;
  border-radius: 8px;
  font-size: 13px;
}
.wp-tip {
  margin-top: 12px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  line-height: 1.6;
}
@media (max-width: 640px) {
  .wp-grid {
    grid-template-columns: 1fr;
  }
}
</style>
