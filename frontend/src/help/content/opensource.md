# 开源与开发规范

部署步骤见 [部署与运维](deployment)，正文、截图与 Wiki 的维护流程见 [文档维护与同步流程](README)。

## 开源地址

- 源码仓库：<https://github.com/GZYZhy/class-oa>
- 完整文档（与系统内置帮助同源）：<https://github.com/GZYZhy/class-oa/wiki>
- 作者与著作权人：GZYZhy

## 许可与著作权

- 以 **Apache License 2.0** 为基础授权，许可全文见仓库根目录的 `LICENSE`。
- 在此之上附加限制，详见根目录的 `ADDITIONAL-TERMS.md`：仅允许**非商业**使用；不得移除或修改版权声明与许可文本；商业使用、对外提供有偿服务、再发布或分发，须事先取得著作权人书面授权。
- 著作权人 GZYZhy 保留本许可未明确授予的一切权利。本软件按「现状」提供，数据安全与数据合法性由使用者自行负责。
- 第三方依赖与内置字体遵循各自的许可，字体来源与许可见 `backend/assets/fonts/README.md`。

## 镜像仓库

每次发版由同一次构建产出前后端两个镜像，同时推送到两个仓库，内容和 digest 一致：

| 仓库 | 后端 | 前端 |
|---|---|---|
| GitHub Container Registry | `ghcr.io/gzyzhy/class-oa-backend` | `ghcr.io/gzyzhy/class-oa-frontend` |
| Docker Hub | `docker.io/gzyzhy/class-oa-backend` | `docker.io/gzyzhy/class-oa-frontend` |

两边都提供 `latest`、语义版本标签（如 `4.0.0`）与本次构建的短提交标签 `sha-xxxxxxx`。

## 提交规范

- 提交信息写单行中文标题，格式为 `类型：做了什么`，类型与冒号都用中文全角，例如：

  ```
  feat：证明开具支持多份成品与打包下载
  fix：已驳回的请假不再允许补证明
  docs：补充页脚统计的配置说明
  chore：版本号升到 4.0.0
  ```

- 常用类型：`feat` 新功能、`fix` 修缺陷、`docs` 文档、`test` 测试、`chore` 版本号与杂务、`ci` 流水线、`perf` 性能、`refactor` 结构调整。
- 一个提交只做一件事。标题说清结果，不复述改了哪些文件；需要交代动机或取舍时，在正文里用两三句话说明，不写「本次修改了……」这类空话。
- 不要把无关格式化和顺手改动混进功能提交，否则回滚和排查都会变难。

## 测试要求

- 改动行为就要配测试；修缺陷先写一条能复现旧行为的用例，再改代码。
- 后端测试放 `backend/tests`，用真实数据库和真实请求，不 mock 数据库，也不断言内部实现细节。运行单个文件：`cd backend && python -m pytest tests/test_xxx.py`。
- 前端测试放 `frontend/tests`，断言用户看得到的文案、列、按钮与跳转，而不是组件内部状态。运行单个脚本：`node tests/xxx.mjs`。

## 文档同步

- 功能变化与文档同批提交：更新 `frontend/src/help/content` 下对应正文，截图放 `frontend/public/help-media/`，使用虚构数据。
- 新增帮助页要同时在 `catalog.json` 登记唯一 `id`、分组、业务 `route` 与完整的 `tabs`，正文文件名必须与 `id` 一致。
- 接口变化后运行 `python3 scripts/gen_api_docs.py` 重新生成 API 参考、目录条目与搜索索引，不要手工修改生成页。
- Wiki 由主分支自动同步，正文只在仓库里改；直接在 Wiki 上改会被下一次同步覆盖。


## 版本与 Release

版本号统一在 `backend/app/config.py` 的 `app_version` 修改，新增功能升中间位并将末位归零，例如 `4.2.3 → 4.3.0`。发布时同时更新 [版本记录](changelog)、相关功能帮助及 API 文档。

```bash
python3 scripts/gen_api_docs.py
python3 scripts/release_notes.py v4.3.0 > /tmp/class-oa-release-4.3.0.md
```

Release 正文从版本记录中对应版本自动提取，不再另外维护一份发布说明。提交并核对检查结果后，在发布提交上创建 `v4.3.0` 这样的版本标签。推送标签触发镜像构建；只有 `vX.Y.0` 且 `Y > 0` 的中版本标签，在前后端镜像都构建成功后自动创建或更新 GitHub Release，例如 `v4.3.0`；大版本（例如 `v5.0.0`）与补丁版本（例如 `v4.3.1`）只构建镜像，不自动创建 Release。

标签构建不会等待普通提交的全量 CI，发布前仍需核对该提交的 CI 结果。仅创建本地标签不会上传代码、发布镜像或创建在线 Release；主仓库和标签推送后才会执行上述工作流。
