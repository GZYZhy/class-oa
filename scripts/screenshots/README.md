# 全站截图维护

本目录维护 `frontend/public/help-media/` 的全部 121 张界面截图。两张 SVG 是说明图，不属于界面截图。
截图由当前前端构建和当前后端代码生成，使用独立演示库、虚构账号与办件记录；不连接部署实例，不读取真实学生数据库。

## 一次执行

从仓库根目录运行：

```bash
# 先拍摄并压缩，输出保留在临时目录，便于检查
python3 scripts/screenshots/run.py

# 确认需要直接更新仓库图片时
python3 scripts/screenshots/run.py --apply

# 只重拍电子名单，也可传入某个截图文件名
python3 scripts/screenshots/run.py checklists --apply
```

脚本会构建前端，在临时目录复制后端代码与模板，初始化演示数据，启动只监听本机的8189与5191端口，依次进入菜单、Tab、弹窗和分享页拍摄，最后压缩为WebP。退出时关闭本次服务，演示目录与日志保留用于排错；不会自动提交或推送。

“班级云盘”截图依赖独立运行的 Quantum 与网关，不由上述离线演示流程启动。更新它时先用隔离演示库启动完整 Compose，登录管理员进入“班级云盘”，只截取同源 iframe 内容并保持文件名为 `work-archive.webp`；不得截入真实班级信息。

需要已有的后端开发依赖（包括httpx、Pillow、openpyxl与PyMuPDF）、前端依赖及Playwright。默认寻找本机npm缓存中的Playwright，浏览器默认使用本机已安装的 Playwright Chromium。尚未安装时，先按当前 Playwright 版本安装 Chromium，也可通过 `BROWSER_PATH` 指向其他兼容的浏览器。可通过环境变量指定：

```bash
PLAYWRIGHT_MODULE=/绝对路径/node_modules/playwright \
BROWSER_PATH=/绝对路径/浏览器可执行文件 \
SCREENSHOT_FONT=/绝对路径/中文字体.ttf \
python3 scripts/screenshots/run.py --apply
```

macOS默认使用系统宋体或Arial Unicode生成嵌入字体的演示PDF。天气固定为明确标注的演示预报；地图服务未配置时展示系统已有的降级界面。不请求外部天气或上传演示资料。

## 修改与检查

- `manifest.json`：截图文件名、业务路由、身份、Tab、按钮、导入文件及特殊场景。文件名与正文现有引用保持一致。
- `seed.py`、`enrich.py`：创建真实业务数据及演示附件，覆盖管理员、普通学生、代理批次、通过制成绩、选票、固定和刷新二维码签到等状态。
- `capture.mjs`：实际操作界面。遇到页面异常、错误提示或失败任务时，记录失败清单，不将该图当作成功；PDF预览还检查画布已出现内容。
- `serve.mjs`：演示静态服务和本机后端代理，正确提供PDF worker的MJS类型；材料包限速仅用于拍到真实下载进度。
- `run.py`：隔离环境、启动清理、结果检查和压缩更新。

可在已经启动的演示环境中定向重拍：

```bash
SCREENSHOT_DIR=/临时演示目录 node scripts/screenshots/capture.mjs student-grades
SCREENSHOT_DIR=/临时演示目录 node scripts/screenshots/capture.mjs inventory
```

`inventory`会记录当前页面的Tab与按钮文案，方便界面调整后修订清单。单图拍摄只写PNG到演示目录，不替换仓库图片。

拍摄结束后，仍应查看缩略图与关键原图，确认没有加载中、错误提示、弹窗遮挡、拍错页签或重复说明同一状态。不要在截图上额外画标注。帮助正文、README与Wiki引用相同WebP，无需维护三套图片。

更新后执行帮助检查与Wiki导出；截图不涉及后端功能改动，不在本地跑后端全量测试：

```bash
(cd frontend && node tests/help.mjs)
node scripts/export_wiki.mjs ../class-oa.wiki
node scripts/test_wiki_export.mjs
git diff --check
```
