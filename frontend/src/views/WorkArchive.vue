<template>
  <section class="archive-page" v-loading="preparing">
    <p v-if="error" class="archive-error" role="alert">{{ error }}</p>
    <iframe
      v-else-if="ready"
      src="/work-files/"
      title="班级云盘"
      class="archive-frame"
      allow="clipboard-read; clipboard-write"
    />
  </section>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import request, { errText } from '@/utils/request'

const preparing = ref(false)
const ready = ref(false)
const error = ref('')

async function prepare() {
  preparing.value = true
  error.value = ''
  try {
    await request({ url: '/work-archive/prepare', method: 'post' })
    ready.value = true
  } catch (e) {
    error.value = errText(e, '班级云盘暂时不可用')
  } finally {
    preparing.value = false
  }
}

onMounted(prepare)
</script>

<style scoped>
.archive-page {
  height: calc(100% + 48px);
  min-height: calc(100dvh - var(--header-h) - 64px);
  margin: -24px -28px;
  background: var(--el-bg-color);
}
.archive-frame {
  display: block;
  width: 100%;
  height: 100%;
  border: 0;
}
.archive-error {
  margin: 0;
  padding: 32px;
  color: var(--el-color-danger);
  text-align: center;
}
@media (max-width: 768px) {
  .archive-page {
    height: calc(100% + 28px);
    min-height: calc(100dvh - var(--header-h) - 48px);
    margin: -14px -12px;
  }
}
@media (min-width: 769px) and (max-width: 1100px) {
  .archive-page {
    height: calc(100% + 40px);
    margin: -20px -18px;
  }
}
</style>
