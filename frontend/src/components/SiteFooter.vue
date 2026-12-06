<!-- 主站、帮助和分享页共用版权与页脚统计。 -->
<template>
  <footer class="site-footer">
    <div><span v-html="COPYRIGHT_HTML"></span></div>
    <div v-if="uptime || showVisits" class="footer-stats">
      <span
        v-if="uptime"
        title="从管理员指定的启用日期起计算，北京时间，精确到小时"
        >{{ uptime }}</span
      >
      <span v-if="uptime && showVisits" aria-hidden="true">·</span>
      <span
        v-if="showVisits"
        title="近31天的页面打开与业务接口请求次数，按小时汇总；不是独立访客数"
        >本月访问{{ footerStats.visits }}次</span
      >
    </div>
  </footer>
</template>

<script setup>
import { computed, onMounted, onBeforeUnmount, ref } from "vue";
import { COPYRIGHT_HTML } from "@/utils/site";
import {
  footerStats,
  refreshFooterStats,
  runningLabel,
} from "@/composables/useFooterStats";

const tick = ref(performance.now());
const uptime = computed(() => runningLabel(tick.value));
const showVisits = computed(
  () =>
    footerStats.value?.visits_enabled &&
    Number.isSafeInteger(footerStats.value.visits),
);
let timer;
function refresh() {
  if (document.hidden) return;
  tick.value = performance.now();
  refreshFooterStats();
}
onMounted(() => {
  refresh();
  timer = setInterval(refresh, 60000);
  document.addEventListener("visibilitychange", refresh);
  window.addEventListener("site-footer-settings-changed", refresh);
});
onBeforeUnmount(() => {
  clearInterval(timer);
  document.removeEventListener("visibilitychange", refresh);
  window.removeEventListener("site-footer-settings-changed", refresh);
});
</script>

<style scoped>
.site-footer {
  height: auto;
  padding: 10px 12px;
  text-align: center;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
  background: transparent;
  border-top: 1px solid var(--app-outline);
  flex-shrink: 0;
  overflow-wrap: anywhere;
}
.footer-stats {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  align-items: center;
  gap: 2px 7px;
  margin-top: 4px;
  font-variant-numeric: tabular-nums;
}
.footer-stats > span {
  white-space: nowrap;
}
</style>
