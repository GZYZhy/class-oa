import catalog from "./catalog.json";

export function helpTopic(path, tabs = []) {
  if (/^\/checkin-screen\//.test(path)) return "attendance";
  const share = path.match(
    /^\/share\/(vote|collect|checkin|notice|resource)\//,
  );
  if (share)
    return {
      vote: "vote",
      collect: "collect",
      checkin: "attendance",
      notice: "notices",
      resource: "downloads",
    }[share[1]];
  const candidates = catalog.filter((p) => p.route === path);
  // 从最深层 Tab 匹配；没有 Tab 的入口使用该菜单的默认页。
  return (
    candidates
      .filter((p) => p.tabs.length && p.tabs.every((t) => tabs.includes(t)))
      .sort((a, b) => b.tabs.length - a.tabs.length)[0]?.id ||
    candidates[0]?.id ||
    "dashboard"
  );
}
export function safeReturn(value) {
  if (
    typeof value !== "string" ||
    !/^\/(?!\/)/.test(value) ||
    /[\\\r\n]/.test(value) ||
    value.startsWith("/help")
  )
    return "/dashboard";
  return value;
}
export function selectedTabs() {
  return Array.from(document.querySelectorAll("[role=tab][aria-selected=true]"))
    .filter((el) => el.getClientRects().length)
    .map((el) => el.textContent.replace(/\d+\s*$/, "").trim());
}
