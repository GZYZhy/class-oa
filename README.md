<h1 align="center">班级信息管理系统</h1>

<p align="center">
  名单、日程、通知、投票、收集与办件，让班级日常事务有处可查、有序办理。
</p>

<p align="center">
  <a href="https://github.com/GZYZhy/class-oa/wiki"><strong>完整文档</strong></a> ·
  <a href="https://github.com/GZYZhy/class-oa/wiki/deployment">部署与运维</a> ·
  <a href="https://github.com/GZYZhy/class-oa/wiki/api">API 参考</a> ·
  <a href="#快速开始">快速开始</a>
</p>

![系统首页：近期事项、今日日程与天气](frontend/public/help-media/home-dashboard.webp)

<p align="center"><sub>截图来自独立演示环境，姓名、学号与业务记录均为虚构数据。</sub></p>

## 一套系统，处理日常班务

面向班级、年级、院系等基层单位。学生查看自己的信息、参与事务与提交申请；班委整理班务；管理员维护账号、权限与审批。同一组镜像可部署多份实例，分别配置品牌与数据。

| 日常协作 | 资料与记录 | 办理与管理 |
|---|---|---|
| 通知公告、附件、已读提醒与 RSS | 学生名单、照片、备注与分类统计 | 请假、通行证补办、证明开具与反馈 |
| 问卷投票、电子选票、结果发布 | 点名、定位 / 拍照签到、考勤导入导出 | 受理、补正、审批、代理请假与成品领取 |
| 材料收集、报名、多份答卷与附件 | 成绩录入、通过制、单科统计 | 导出审批、档案与签字查看授权 |
| 周日程、课表导入、关联事项与订阅 | 班级云盘、文件公开、资料下载与分享外链 | 账号、日志、材料校验、体检与运行时配置 |

- **适配手机与弱网**：页面按需加载，表格支持窄屏浏览；帮助图片按需懒加载，点击可查看大图，手机可添加到主屏幕。
- **按权限办理**：学生只查看本人成绩与申请；班委的敏感字段、材料和管理操作按权限限制，关键记录带水印与日志。
- **多种登录方式**：密码、通行密钥，以及可选的邮件 / 身份验证器二次验证与恢复码。
- **消息集中查看**：站内消息记录通知与办理进度，浏览器通知、Bark、邮件和 Webhook 按需配置。
- **帮助跟着页面走**：顶栏“帮助”按当前菜单和 Tab 打开对应说明，帮助站公开访问，支持搜索、高亮与返回原页。

<table>
  <tr>
    <td width="50%"><img src="frontend/public/help-media/roster.webp" alt="学生信息与筛选"><p align="center">学生信息</p></td>
    <td width="50%"><img src="frontend/public/help-media/vote-list.webp" alt="投票与收集列表"><p align="center">投票与收集</p></td>
  </tr>
  <tr>
    <td width="50%"><img src="frontend/public/help-media/service-center.webp" alt="四类办件的服务入口"><p align="center">办事中心</p></td>
    <td width="50%"><img src="frontend/public/help-media/schedule.webp" alt="按周查看课程与活动"><p align="center">我的日程</p></td>
  </tr>
</table>

## 快速开始

服务器准备 Docker 与 Compose v2。镜像托管在 GHCR，配置后即可启动：

```bash
git clone https://github.com/GZYZhy/class-oa.git
cd class-oa
cp .env.example .env
# 至少填写 SITE_NAME、PUBLIC_BASE_URL、BOOTSTRAP_PASSWORD

docker compose up -d
curl -s http://127.0.0.1:8000/api/health
```

首次使用 `admin` 与 `BOOTSTRAP_PASSWORD` 登录，按引导导入学生并指定管理员，临时账号随后删除。完成初始化后清空 `BOOTSTRAP_PASSWORD` 并重启后端。

前端默认监听 `8080`，后端绑定 `127.0.0.1:8000`。完整 Compose 默认包含「班级云盘」，数据保存在 `data/backend/cloud-drive/`；管理员可在「运行维护 → 全局配置 → 班级云盘」关闭功能，关闭后菜单和直链均不可访问，已有文件保留。正式部署请配置 HTTPS，环境变量、数据库选择、反向代理、升级回滚与备份步骤见 [部署与运维](https://github.com/GZYZhy/class-oa/wiki/deployment)。

## 文档与帮助

完整文档统一在 **[GitHub Wiki](https://github.com/GZYZhy/class-oa/wiki)** 管理，与系统内置 `/#/help` 共用同一组详细文档源。

| 从哪里开始 | 内容 |
|---|---|
| [使用指南与功能目录](https://github.com/GZYZhy/class-oa/wiki) | 按菜单与 Tab 查找图文操作说明 |
| [请假](https://github.com/GZYZhy/class-oa/wiki/leave) · [通行证](https://github.com/GZYZhy/class-oa/wiki/ev-pass) · [证明](https://github.com/GZYZhy/class-oa/wiki/certificate) · [反馈](https://github.com/GZYZhy/class-oa/wiki/feedback) | 各办件独立说明，包含材料、办理状态、成品和常见问题 |
| [部署与运维](https://github.com/GZYZhy/class-oa/wiki/deployment) | 环境、初始化、数据库、升级、备份、安全与排错 |
| [API 参考](https://github.com/GZYZhy/class-oa/wiki/api) | 接口、参数、认证方式、响应字段与错误说明 |
| [文档维护流程](https://github.com/GZYZhy/class-oa/wiki/README) | 新功能如何同步正文、截图、Tab 映射、搜索和 Wiki |

## 开发与验证

Vue 3 / Element Plus / Vite 前端，FastAPI / SQLAlchemy 后端，支持 SQLite 与 MySQL，使用 Docker Compose 和 Nginx 部署。

```bash
# 前端开发
cd frontend
npm ci
npm run dev
```

后端开发与接口说明见 Wiki。日常在本地执行改动相关的小测试；主分支 CI 将完整后端回归分为四个独立作业，并核对分片没有遗漏或重复，前端另行检查。不要为了修改文档在本地运行全量后端测试。

普通提交只检查，不发布镜像；推送版本标签时触发镜像构建，标签构建不等待全量测试，发版前需核对相应提交的检查结果。只有中版本标签（`vX.Y.0` 且 `Y > 0`）在前后端镜像构建成功后，会从 [版本记录](https://github.com/GZYZhy/class-oa/wiki/changelog)自动生成 GitHub Release。服务器拉取镜像并重建容器后，新版程序和内置帮助才会生效。

## 适用范围与定制

内置请假、证明、通行证和反馈四类事项。不同单位若有自己的表单、审批链或成品材料，新增或修改办件需要开发，不能只靠配置完成。

如需个性化办件或其他定制开发，请联系仓库作者 [@GZYZhy](https://github.com/GZYZhy)。

## 许可

以 [Apache License 2.0](LICENSE) 为基础授权，并附加限制：仅允许**非商业**使用；使用者负责数据安全与合法性，软件按“现状”提供。完整条款见 [附加条款](ADDITIONAL-TERMS.md)。班级云盘使用的 FileBrowser Quantum 仍遵循其自身的 Apache License 2.0，归属记录见 [第三方软件与许可](THIRD-PARTY-NOTICES.md)。
