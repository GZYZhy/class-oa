# API · 通知公告

[返回 API 总览](api) · 12 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 通知列表

```http
GET /api/notices
```

**访问条件：** 可匿名访问；登录后可附加本人状态

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `title` | query | 否 | string / null | 按标题搜索（模糊） |
| `start_date` | query | 否 | string / null | 发布时间起始 |
| `end_date` | query | 否 | string / null | 发布时间截止 |
| `limit` | query | 否 | integer / null | 只返回最新 N 条（首页用） |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`NoticeResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].title` | string | 是 | — |
| `[].publisher` | string | 是 | — |
| `[].publish_date` | string (date) | 是 | — |
| `[].content` | string | 是 | — |
| `[].attachments` | NoticeAttachment[] | 否 | 默认：`[]` |
| `[].attachments[].index` | integer | 否 | 默认：`0` |
| `[].attachments[].file` | string | 否 | 默认：`""` |
| `[].attachments[].name` | string | 否 | 默认：`""` |
| `[].attachments[].size` | integer | 否 | 默认：`0` |
| `[].editors` | object[] | 否 | 默认：`[]` |
| `[].created_at` | string (date-time) / null | 否 | — |
| `[].updated_at` | string (date-time) / null | 否 | — |
| `[].is_read` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 发布通知（班委及以上）

```http
POST /api/notices
```

**访问条件：** 班委及以上

发布通知（multipart form：正文 + 附件一起发）

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_publish_api_notices_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `title` | string | 是 | 标题；最短长度：`1`；最长长度：`200` |
| `publish_date` | string (date) | 是 | 发布时间 |
| `content` | string | 是 | 正文（Markdown） |
| `attachments` | string[] | 否 | 附件，最多 3 个；默认：`[]` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`NoticeResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `title` | string | 是 | — |
| `publisher` | string | 是 | — |
| `publish_date` | string (date) | 是 | — |
| `content` | string | 是 | — |
| `attachments` | NoticeAttachment[] | 否 | 默认：`[]` |
| `attachments[].index` | integer | 否 | 默认：`0` |
| `attachments[].file` | string | 否 | 默认：`""` |
| `attachments[].name` | string | 否 | 默认：`""` |
| `attachments[].size` | integer | 否 | 默认：`0` |
| `editors` | object[] | 否 | 默认：`[]` |
| `created_at` | string (date-time) / null | 否 | — |
| `updated_at` | string (date-time) / null | 否 | — |
| `is_read` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 单条通知（公开，外链分享页用）

```http
GET /api/notices/{notice_id}
```

**访问条件：** 无通用登录依赖；仍可能需要验证码、分享口令或阶段凭据，见接口说明

单条通知，无需登录

通知公告本身就是公开内容（列表接口同样公开），外链分享页凭 id 读取。
不在这里标记已读：游客没有账号，标记已读要走登录接口。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `notice_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`NoticeResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `title` | string | 是 | — |
| `publisher` | string | 是 | — |
| `publish_date` | string (date) | 是 | — |
| `content` | string | 是 | — |
| `attachments` | NoticeAttachment[] | 否 | 默认：`[]` |
| `attachments[].index` | integer | 否 | 默认：`0` |
| `attachments[].file` | string | 否 | 默认：`""` |
| `attachments[].name` | string | 否 | 默认：`""` |
| `attachments[].size` | integer | 否 | 默认：`0` |
| `editors` | object[] | 否 | 默认：`[]` |
| `created_at` | string (date-time) / null | 否 | — |
| `updated_at` | string (date-time) / null | 否 | — |
| `is_read` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 编辑通知（班委及以上）

```http
PUT /api/notices/{notice_id}
```

**访问条件：** 班委及以上

编辑通知：正文和附件都能改。

附件处理逻辑：
- keep_attachments: 要保留的原附件下标（JSON 数组字符串），不传或为空表示全部保留
- attachments: 新上传的附件
- 最终附件列表 = 保留的原附件 + 新上传的附件，总数不超过 MAX_ATTACHMENTS
- 被去掉的原附件文件会被删除

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `notice_id` | path | 是 | integer | — |

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_edit_api_notices__notice_id__put`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `title` | string | 是 | 标题；最短长度：`1`；最长长度：`200` |
| `publish_date` | string (date) | 是 | 发布时间 |
| `content` | string | 是 | 正文（Markdown） |
| `attachments` | string[] | 否 | 新增附件，最多 3 个（含原有）；默认：`[]` |
| `keep_attachments` | string | 否 | 保留的原附件下标（JSON 数组，如 [0,2]）；默认：`""` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`NoticeResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `title` | string | 是 | — |
| `publisher` | string | 是 | — |
| `publish_date` | string (date) | 是 | — |
| `content` | string | 是 | — |
| `attachments` | NoticeAttachment[] | 否 | 默认：`[]` |
| `attachments[].index` | integer | 否 | 默认：`0` |
| `attachments[].file` | string | 否 | 默认：`""` |
| `attachments[].name` | string | 否 | 默认：`""` |
| `attachments[].size` | integer | 否 | 默认：`0` |
| `editors` | object[] | 否 | 默认：`[]` |
| `created_at` | string (date-time) / null | 否 | — |
| `updated_at` | string (date-time) / null | 否 | — |
| `is_read` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 删除通知（班委及以上）

```http
DELETE /api/notices/{notice_id}
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `notice_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 标记为已读

```http
POST /api/notices/{notice_id}/read
```

**访问条件：** 需登录

展开通知时前端调它。重复调用无副作用（唯一约束兜底）

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `notice_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 通知已读情况（班委及以上）

