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
  // Wiki 也用缩略图链接原图，代码示例保持原样。
  body = body.replace(
    /(```[\s\S]*?```|`[^`]*`)|!\[([^\]]*)\]\(media\/([^)]+)\)/g,
    (match, code, alt, name) => {
      if (code) return code;
      const src =
        "https://raw.githubusercontent.com/wiki/GZYZhy/class-oa/media/" + name;
      const label = alt.replace(
        /[&<>"]/g,
        (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '\"': "&quot;" })[c],
      );
      return `<p align="center"><a href="${src}"><img src="${src}" alt="${label}" width="520"></a><br><sub>${label} · 点击查看大图</sub></p>`;
    },
  );
  // 页面间导航统一交给 Wiki 原生页脚，正文不再重复追加横线。
  body = body.trimEnd().replace(/\n---\s*$/, "") + "\n";
  writeFileSync(dest + `/${item.id}.md`, body);
}
for (const name of readdirSync("frontend/public/help-media"))
  if (/\.(webp|svg)$/.test(name))
    copyFileSync("frontend/public/help-media/" + name, dest + "/media/" + name);
writeFileSync(dest + "/Home.md", home);
writeFileSync(dest + "/_Sidebar.md", sidebar);
writeFileSync(
  dest + "/_Footer.md",
  `<p align="center">
<strong>班级信息管理系统 · 文档中心</strong><br>
<a href="https://github.com/GZYZhy/class-oa/wiki">帮助目录</a> ·
<a href="https://github.com/GZYZhy/class-oa/wiki/faq">常见问题</a> ·
<a href="https://github.com/GZYZhy/class-oa/wiki/api">API 参考</a> ·
<a href="https://github.com/GZYZhy/class-oa/wiki/deployment">部署运维</a> ·
<a href="https://github.com/GZYZhy/class-oa">项目主页</a><br>
<sub>与系统内置帮助共用文档源 · 图片和业务数据为虚构演示</sub>
</p>
`,
);
console.log(`已同步 ${catalog.length} 个主题到 ${dest}`);
