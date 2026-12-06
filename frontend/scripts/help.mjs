// 帮助站与 Wiki 使用同一组 Markdown。构建时只生成搜索索引。
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
const root = fileURLToPath(new URL("../", import.meta.url));
const catalog = JSON.parse(
  readFileSync(root + "src/help/catalog.json", "utf8"),
);
const index = catalog.map((item) => ({
  ...item,
  text: readFileSync(root + `src/help/content/${item.id}.md`, "utf8")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
    .replace(/[#*`>|]/g, ""),
}));
mkdirSync(root + "src/help/generated", { recursive: true });
writeFileSync(root + "src/help/generated/search.json", JSON.stringify(index));
