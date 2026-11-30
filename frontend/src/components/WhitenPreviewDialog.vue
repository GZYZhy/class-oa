<!--
  扫描件处理前后对比

  处理是「默认帮忙做，但留了反悔的口子」——那用户就得先看见效果才能决定要不要
  反悔。并排两图，一眼就够，不做滑块那种花活（手机上调滑块体验很差）。

  多张时（证明最多 5 个附件）一起传进来，用底部上一张/下一张翻，不只看第一张。

  用法：
    <WhitenPreviewDialog v-model="previewVisible" :items="[{ origin, whitened }, ...]" />
    <WhitenPreviewDialog v-model="previewVisible" :origin="originalFile" :whitened="whitenedFile" />
-->
<template>
  <el-dialog
    v-model="visible"
    title="扫描件处理效果"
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
        <img v-if="whitenedUrl" :src="whitenedUrl" alt="处理后" />
        <div v-else class="wp-empty">这张没有处理</div>
        <figcaption>处理后</figcaption>
      </figure>
    </div>
    <!-- 多张翻页时给个名字，不然不知道正在看哪一张 -->
    <div v-if="list.length > 1" class="wp-name">{{ fileName }}</div>
    <template #footer>
      <div class="wp-footer">
        <div v-if="list.length > 1" class="wp-pager">
          <el-button size="small" :disabled="index === 0" @click="index -= 1">上一张</el-button>
          <span class="wp-count">{{ index + 1 }} / {{ list.length }}</span>
          <el-button size="small" :disabled="index >= list.length - 1" @click="index += 1">
            下一张
          </el-button>
        </div>
        <el-button @click="visible = false">关闭</el-button>
      </div>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  origin: { type: [File, Blob], default: null },
  whitened: { type: [File, Blob], default: null },
  /** 多张时用这个：[{ origin, whitened }]；单张仍可只传 origin / whitened */
  items: { type: Array, default: () => [] }
})
const emit = defineEmits(['update:modelValue'])

const visible = computed({
  get: () => props.modelValue,
  set: (value) => emit('update:modelValue', value)
})

/** 统一成列表：多张走 items，单张包成一条 */
const list = computed(() => {
  if (props.items?.length) return props.items
  if (props.origin || props.whitened) return [{ origin: props.origin, whitened: props.whitened }]
  return []
})
const index = ref(0)
const current = computed(() => list.value[index.value] || {})
const fileName = computed(() => current.value.origin?.name || current.value.whitened?.name || '')

const originUrl = ref('')
const whitenedUrl = ref('')

/** 换成新的 blob 就把旧的 URL 收掉，否则来回切几次就漏一堆 */
function setUrl(target, file) {
  if (target.value) URL.revokeObjectURL(target.value)
  target.value = file ? URL.createObjectURL(file) : ''
}

/** 关了不占着 URL，打开或翻页时按当前这张重算 */
function refresh() {
  const open = props.modelValue
  setUrl(originUrl, open ? current.value.origin : null)
  setUrl(whitenedUrl, open ? current.value.whitened : null)
}

// 每次打开都从第一张看起
watch(
  () => props.modelValue,
  (open) => {
    if (open) index.value = 0
    refresh()
  },
  { immediate: true }
)
// 翻页或换了一批图，重算两张预览图
watch(current, refresh)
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
.wp-name {
  margin-top: 10px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  text-align: center;
  word-break: break-all;
}
.wp-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.wp-pager {
  display: flex;
  align-items: center;
  gap: 8px;
}
.wp-count {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  min-width: 44px;
  text-align: center;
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
@media (max-width: 640px) {
  .wp-grid {
    grid-template-columns: 1fr;
  }
}
</style>
