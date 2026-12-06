# 帮助文档维护

`content/` 下每篇 Markdown 是唯一正文源，`catalog.json` 定义菜单、Tab、帮助页 ID 与业务路由。系统内置站与 GitHub Wiki 均使用这组文件。

- 修改正文：编辑对应 Markdown。`npm run dev`、`npm run build` 自动重建搜索索引；正文按主题拆包加载。
- 修改目录或 Tab：编辑 `catalog.json`，`tabs` 填界面上完整的 Tab 文本，支持多级 Tab。匹配最深的已选 Tab。
- 图片：在 `frontend/public/help-media/` 保存适当压缩的 WebP，正文写 `media/文件名.webp`。帮助站默认不请求截图，展开对应图示才加载，可点图查看原图。
- API：运行 `scripts/gen_api_docs.py` 更新 `content/api.md`，不再生成另一份 API 文档。
- Wiki：`node scripts/export_wiki.mjs <Wiki检出目录>` 从正文与目录生成页面和侧栏，复制相同图片。主分支更新后 Wiki 工作流自动同步，不能直接在 Wiki 改正文，否则下一次同步会覆盖。
- Wiki 首次使用需在 GitHub 创建首页。工作流使用仓库 token；若 GitHub 不允许该 token 写 Wiki，配置仅用于本仓库 Wiki 的 `WIKI_TOKEN`，不要把凭据写进代码。
- 旧 `docs/guide.md`、`serve.md`、`api.md` 仅作为兼容入口，正文不再在这些位置修改。PDF 软著手册保留自己的历史排版材料。

## 返回与公开访问

顶栏帮助按钮按当前可见 Tab 打开新标签页，原页保留。帮助站返回时优先聚焦仍打开的原页；原页已关闭时回到经过校验的站内路径，并恢复 Tab。直接访问帮助首页不请求账号或业务接口。

## 验证

前端构建检查所有 Markdown 导入；浏览器核对无登录访问、菜单/Tab 映射、搜索聚合、高亮、图片首次展开加载、深浅色、手机宽度与返回入口。后端全量仅在 CI 四分片执行，不在本地运行。

帮助站复用站点品牌配置、SiteFooter 与全局卡片样式，校徽背景沿用 app-emblem。主题使用全站 useTheme 单例与 cookie；跨标签页通过 BroadcastChannel 同步，不支持时在重新聚焦后读取偏好。
