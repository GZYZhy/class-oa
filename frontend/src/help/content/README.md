# 帮助文档维护

本目录下每篇 Markdown 是唯一正文源，上一级的 `catalog.json` 定义菜单、Tab、帮助页 ID 与业务路由。系统内置站与 GitHub Wiki 均使用这组文件。

- 修改正文：编辑对应 Markdown。`npm run dev`、`npm run build` 自动重建搜索索引；正文按主题拆包加载。
- 修改目录或 Tab：编辑 `catalog.json`，`tabs` 填界面上完整的 Tab 文本，支持多级 Tab。匹配最深的已选 Tab。
- 图片：在 `frontend/public/help-media/` 保存适当压缩的 WebP，正文写 `media/文件名.webp`。图片直接放在对应步骤附近，使用浏览器原生懒加载；缩略图限制占用，点图使用主站同款照片查看器放大、旋转与切换，失败时可单独重试。
- API：运行 `scripts/gen_api_docs.py` 更新 `content/api.md`、`content/api-*.md`、自动目录条目和搜索索引，不再生成另一份 API 文档。
- Wiki：`node scripts/export_wiki.mjs <Wiki检出目录>` 从正文与目录生成页面、侧栏与统一 `_Footer.md` 页脚，复制相同图片。主分支更新后 Wiki 工作流自动同步，不能直接在 Wiki 改正文，否则下一次同步会覆盖。
- Wiki 首次使用需在 GitHub 创建首页。工作流使用仓库 token；若 GitHub 不允许该 token 写 Wiki，配置仅用于本仓库 Wiki 的 `WIKI_TOKEN`，不要把凭据写进代码。
- 项目已删除旧文档目录。`api.md` 与自动生成的 `api-*.md` 维护 API 参考，`deployment.md` 维护部署运维说明；PDF 软著手册保留独立的历史排版材料。

## 重新拍摄全站截图

仓库的 `scripts/screenshots/` 保存当前全部 120 张界面截图的拍摄清单、演示数据与操作脚本。从项目根运行 `python3 scripts/screenshots/run.py --apply`，会在隔离环境中重新构建、准备虚构数据、逐页拍摄并压缩更新图片；不连接真实数据库，也不自动提交或推送。所需浏览器、依赖、定向重拍和检查方法见该目录README。

重拍后先查看图片，确认页面和Tab正确、PDF已渲染、没有加载或错误提示，再导出Wiki。首页、README、帮助正文和Wiki共用这些文件，替换同名图片即可同步更新各处展示。SVG架构图与部署流程图单独维护。

## 返回与公开访问

顶栏帮助按钮按当前可见 Tab 打开新标签页，原页保留。帮助站返回时优先聚焦仍打开的原页；原页已关闭时回到经过校验的站内路径，并恢复 Tab。直接访问帮助首页不请求账号或业务接口。

## 验证

前端构建检查所有 Markdown 导入；浏览器核对无登录访问、菜单/Tab 映射、搜索聚合、高亮、图片直接展示、滚动懒加载与失败重试、深浅色、手机宽度与返回入口。后端全量仅在 CI 四分片执行，不在本地运行。

帮助站复用站点品牌配置、SiteFooter 与全局卡片样式，校徽背景沿用 app-emblem。主题使用全站 useTheme 单例与 cookie；跨标签页通过 BroadcastChannel 同步，不支持时在重新聚焦后读取偏好。

## 新功能上线时怎样更新

两个仓库并列放置：`Program/class-oa` 是程序与详细文档源，`Program/class-oa.wiki` 是 Wiki 生成结果。

