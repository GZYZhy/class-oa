# API · 资料下载

[返回 API 总览](api) · 8 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 可下载资料清单（需登录）

```http
GET /api/resources
```

**访问条件：** 需登录

按分类分组返回资料列表

返回格式与旧版完全一致，前端 Downloads 页面零改动。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 下载资料文件（需登录）

```http
GET /api/resources/file/{file_name}
```

**访问条件：** 需登录

按文件名下发资料；只取文件名，且必须命中数据库，杜绝越权取任意文件

白名单从数据库读，而不是旧版的 RESOURCE_CATALOG 集合，
这样管理员新加的资料立刻就能下，不用改代码。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `file_name` | path | 是 | string | — |
| `download` | query | 否 | boolean | true=作为附件下载，false=浏览器内预览；默认：`true` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 资料文件哈希（md5 / sha1 / sha256，需登录）

```http
GET /api/resources/file/{file_name}/hash
```

**访问条件：** 需登录

和下载走同一份白名单；只算哈希，不计下载次数。外链不提供此接口

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `file_name` | path | 是 | string | — |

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

## 创建资料外链

```http
POST /api/resources/{resource_id}/share
```

**访问条件：** 需登录

给一份资料生成外链，有效期由分享人选（1 天 / 7 天 / 30 天 / 永久）

登录用户都能分享：资料清单本来就对所有登录用户开放，分享只是把
「登录才能下」换成「拿到链接就能下」。谁创建、什么时候创建、用的哪个
有效期、经链接下了几次，都在管理员的「资料分享外链」里可查、可吊销。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `resource_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`ResourceShareCreate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `days` | integer | 否 | 有效期天数：1 / 7 / 30，0 表示永久；默认：`7` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ResourceShareCreated`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `token` | string | 是 | — |
| `path` | string | 是 | — |
| `url` | string | 是 | — |
| `expires_at` | string (date-time) / null | 否 | — |
| `created_at` | string (date-time) | 是 | — |

[通用认证与错误处理](api)

---

## 我的资料分享外链（需登录）

```http
GET /api/resources/shares/mine
```

**访问条件：** 需登录

当前账号创建的资料外链，按创建时间倒序

分享弹窗和「我的分享」都用它找回以前创建的链接，避免每次都重新生成。
只按 user.student_no 过滤本人；token 属于外链凭证，不能返回给其他账号。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `resource_id` | query | 否 | integer / null | 只查某份资料的外链 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ResourceShareMineItem[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].resource_id` | integer | 是 | — |
| `[].resource_name` | string | 是 | — |
| `[].token` | string | 是 | — |
| `[].path` | string | 是 | — |
| `[].url` | string | 是 | — |
| `[].expires_at` | string (date-time) / null | 否 | — |
| `[].revoked_at` | string (date-time) / null | 否 | — |
| `[].status` | string | 是 | — |
| `[].status_label` | string | 是 | — |
| `[].download_count` | integer | 否 | 默认：`0` |
| `[].last_download_at` | string (date-time) / null | 否 | — |
| `[].created_at` | string (date-time) | 是 | — |

[通用认证与错误处理](api)

---

## 撤回自己的资料外链（需登录）

```http
POST /api/resources/shares/{link_id}/revoke
```

**访问条件：** 需登录

创建人撤回自己创建的外链；不是本人创建的统一返回 404

管理员仍可在系统管理里吊销任意外链；这里只负责分享人自己反悔的那一条。
重复撤回保持幂等，不重复写操作日志。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `link_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 资料外链信息（公开，免登录）

```http
GET /api/resources/share/{token}/info
```

**访问条件：** 无通用登录依赖；仍可能需要验证码、分享口令或阶段凭据，见接口说明

外链落地页的数据源

token 不存在 → 404（链接被改动过）。存在但过期 / 已吊销 → 200 且
valid=false，由页面说明具体原因：游客看到「已过期」比统一一句
「链接失效」有用得多。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `token` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ResourceShareInfo`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `valid` | boolean | 是 | — |
| `reason` | string | 否 | 默认：`""` |
| `resource_name` | string | 否 | 默认：`""` |
| `category` | string | 否 | 默认：`""` |
| `file_ext` | string | 否 | 默认：`""` |
| `size` | integer | 否 | 默认：`0` |
| `download_name` | string | 否 | 默认：`""` |
| `expires_at` | string (date-time) / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `download_url` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## 经外链下载资料（公开，免登录）

```http
GET /api/resources/share/{token}/file
```

**访问条件：** 无通用登录依赖；仍可能需要验证码、分享口令或阶段凭据，见接口说明

外链下载。每次下载给这条链接记一次数，同时给资料的总下载次数 +1

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `token` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)
