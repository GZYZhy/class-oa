import assert from "node:assert/strict";
import { createServer } from "vite";
const server = await createServer({
  server: { middlewareMode: true },
  mode: "test",
});
const originalFetch = globalThis.fetch;
try {
  const { footerStats, refreshFooterStats, formatRunningHours, runningLabel } =
    await server.ssrLoadModule("/src/composables/useFooterStats.js");
  assert.equal(formatRunningHours(365 * 86400 + 2 * 3600), "已运行365天2时");
  assert.equal(formatRunningHours(-10), "已运行0天0时");
  const calls = [];
  let resolve;
  globalThis.fetch = (path, options) => {
    calls.push([path, options.method]);
    return new Promise((r) => {
      resolve = r;
    });
  };
  const first = refreshFooterStats();
  const second = refreshFooterStats();
  assert.equal(calls.length, 1);
  resolve({
    ok: true,
    json: async () => ({
      uptime_enabled: true,
      visits_enabled: true,
      started_at: 1000,
      server_time: 1000 + 26 * 3600,
      visits: 28873,
    }),
  });
  await Promise.all([first, second]);
  assert.equal(runningLabel(), "已运行1天2时");
  assert.equal(footerStats.value.visits, 28873);
  const refresh = refreshFooterStats();
  assert.deepEqual(calls, [
    ["/api/public/footer/visit", "POST"],
    ["/api/public/footer", "GET"],
  ]);
  resolve({
    ok: true,
    json: async () => ({
      uptime_enabled: false,
      visits_enabled: false,
      started_at: null,
      server_time: 1000,
      visits: null,
    }),
  });
  await refresh;
  assert.equal(runningLabel(), "");
  assert.equal(footerStats.value.visits, null);
  globalThis.fetch = async () => {
    throw new Error("离线");
  };
  await refreshFooterStats();
  assert.equal(footerStats.value.visits, null);
  console.log(
    "页脚检查通过：小时边界、并发合并、每文档只记一次打开、开关与断网降级",
  );
} finally {
  globalThis.fetch = originalFetch;
  await server.close();
}
