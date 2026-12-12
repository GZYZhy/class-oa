<!--
  登录页的说明弹窗（忘记密码 / IP 封禁）

  内容分两段：
  - lead：系统固定说明。这段由调用方写死 —— 它是系统行为（不支持自助找回、
    重置后密码规则、封禁多久解封），不能让管理员改错一个字。
  - markdown：管理员在后台补的「找谁、怎么联系」，没有就不显示这一块。
-->
<template>
  <el-dialog
    :model-value="modelValue"
    :title="title"
    width="min(520px, calc(100% - 32px))"
    append-to-body
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <p class="help-lead">{{ lead }}</p>
    <!-- 管理员写的 Markdown，renderMarkdown 里已经过 DOMPurify -->
    <div v-if="markdownHtml" class="markdown-body help-extra" v-html="markdownHtml"></div>
    <template #footer>
      <el-button type="primary" @click="emit('update:modelValue', false)">知道了</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed } from 'vue'
import { renderMarkdown } from '@/utils/markdown'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  title: { type: String, default: '说明' },
  /** 系统固定说明，纯文本 */
  lead: { type: String, default: '' },
  /** 管理员补充，Markdown；空串则不显示这一块 */
  markdown: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue'])

const markdownHtml = computed(() =>
  props.markdown.trim() ? renderMarkdown(props.markdown) : ''
)
</script>

<style scoped>
.help-lead {
  margin: 0 0 12px;
  line-height: 1.7;
  color: var(--el-text-color-regular);
}

/* 固定说明与补充之间留一道分隔，免得两段话连成一坨看不出是两处来源 */
.help-extra {
  padding-top: 12px;
  border-top: 1px solid var(--el-border-color-lighter);
}
</style>
