# API 参考

> 根据当前代码自动生成 · 版本 5.4.0 · 443 个接口 · 37 个模块。

接口按模块分页面，参数、请求体、嵌套响应字段及访问条件取自路由与 OpenAPI。运行 `python3 scripts/gen_api_docs.py` 可一次更新全部模块、帮助目录和搜索索引。不要手工修改生成页。

## 调用与认证

路径已包含 `/api`，例如 `https://oa.example.com/api/inbox`。

- 浏览器：通过登录流程取得 HttpOnly 会话 Cookie，后续同源请求自动携带。开启二次验证时应完成登录第二阶段；验证码相关请求须保留同一会话。
- 脚本：在「账号安全 → 访问令牌」创建令牌，请求头使用 `Authorization: Bearer <令牌>`。令牌默认本人权限，签发范围不可高于账号角色，实际按两者较低者处理。标有「仅浏览器 Cookie 会话」的接口拒绝令牌。
- 同时提供 Cookie 和本站 Bearer 令牌时优先校验令牌。不要把令牌放在 URL、前端配置或日志中。
- 模块页标注的是通用依赖要求；本人范围、班委字段脱敏、分享口令、审批阶段等还由接口内部校验，以每个接口说明为准。

```bash
curl -H "Authorization: Bearer <令牌>" https://oa.example.com/api/inbox
```

## 错误与响应

| 状态 | 处理方式 |
| --- | --- |
| 401 | 登录失效、凭据错误或令牌失效；重新认证并检查凭据 |
| 403 | 身份、数据范围或操作阶段不允许；不要无限重试 |
| 404 | 资源不存在，或对当前身份不可见 |
| 422 | 请求字段不符合约束；`detail` 通常是包含 `loc`、`msg`、`type` 的数组 |
| 429 | 触发接口或令牌限流；按响应提示等待 |

业务错误通常形如 `{"detail":"原因"}`，但 `detail` 也可能是数组或结构化对象。客户端应区分处理，不能假设它总是中文字符串。模块页只列 OpenAPI 明确声明的响应，不代表运行时只会返回这些状态。

所有 `/api` 的 JSON 响应都在最外层带有 `statusOK`、`httpCode` 和 `respondTimestamp`（响应生成的 Unix 秒级时间戳），**仅 2xx 响应**额外带 `serverInfo`（含 `siteName`、`serverVersion`、`serverStatus`；非 2xx 整段不返回 `serverInfo`）：对象响应的业务字段与这些字段平级合并，数组或标量响应则把原值放在 `data` 中，错误响应同样带上述通用字段且 `statusOK=false`。`serverStatus` 当前为 `OK`（正常），并预留 `DEGRADED`（降级）、`MAINTENANCE`（维护）、`DOWN`（停机）等状态扩展。文件下载、图片、HTML、XML/iCal、重定向以及 204/304/HEAD 等非 JSON 响应原样返回。只有声明了 `page` / `page_size` 的接口才采用相应分页参数，字段、默认值和上限见各页。日期、日期时间遵从字段格式；很多业务时间采用无时区的北京时间，客户端不能统一按 UTC 解析。

## 按模块查阅

| 模块 | 接口数 |
| --- | --- |
| [公开信息](api-public-fbcee5) | 4 |
| [认证](api-auth-32c808) | 36 |
| [初始化](api-setup-196e11) | 2 |
| [通知公告](api-notices-e3d7bf) | 12 |
| [学生信息](api-students-7f7724) | 20 |
| [统计](api-statistics-ca8ffc) | 1 |
| [文件公开](api-announcements-6fd668) | 4 |
| [资料下载](api-resources-33e09f) | 8 |
| [关于班级](api-about-bdaad1) | 1 |
| [修改申请](api-change-requests-abfd2c) | 6 |
| [请假申请](api-leaves-ee5701) | 27 |
| [考勤记录](api-attendance-36aae1) | 19 |
| [签到](api-checkins-6a0e66) | 19 |
| [意见反馈](api-feedback-3ea03f) | 9 |
| [未读红点](api-badges-a019ba) | 1 |
| [电动车通行证](api-ev-passes-1dd744) | 20 |
| [学生信息导出](api-export-requests-b24779) | 9 |
| [报送盖章](api-submissions-7bdb4d) | 22 |
| [证明开具](api-certificates-eaa601) | 22 |
| [办件空间](api-workspace-14f2b6) | 3 |
| [站内信](api-inbox-ab2bf5) | 5 |
| [生日关怀](api-birthday-e36b1a) | 4 |
| [天气](api-weather-6055fe) | 3 |
| [投票](api-polls-ad7aca) | 24 |
| [投票收集](api-collections-2131de) | 24 |
| [成绩](api-grades-89336a) | 13 |
| [日程](api-schedules-1c16b9) | 27 |
| [签字](api-sign-photos-d51826) | 9 |
| [档案查看](api-archive-views-1d07a8) | 5 |
| [通行密钥](api-auth-cb6be3) | 6 |
| [二次验证](api-auth-71a266) | 9 |
| [扫描件](api-scan-535d87) | 3 |
| [系统管理](api-admin-04ca1c) | 48 |
| [办件记录导出](api-docket-exports-d453d7) | 1 |
| [电子名单](api-checklists-9acb2f) | 10 |
| [班级云盘](api-space-22c267) | 6 |
| [健康检查](api-health-fa5cbe) | 1 |
