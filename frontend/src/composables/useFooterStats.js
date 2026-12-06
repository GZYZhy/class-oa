import { ref } from "vue";

// 主站、帮助与分享页共用同一份状态，SPA 切换不会重复记录页面打开。
export const footerStats = ref(null);
let pending = null;
let recorded = false;
let sampledAt = 0;

export async function refreshFooterStats() {
  if (pending) return pending;
  const path = recorded ? "/api/public/footer" : "/api/public/footer/visit";
  recorded = true;
  pending = (async () => {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch(path, {
        method: path.endsWith("/visit") ? "POST" : "GET",
        credentials: "omit",
        cache: "no-store",
        signal: controller.signal,
      });
      if (!response.ok) return;
      const value = await response.json();
      if (typeof value.server_time !== "number") return;
      footerStats.value = value;
      sampledAt = performance.now();
    } catch {
      // 统计不可用不影响页面；未取得统计时隐藏，不伪造访问数字。
    } finally {
      clearTimeout(timeout);
      pending = null;
    }
  })();
  return pending;
}

export function runningLabel(now = performance.now()) {
  const value = footerStats.value;
  if (!value?.uptime_enabled || !value.started_at) return "";
  const seconds =
    value.server_time - value.started_at + Math.max(0, (now - sampledAt) / 1000);
  return formatRunningHours(seconds);
}

export function formatRunningHours(seconds) {
  const hours = Math.max(0, Math.floor(seconds / 3600));
  return `已运行${Math.floor(hours / 24)}天${hours % 24}时`;
}
