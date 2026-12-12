<template>
  <!-- 顶栏右端的帮助入口。外圈是按钮自己的圆（.header-circle），
       钮里面**只有一根问号** —— 问号不再自带一个圆圈，否则就是「圈里套圈」。
       提示走 el-tooltip 而不是原生 title：主题切换钮用的是前者（浅色气泡），
       两者并排出现时，一个浅色一个深色会像出自两个系统 -->
  <el-tooltip content="帮助" placement="bottom" :show-after="200">
    <button
      class="help-entry header-circle"
      type="button"
      aria-label="打开当前页面的帮助（新标签页）"
      @click="open"
    >
      <!-- 自绘而不是 QuestionFilled：Element Plus 只有「带圈的实心问号」，
           套在这个圆钮里就成了双层描边。这里只要一笔问号 -->
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-hidden="true"
      >
        <path d="M8.3 8a4.3 4.3 0 0 1 8.4 1.1c0 2.4-3.8 3.2-3.8 5.9" />
        <circle cx="12.9" cy="18.6" r="1.1" fill="currentColor" stroke="none" />
      </svg>
    </button>
  </el-tooltip>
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
/* 尺寸、圆形、边框、悬停都来自 main.css 的 .header-circle，和登录药丸同一套 */
.help-entry {
  flex-shrink: 0;
}
</style>
