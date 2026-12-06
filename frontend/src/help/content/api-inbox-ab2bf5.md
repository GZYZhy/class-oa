# API · 站内信

[返回 API 总览](api) · 5 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 我的站内信

```http
GET /api/inbox
```

**访问条件：** 需登录

按时间倒序分页；unread 是全量未读数（见 schema 里的说明）

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`20`；最小值：`1`；最大值：`100` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`InboxListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `page` | integer | 是 | — |
| `page_size` | integer | 是 | — |
| `unread` | integer | 是 | — |
| `items` | InboxMessageResponse[] | 是 | — |
| `items[].id` | integer | 是 | — |
| `items[].title` | string | 是 | — |
| `items[].body` | string | 否 | 默认：`""` |
| `items[].level` | string | 否 | 默认：`"active"` |
| `items[].page` | string / null | 否 | — |
| `items[].created_at` | string (date-time) | 是 | — |
| `items[].read_at` | string (date-time) / null | 否 | — |

[通用认证与错误处理](api)

---

## 邮件里一键标记已读

```http
GET /api/inbox/read-email
```

**访问条件：** 无通用登录依赖；仍可能需要验证码、分享口令或阶段凭据，见接口说明

邮件里的「标记为已读」按钮点进来这里，**不要求登录**

每条令牌由 inbox_service 用站点密钥签名，绑定了消息 id 和学号，
改一个字符就验不过，所以不需要账号也不会误标别人的消息。
一个邮箱被多人共用时链接里会带多个令牌，这里逐个处理。

返回一页极简结果，不跳转 SPA —— 用户点邮件里的按钮只是清红点，
不该被带进整个站点。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `tokens` | query | 否 | string | 默认：`""`；最长长度：`8000` |

### 响应

**200 · 成功**

媒体类型：`text/html`；模型：`string`。

[通用认证与错误处理](api)

---

## 标记一条为已读

```http
POST /api/inbox/{message_id}/read
```

**访问条件：** 需登录

重复调用无副作用（前端点开就调，刷新后再点一次也不报错）

不是自己的消息按「不存在」处理，不泄露「这个 id 存在但不归你」。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `message_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 全部标为已读

```http
POST /api/inbox/read-all
```

**访问条件：** 需登录

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 删除全部已读消息

```http
DELETE /api/inbox/read
```

**访问条件：** 需登录

只删自己、只删已读的；未读消息一条不动。重复调用返回 0，无副作用。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---