```http
GET /api/notices/{notice_id}/reads
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `notice_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`NoticeReadStatus`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `read_count` | integer | 是 | — |
| `rows` | NoticeReadRow[] | 是 | — |
| `rows[].student_no` | string | 是 | — |
| `rows[].name` | string | 是 | — |
| `rows[].read_at` | string (date-time) / null | 否 | — |
| `rows[].frozen` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 提醒未读的人（班委及以上）

```http
POST /api/notices/{notice_id}/remind
```

**访问条件：** 班委及以上

给「还没读这条通知」的人各推一条提醒

名单直接用已读清单那份（read_status 的分母是 users 全表）。三条口径：
- **冻结账号跳过**：他们本来就读不了通知（读接口会拒），推了也白推
- **操作人自己跳过**：他正对着这条通知点「提醒未读」，再给自己推一条纯属噪音
  （发布通知那条链路也是这么排除自己的，口径一致）
- 域外账号照推：名单里有他们，说明这条通知本来就发给了他们

前两条都要在前端算按钮上的「未读 N 人」时同样排除，否则按钮说 3 人、
提示说「已提醒 1 人」，班委会以为漏推了。

逐个人调 recipients(only_no=...)，不给 recipients 加「批量学号」参数 —— 那要
同时改 bark / webpush / email / webhook 四个渠道服务，而班级规模几十人、未读
通常十几人，循环几个查询在这个量级上更简单也更不容易改错。**别改成批量查询**。

recipients 必须在请求处理过程中调用（响应发出去之后 get_db 会把会话关掉，
见 notify_service.recipients 的注释），所以循环和 commit 都留在请求里。

不写操作日志的话，「我为什么收到这条提醒」事后查不到任何记录 ——
一次给几十人推送是对他们可见的动作，值得留痕。

返回值从前还有一个 unreachable（没读、但四个渠道一个都没订阅、因此什么都
收不到的人）。**加站内信之后这类人不存在了**：提醒一定落进对方的收件箱，
所以「已提醒 N 人」就是 N 个人真收到了，不用再分两类说。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `notice_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 下载通知附件

```http
GET /api/notices/{notice_id}/attachments/{index}
```

**访问条件：** 无通用登录依赖；仍可能需要验证码、分享口令或阶段凭据，见接口说明

按通知 id 和附件下标下载；通知是公开的，所有人（含未登录）都能下载

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `notice_id` | path | 是 | integer | — |
| `index` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 通知附件哈希（md5 / sha1 / sha256）

```http
GET /api/notices/{notice_id}/attachments/{index}/hash
```

**访问条件：** 无通用登录依赖；仍可能需要验证码、分享口令或阶段凭据，见接口说明

通知附件原样下发、不加水印，返回的就是下载到的同一份文件的哈希

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `notice_id` | path | 是 | integer | — |
| `index` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`FileHashResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `name` | string | 是 | 原始文件名（下载时的显示名） |
| `size` | integer | 是 | 文件字节数 |
| `md5` | string | 是 | MD5，32 位小写十六进制 |
| `sha1` | string | 是 | SHA-1，40 位小写十六进制 |
| `sha256` | string | 是 | SHA-256，64 位小写十六进制 |

[通用认证与错误处理](api)

---

## 获取通知订阅链接

```http
GET /api/notices/rss/token
```

**访问条件：** 需登录；需绑定学生档案

获取通知公告的 RSS 订阅链接（需登录）

用的是「我的日程」那**同一个**订阅令牌（ical_tokens 表）—— 不用新建表、
不用迁移。代价是在日程页重置令牌会让这条 RSS 链接一起失效，前端文案里写明了。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ICalTokenResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `token` | string | 是 | — |
| `url` | string | 是 | 完整订阅 URL |
| `last_accessed_at` | string (date-time) / null | 否 | — |

[通用认证与错误处理](api)

---

## 通知公告 RSS 订阅

```http
GET /api/notices/rss/{token}.xml
```

**访问条件：** 无通用登录依赖；仍可能需要验证码、分享口令或阶段凭据，见接口说明

RSS 订阅端点（通过 URL 里的 token 鉴权，无效一律 404）

这里**故意不设** Cache-Control，于是拿到的是默认的 no-store
（DefaultCacheControlMiddleware 那个）。刷新节奏交给 feed 里的 <ttl>，
不在这层做 HTTP 缓存 —— 订阅源本来体量就小，读者端也按自己的节奏轮询。

（2026-10 之前不设还有另一层原因：当时的 no-store 写在前端 nginx 里，
而 add_header 是追加不是覆盖，这里就算写了也会被顶掉。那句已经搬进后端，
现在「设了就生效」—— 哪天要给订阅源加缓存，直接写就行，不用再绕。
课表订阅源 /api/schedules/.../ical 就是自己设了 max-age=3600 的例子。）

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `token` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)
