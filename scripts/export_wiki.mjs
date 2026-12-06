// 在已检出的 Wiki 仓库中更新帮助页；不清理不属于帮助站的其他文件。
import {
  readFileSync,
  writeFileSync,
  mkdirSync,
  copyFileSync,
  readdirSync,
} from "node:fs";
import { resolve } from "node:path";
const target = process.argv[2];
if (!target) throw new Error("用法：node scripts/export_wiki.mjs <Wiki目录>");
const dest = resolve(target),
  base = "frontend/src/help/";
mkdirSync(dest, { recursive: true });
mkdirSync(dest + "/media", { recursive: true });
const catalog = JSON.parse(readFileSync(base + "catalog.json", "utf8"));
const groups = [...new Set(catalog.map((p) => p.group))];
let home =
  "# 班级信息管理系统 · 帮助中心\n\n详细说明与系统内置帮助站共用文档源。按菜单和 Tab 查阅；图中业务均为虚构演示数据。\n\n";
let sidebar = "[帮助首页](Home)\n\n";
for (const group of groups) {
  home += `## ${group}\n\n`;
  sidebar += `**${group}**\n\n`;
  for (const item of catalog.filter((p) => p.group === group)) {
    home += `- [${item.title}](${item.id})\n`;
    sidebar += `- [${item.title}](${item.id})\n`;
  }
  home += "\n";
  sidebar += "\n";
}
for (const item of catalog) {
  let body = readFileSync(base + `content/${item.id}.md`, "utf8");
  body = body.replaceAll(
    "](media/",
    "](https://raw.githubusercontent.com/wiki/GZYZhy/class-oa/media/",
  );
  body += "\n\n---\n\n[返回帮助目录](Home)\n";
  writeFileSync(dest + `/${item.id}.md`, body);
}
for (const name of readdirSync("frontend/public/help-media"))
  if (/\.(webp|svg)$/.test(name))
    copyFileSync("frontend/public/help-media/" + name, dest + "/media/" + name);
writeFileSync(dest + "/Home.md", home);
writeFileSync(dest + "/_Sidebar.md", sidebar);
console.log(`已同步 ${catalog.length} 个主题到 ${dest}`);
