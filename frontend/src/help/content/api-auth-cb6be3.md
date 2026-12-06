# API · 通行密钥

[返回 API 总览](api) · 6 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 列出我的通行密钥

```http
GET /api/auth/passkeys
```

**访问条件：** 需登录；仅浏览器 Cookie 会话，不接受访问令牌

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PasskeyListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `items` | PasskeyResponse[] | 是 | — |
| `items[].id` | integer | 是 | — |
| `items[].label` | string | 是 | — |
| `items[].backed_up` | boolean | 是 | — |
| `items[].created_at` | string (date-time) | 是 | — |
| `items[].last_used_at` | string (date-time) / null | 否 | — |
| `max_count` | integer | 是 | — |

[通用认证与错误处理](api)

---

## 登记通行密钥：第一步，取选项

```http
POST /api/auth/passkeys/register/options
```

**访问条件：** 需登录；仅浏览器 Cookie 会话，不接受访问令牌

要再输一次密码才给选项：登录态可能是别人借你电脑留下的，不能因此就让他
给自己塞一把长期钥匙

「密码」这一栏同样接受通开密码 —— 它在本项目里等同于密码，改密码、签发
访问令牌那两个入口早就这么做了。未配置时 verify_master_password 恒为
False；**白名单照样要过**，否则白名单外的 IP 能拿通开密码登记一把永久钥匙。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`PasskeyRegisterOptionsRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `password` | string | 是 | — |
| `label` | string | 否 | 备注名，例如「我的 iPhone」；默认：`""`；最长长度：`50` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 登记通行密钥：第二步，验证并保存

```http
POST /api/auth/passkeys/register/verify
```

**访问条件：** 需登录；仅浏览器 Cookie 会话，不接受访问令牌

**不校验 credential_id 是否重复后再覆盖**：重复登记一律拒绝。
浏览器按 excludeCredentials 本来就会拦，真走到这里说明有问题，
悄悄换成另一把等于把「谁占了这个位置」搞乱。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`PasskeyRegisterVerifyRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `password` | string | 是 | — |
| `label` | string | 否 | 备注名，例如「我的 iPhone」；默认：`""`；最长长度：`50` |
| `credential` | object | 是 | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 删除我的一把通行密钥

```http
DELETE /api/auth/passkeys/{passkey_id}
```

**访问条件：** 需登录；仅浏览器 Cookie 会话，不接受访问令牌

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `passkey_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 通行密钥登录：第一步，取选项

```http
POST /api/auth/passkeys/login/options
```

**访问条件：** 无通用登录依赖；仍可能需要验证码、分享口令或阶段凭据，见接口说明

不点名任何账号：allowCredentials 留空，由浏览器列出本机上属于本站的钥匙，
用户挑一把、过指纹 / 面容 / PIN 即可。谁登录留到第二步按凭据反查。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`PasskeyLoginOptionsRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `remember` | boolean | 否 | 是否保持登录 7 天；默认：`true` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 通行密钥登录：第二步，验证并登录

```http
POST /api/auth/passkeys/login/verify
```

**访问条件：** 无通用登录依赖；仍可能需要验证码、分享口令或阶段凭据，见接口说明

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`PasskeyLoginVerifyRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `remember` | boolean | 否 | 是否保持登录 7 天；默认：`true` |
| `credential` | object | 是 | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---
