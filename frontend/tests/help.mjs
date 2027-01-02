import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import { createServer } from "vite";
const server = await createServer({
  server: { middlewareMode: true },
  mode: "test",
});
try {
  const { helpTopic, safeReturn } = await server.ssrLoadModule(
    "/src/help/context.js",
  );
  assert.equal(
    helpTopic("/my-info", ["账户设置", "通知设置"]),
    "notifications",
  );
  assert.equal(
    helpTopic("/my-info", ["基本信息", "申请修改"]),
    "profile-apply",
  );
  assert.equal(helpTopic("/admin", ["天气"]), "admin-weather");
  assert.equal(helpTopic("/admin", ["个人空间下发"]), "admin-personal-push");
  assert.equal(helpTopic("/admin-ops", ["消息通知"]), "admin-notify");
  assert.equal(helpTopic("/review", ["证明开具"]), "review-certificate");
  assert.equal(helpTopic("/vote", ["收集"]), "collect");
  assert.equal(helpTopic("/certificate", ["我的申请"]), "certificate-records");
  assert.equal(helpTopic("/share/checkin/demo"), "attendance");
  assert.equal(helpTopic("/checklists"), "checklists");
  assert.equal(helpTopic("/space"), "space");
  for (const value of [
    "//evil.example",
    "https://evil.example",
    "/\\evil",
    "/help/leave",
    null,
  ])
    assert.equal(safeReturn(value), "/dashboard");
  assert.equal(
    safeReturn("/my-info?tab=account&sub=notify"),
    "/my-info?tab=account&sub=notify",
  );
  const catalog = JSON.parse(readFileSync("src/help/catalog.json", "utf8"));
  assert.equal(new Set(catalog.map((p) => p.id)).size, catalog.length);
  for (const item of catalog) {
    const body = readFileSync(`src/help/content/${item.id}.md`, "utf8");
    assert.match(body, /^# /);
    // changelog 例外：版本记录天然要用版本号做小节标题（## 4.1.0），
    // 那条「不许留旧手册编号」的规矩防的是「## 3.2 界面对照」这种手册体例
    if (
      !item.generated &&
      !["api", "deployment", "README", "changelog"].includes(item.id)
    ) {
      const sections = [...body.matchAll(/^## (.+)$/gm)].map((m) => m[1]);
      assert(sections.length >= 2, `${item.id} 缺少有效小节`);
      assert(!sections.includes("界面对照"), `${item.id} 仍把图片堆在文末`);
      assert(
        !/^#{2,3} \d+(?:\.\d+)*[. ]/m.test(body),
        `${item.id} 留有旧手册章节编号`,
      );
    }
    for (const match of body.matchAll(
      /(?<!!)\[[^\]]+\]\(([\w-]+)(?:\.md)?\)/g,
    )) {
      assert(
        catalog.some((p) => p.id === match[1]),
        `失效的帮助链接：${item.id} → ${match[1]}`,
      );
    }
    for (const match of body
      .replace(/```[\s\S]*?```/g, "")
      .replace(/`[^`]*`/g, "")
      .matchAll(/!\[[^\]]*\]\(media\/([^)]+)\)/g))
      assert(existsSync("public/help-media/" + match[1]), match[1]);
  }

  const page = (id) => readFileSync(`src/help/content/${id}.md`, "utf8");
  assert(!page("my-grades").includes("上传一份 Excel"));
  assert(!page("my-attendance").includes("点名在「考勤记录」"));
  assert(!page("my-logs").includes("账号安全**里有四件事"));
  for (const id of [
    "review-archive",
    "review-signphoto",
    "review-change",
    "review-feedback",
    "certificate-records",
    "feedback-records",
  ])
    assert(!page(id).includes("代理请假（班委及以上）"), id);
  console.log(
    `帮助检查通过：${catalog.length} 篇正文、图片、Tab 深跳与站内安全返回`,
  );
} finally {
  await server.close();
}