1. 每篇只写当前菜单 / Tab 的操作，不复制整段其他模块说明；使用有含义的二级标题，不保留旧手册编号或统一的「界面对照」图片章节。图片放在对应步骤附近，跨模块说明用帮助页链接。
2. 在本目录找到对应主题，和功能一起更新步骤、字段、权限、状态、异常处理及截图。新增办件应有独立主题，区分本人申请、记录和审批端办理。
3. 新增帮助页时创建 Markdown，并在 `catalog.json` 添加唯一 `id`、中文标题、菜单分组、业务 `route` 与完整 `tabs` 标签数组。已有 Tab 改名时也要同步这里；正文文件名必须与 `id` 相同。
4. 截图放入 `frontend/public/help-media/`，使用虚构数据。Markdown 写 `![图片说明](media/文件名.webp)`。
5. 在 `frontend/` 运行 `node tests/help.mjs` 检查主题、图片与已有 Tab 映射，再运行 `npm run build` 生成最新搜索索引并检查构建。在浏览器实际点到新 Tab，验证帮助按钮和返回入口；新映射应补充到帮助测试中。开发中修改正文后，重启 `npm run dev` 可更新搜索索引。
6. 将代码、正文、目录、截图及生成的搜索索引一起提交到主仓库，使用如 `feat：新增……并完善帮助文档` 的标题。推送 `main` 后，Wiki 同步工作流读取同一组源文件更新 Wiki。系统内帮助随前端发布生效，因此还需正常构建、发布前端；只推送文档不会让已部署容器自动更新。
7. 到 Actions 确认「同步帮助文档到 Wiki」成功。如果提示无 Wiki 写权限，由仓库维护者配置本仓库专用 `WIKI_TOKEN` 后重跑。首次同步成功前，也可按下方手动导出。

手动导出时，从 `class-oa/` 执行：

```bash
# 确保 Wiki 工作区没有未提交修改；先拉取远端，避免覆盖网页或 CI 的更新。
git -C ../class-oa.wiki pull --ff-only
node scripts/export_wiki.mjs ../class-oa.wiki
git -C ../class-oa.wiki diff --stat
git -C ../class-oa.wiki add .
git -C ../class-oa.wiki commit -m 'docs：同步详细帮助文档'
git -C ../class-oa.wiki push origin master
```

有内容差异时才需要提交。Wiki 自动同步正常后，日常只修改和推送主仓库；本地 Wiki 需要查看或手动发布时再 `pull --ff-only`。不要同时在 GitHub Wiki 网页和源文件中维护两套正文。

## 目录与生成物

| 位置（相对项目根） | 用途 | 修改方式 |
|---|---|---|
| `frontend/src/help/content/*.md` | 用户帮助、API 参考、部署运维与本维护流程 | 这是正文唯一源目录 |
| `frontend/src/help/catalog.json` | Wiki 和帮助站的目录，以及菜单 / Tab 深跳映射 | 新增页面、Tab 或改名时同步修改 |
| `frontend/public/help-media/` | 两处共用的截图与架构图 | 添加虚构数据截图，优先使用压缩后的 WebP |
| `frontend/src/help/generated/search.json` | 帮助站全文检索索引 | 构建脚本生成，不手工修改 |
| `../class-oa.wiki/` | Wiki 检出目录 | 从源文档导出，不在这里维护另一套正文 |

API 改动时，从项目根运行 `python3 scripts/gen_api_docs.py`，随后检查生成的 `api.md` 和分模块 `api-*.md`（标有 `generated: api` 的目录项由生成器维护，不要手工修改或重排）。部署方式、环境变量、升级或备份操作有变化时，直接修订 `deployment.md`。两篇文档同样会进入内置帮助的目录与全文搜索，也会同步到 Wiki。

推荐的一次更新顺序：

```bash
# 以下在 class-oa 根目录执行
# 先完成代码与本目录正文、图片、目录的同步修改
python3 scripts/gen_api_docs.py   # 仅在 API 改动时运行
(cd frontend && node tests/help.mjs && npm run build)
git diff --check
git status --short
# 审阅实际差异后，选择本次文件提交；提交信息只写带前缀的标题
```

完整后端回归在 CI 四分片运行。本地只做改动相关的检查，避免每次修改文档都运行全量后端测试。Wiki 工作流成功只表示在线文档更新，内置帮助还需要随前端正常发布。

### 扫描功能验证

修改扫描交互后运行 `npm --prefix frontend run test:scanner`，覆盖真实引擎、资源校验、准备阶段竞态、旋转与手机布局。升级依赖时同步修改精确版本、`frontend/scripts/scan-assets.mjs` 版本表及 CSP 路径，再生成资源清单、构建并运行专项验证。帮助截图使用测试中的虚构材料更新。
