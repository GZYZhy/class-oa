<template>
  <button
    class="help-entry"
    type="button"
    aria-label="打开当前页面的帮助（新标签页）"
    @click="open"
  >
    帮助<span aria-hidden="true"> ↗</span>
  </button>
</template>
<script setup>
import { useRoute } from "vue-router";
import { helpTopic, selectedTabs } from "@/help/context";
const route = useRoute();
function open() {
  const tabs = selectedTabs();
  const query = new URLSearchParams({
    from: route.fullPath,
    tabs: JSON.stringify(tabs),
  });
  // 同源帮助保留 opener，只用于返回未关闭的原页面；外链统一使用 noopener。
  window.open(`/#/help/${helpTopic(route.path, tabs)}?${query}`, "_blank");
}
</script>
<style scoped>
.help-entry {
  flex-shrink: 0;
  border: 1px solid var(--el-border-color);
  border-radius: 20px;
  padding: 7px 12px;
  background: var(--el-bg-color);
  color: var(--el-color-primary);
  font: inherit;
  cursor: pointer;
  white-space: nowrap;
}
.help-entry:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 3px;
}
</style>
