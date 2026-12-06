// Wiki 使用临时输出验证，避免改动本地 Wiki 工作区。
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { execFileSync } from "node:child_process";
const dest = mkdtempSync(join(tmpdir(), "class-oa-wiki-test-"));
try {
  execFileSync(process.execPath, ["scripts/export_wiki.mjs", dest]);
  const catalog = JSON.parse(
    readFileSync("frontend/src/help/catalog.json", "utf8"),
  );
  for (const item of catalog) {
    const body = readFileSync(join(dest, item.id + ".md"), "utf8");
    assert(!/\n---\s*$/.test(body), item.id + " 有多余的文末分割线");
    assert(
      !body.includes("[返回帮助目录](Home)"),
      item.id + " 重复追加正文页脚",
    );
  }
  const footer = readFileSync(join(dest, "_Footer.md"), "utf8");
  assert.match(footer, /文档中心/);
  assert.match(footer, /API 参考/);
  assert.match(footer, /部署运维/);
  const illustrated = readFileSync(join(dest, "inbox.md"), "utf8");
  assert.match(illustrated, /<img[^>]+width="520"/);
  assert.match(
    illustrated,
    /<a href="https:\/\/raw.githubusercontent.com\/wiki\//,
  );
  console.log(
    `Wiki 导出检查通过：${catalog.length} 篇正文、统一页脚与缩略图，无重复尾部分割线`,
  );
} finally {
  rmSync(dest, { recursive: true, force: true });
}
