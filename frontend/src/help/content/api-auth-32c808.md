# API · 认证

[返回 API 总览](api) · 36 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 获取人机验证码（按当前验证方式）

```http
GET /api/auth/captcha
```

**访问条件：** 无通用登录依赖；仍可能需要验证码、分享口令或阶段凭据，见接口说明

按 `captcha_mode()` 发一种验证码

* captcha（默认）→ 字符图（PNG 字节）。另有 `/captcha/audio` 提供语音版；
* slider → 拖动拼图（JSON：背景图 + 拼图块 + 尺寸）；
* turnstile → 不需要后端出题，调这个接口说明前端用错了（404）。

答案一律只存在服务端会话（session["captcha_answer"]），响应里不带。
每次调用都换一张并刷新答案；未登录用户也有会话 Cookie，不需要额外 id。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 获取语音验证码（无障碍，仅字符图方式）

```http
GET /api/auth/captcha/audio
```

**访问条件：** 无通用登录依赖；仍可能需要验证码、分享口令或阶段凭据，见接口说明

把 4 位数字念出来，给看不清图片的人用

只有字符图方式提供语音（拼图和 Turnstile 没有）。每次请求换一组数字，
与图片共用 session 槽位 —— 前端切到语音后以语音这组为准，并把图片隐藏掉，
否则两张图上的数字对不上。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 当前 IP 是否需要人机验证，以及用哪一种

```http
GET /api/auth/captcha-required
```

**访问条件：** 无通用登录依赖；仍可能需要验证码、分享口令或阶段凭据，见接口说明

登录页先问一下要不要显示验证码框，免得每次都加载 SVG。

required 为 False 时也要带上 mode / site_key：前端要靠它知道
「等会儿万一输错了，该去加载 Turnstile 控件还是拉拖动拼图」。
site key 本来就是公开的（它要发给浏览器），secret key 永远不出后端。

顺带带上 banned / banned_until：让登录页能**直接**显示「本机 IP 已被封禁，
X 解除」，而不是等用户填完表单吃了 403，还先看到一张永远用不上的验证码。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 登录

```http
POST /api/auth/login
```

**访问条件：** 无通用登录依赖；仍可能需要验证码、分享口令或阶段凭据，见接口说明

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`LoginRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `student_no` | string | 是 | 学号 |
| `password` | string | 是 | 密码 |
| `remember` | boolean | 否 | 是否保持登录 7 天；默认：`false` |
| `captcha` | string / null | 否 | 拼图验证：滑块停在的横向位置（原图坐标，失败 1 次后必填） |
| `turnstile_token` | string / null | 否 | Turnstile 控件给的 token |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 退出登录

```http
POST /api/auth/logout
```

**访问条件：** 无通用登录依赖；仍可能需要验证码、分享口令或阶段凭据，见接口说明

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 当前用户信息

```http
GET /api/auth/me
```

**访问条件：** 需登录

刷新页面时前端靠这个接口恢复登录状态

所以这里不能依赖 get_current_student —— 域外账号没有学生记录，
那样会让它一刷新就被当成未登录踢回登录页。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`UserInfoResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `student_no` | string | 是 | — |
| `name` | string | 是 | — |
| `avatar` | string / null | 否 | — |
| `qq_avatar` | string / null | 否 | 仅供顶栏使用的 QQ 镜像头像；仅在开启开关且已有缓存时给出，加载失败回退 avatar |
| `class_name` | string / null | 否 | — |
| `role` | string | 否 | 默认：`"student"` |
| `must_change_password` | boolean | 是 | — |
| `is_external` | boolean | 否 | 默认：`false` |
| `is_bootstrap` | boolean | 否 | 默认：`false` |
| `bark_key` | string / null | 否 | — |
| `smtp_enabled` | boolean | 否 | 默认：`false` |
| `archive_enabled` | boolean | 否 | 默认：`true` |

[通用认证与错误处理](api)

---

## 当前用户头像

```http
GET /api/auth/avatar
```

**访问条件：** 需登录

u 参数只用于校验：与当前会话账号不符时 404（见 _avatar_request_matches）

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `u` | query | 否 | string | 默认：`""` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 当前用户右上角的 QQ 镜像头像

```http
GET /api/auth/qq-avatar
```

**访问条件：** 需登录

只读取当前账号已缓存的 QQ 头像，不接收目标 QQ 或学生标识。

u 与当前会话账号不符时 404（见 _avatar_request_matches），避免旧标签页把
别人头像缓存到这个 URL 上。开关未开启或还没拉到过头像时也返回 404，
前端回退到个人档案照片。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `u` | query | 否 | string | 默认：`""` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 读取我的 QQ 头像设置

```http
GET /api/auth/qq-avatar-setting
```

**访问条件：** 需登录

返回开关状态与个人档案里登记的 QQ（给前端显示提示文案）

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 保存我的 QQ 头像设置

```http
PUT /api/auth/qq-avatar-setting
```

**访问条件：** 需登录；仅浏览器 Cookie 会话，不接受访问令牌

开启时立即向镜像拉取一次并缓存；失败则后台重试，多次失败静默关闭开关

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`QqAvatarSettingRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `enabled` | boolean | 否 | 是否使用个人档案 QQ 的镜像头像；默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 重新获取 QQ 镜像头像

```http
POST /api/auth/qq-avatar/refresh
```

**访问条件：** 需登录；仅浏览器 Cookie 会话，不接受访问令牌

用户主动点刷新按钮：立即重新拉一次；失败进入与其他路径相同的后台重试

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 首次登录设置密码（无需原密码）

```http
POST /api/auth/set-initial-password
```

**访问条件：** 需登录；仅浏览器 Cookie 会话，不接受访问令牌

首次登录专用：用户刚用默认密码完成登录，再要求重复输入一遍原密码没有意义

该接口只在 still-default 状态下可用，改过一次后即失效

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`SetInitialPasswordRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `new_password` | string | 是 | 最短长度：`6`；最长长度：`32` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 修改密码（需原密码）

```http
POST /api/auth/change-password
```

**访问条件：** 需登录；仅浏览器 Cookie 会话，不接受访问令牌

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`ChangePasswordRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `old_password` | string | 是 | — |
| `new_password` | string | 是 | 最短长度：`6`；最长长度：`32` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 列出我的访问令牌

```http
GET /api/auth/tokens
```

**访问条件：** 需登录；仅浏览器 Cookie 会话，不接受访问令牌

只列自己的，**永远不返回明文和 hash**

明文在创建那一次的响应里给出之后就取不回来了，这里只能看到前缀。
用 require_cookie_auth 而不是 get_current_user：令牌不该能管理令牌。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AccessTokenList`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `items` | AccessTokenResponse[] | 是 | — |
| `items[].id` | integer | 是 | — |
| `items[].name` | string | 是 | — |
| `items[].prefix` | string | 是 | — |
| `items[].scope` | string | 否 | 默认：`"student"` |
| `items[].created_at` | string (date-time) | 是 | — |
| `items[].expires_at` | string (date-time) / null | 否 | — |
| `items[].last_used_at` | string (date-time) / null | 否 | — |
| `items[].revoked_at` | string (date-time) / null | 否 | — |
| `max_count` | integer | 是 | — |

[通用认证与错误处理](api)

---

## 创建访问令牌

```http
POST /api/auth/tokens
```

**访问条件：** 需登录；仅浏览器 Cookie 会话，不接受访问令牌

创建一把访问令牌，**明文只在这一个响应里返回**

令牌的权限由 scope 决定：默认 student（和以前一样，只能动自己）；
选 committee 才能看名单、点名、溯源这类班委活儿。实际权限始终取
「scope 与账号真实角色中较低的那个」（见 deps.py 的 _user_from_pat）。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`AccessTokenCreate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `name` | string | 是 | 备注名，用来区分这把令牌是干嘛的；最长长度：`50` |
| `days` | integer | 否 | 有效期天数：30 / 90 / 365，0 表示不限期；默认：`90` |
| `password` | string | 是 | 登录密码，二次确认用 |
| `scope` | string | 否 | 权限范围：student / committee / admin；默认：`"student"`；格式：`^(student&#124;committee&#124;admin)$` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AccessTokenCreated`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `name` | string | 是 | — |
| `token` | string | 是 | — |
| `scope` | string | 否 | 默认：`"student"` |
| `expires_at` | string (date-time) / null | 否 | — |

[通用认证与错误处理](api)

---

## 吊销访问令牌

```http
DELETE /api/auth/tokens/{token_id}
```

**访问条件：** 需登录；仅浏览器 Cookie 会话，不接受访问令牌

只能吊销自己的。

归属条件直接写进查询条件，不做「先按 id 查到再比对 owner」——
后者一旦忘了比对就是水平越权。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `token_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 我的日志

```http
GET /api/auth/my-logs
```

**访问条件：** 需登录

本人自助查看两块，和「系统管理 → 账号管理 → 查日志」共用同一套查询：

- 操作日志：我**作为操作人**留下的记录（发布通知、审核办件、点名……），分页
- 登录与账号操作：我自己的登录 / 改密 / 令牌与钥匙增删 / 二次验证设置，
  最近 7 天，窗口内分页

两块各自独立分页（page / events_page），因为一个是全量历史、一个是 7 天窗口，
共用一个页码会互相打架。

故意不给「被操作记录」（别人对我做了什么）：那是管理员视角。本人看不了
别人对自己账号做过什么，也就少一处能反推出管理员操作的入口。
账号事件只记成功事件，登录失败不记 —— 别人拿错密码试的 IP 不该被看到。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`20`；最小值：`1`；最大值：`200` |
| `events_page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `events_page_size` | query | 否 | integer | 默认：`20`；最小值：`1`；最大值：`200` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`MyLogsResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `operations` | OperationLogListResponse | 是 | — |
| `operations.total` | integer | 是 | — |
| `operations.items` | OperationLogResponse[] | 是 | — |
| `operations.items[].id` | integer | 是 | — |
| `operations.items[].created_at` | string (date-time) / null | 否 | — |
| `operations.items[].operator_no` | string / null | 否 | — |
| `operations.items[].operator_name` | string / null | 否 | — |
| `operations.items[].action` | string / null | 否 | — |
| `operations.items[].target` | string / null | 否 | — |
| `operations.items[].detail` | string / null | 否 | — |
| `operations.items[].ip` | string / null | 否 | — |
| `events` | AccountEventResponse[] | 是 | — |
| `events[].id` | integer | 是 | — |
| `events[].created_at` | string (date-time) / null | 否 | — |
| `events[].event` | string | 是 | — |
| `events[].ip` | string / null | 否 | — |
| `events_total` | integer | 是 | — |
| `events_since` | string (date-time) | 是 | — |

[通用认证与错误处理](api)

---

## 读取我的 Bark 推送设置

```http
GET /api/auth/bark
```

**访问条件：** 需登录

只读自己的，暴露不出别人的设备 key

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 保存或解除 Bark 推送设置

```http
PUT /api/auth/bark
```

**访问条件：** 需登录；仅浏览器 Cookie 会话，不接受访问令牌

传空串即解除绑定（换手机时用）

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`BarkKeyRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `bark_key` | string | 否 | 默认：`""`；最长长度：`128` |
| `auto_read` | boolean / null | 否 | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 发一条测试推送

```http
POST /api/auth/bark/test
```

**访问条件：** 需登录

这里同步发送、如实返回成败

别处都走后台任务（不拖慢接口），但测试推送是用户正盯着看的操作，
需要当场告诉他 key 对不对，所以等结果。

只发库里存的 key，不接受请求体传进来的 —— 否则任何登录用户都能拿这个接口
当「任意 Bark 设备轰炸器」。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 读取我的 PushPlus 设置

```http
GET /api/auth/pushplus
```

**访问条件：** 需登录

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 保存或解除 PushPlus 设置

```http
PUT /api/auth/pushplus
```

**访问条件：** 需登录；仅浏览器 Cookie 会话，不接受访问令牌

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`NotifyTokenRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `token` | string | 否 | PushPlus Token 或 Server酱 SendKey；空 = 解除绑定；默认：`""`；最长长度：`128` |
| `auto_read` | boolean / null | 否 | 推送成功后是否自动标记站内信已读 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 发一条 PushPlus 测试推送

```http
POST /api/auth/pushplus/test
```

**访问条件：** 需登录

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 读取我的 Server酱（Turbo）设置

```http
GET /api/auth/serverchan
```

**访问条件：** 需登录

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 保存或解除 Server酱（Turbo）设置

```http
PUT /api/auth/serverchan
```

**访问条件：** 需登录；仅浏览器 Cookie 会话，不接受访问令牌

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`NotifyTokenRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `token` | string | 否 | PushPlus Token 或 Server酱 SendKey；空 = 解除绑定；默认：`""`；最长长度：`128` |
| `auto_read` | boolean / null | 否 | 推送成功后是否自动标记站内信已读 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 发一条 Server酱（Turbo）测试推送

```http
POST /api/auth/serverchan/test
```

**访问条件：** 需登录

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 读取浏览器通知状态

```http
GET /api/auth/webpush
```

**访问条件：** 需登录

返回订阅所需的公钥，以及本账号已订阅的设备数

公钥是要发到浏览器里去的，不算机密；真正保密的是配套的私钥，
它只躺在服务器的 data/.vapid_private.pem 里，任何接口都不会返回。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 登记浏览器通知订阅

```http
POST /api/auth/webpush/subscribe
```

**访问条件：** 需登录

浏览器订阅后把订阅信息交给后端存下来

同一个 endpoint 再提交一次是**改绑**，不是新增（一台电脑换个人登录走的就是这条路），
所以这个接口是幂等的，前端可以放心重复调用。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`WebPushSubscribeRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `endpoint` | string | 是 | 最长长度：`500` |
| `keys` | WebPushKeysRequest | 是 | — |
| `keys.p256dh` | string | 是 | 最长长度：`200` |
| `keys.auth` | string | 是 | 最长长度：`64` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 解除浏览器通知订阅

```http
POST /api/auth/webpush/unsubscribe
```

**访问条件：** 需登录

只删自己名下的那条，传别人的 endpoint 进来也删不掉

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`WebPushUnsubscribeRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `endpoint` | string | 是 | 最长长度：`500` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 发一条测试通知到自己的浏览器

```http
POST /api/auth/webpush/test
```

**访问条件：** 需登录

同步发送、如实返回成败（和 Bark 测试推送一个思路）

只发库里当前账号的订阅，不接受请求体传 endpoint —— 否则任何登录用户
都能拿这个接口当「任意设备轰炸器」。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 读取我的自定义 webhook 设置

```http
GET /api/auth/webhook
```

**访问条件：** 需登录

只读自己的。别人的地址读不到 —— 那里面通常内嵌着密钥

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 保存自定义 webhook 设置

```http
PUT /api/auth/webhook
```

**访问条件：** 需登录；仅浏览器 Cookie 会话，不接受访问令牌

只做本地校验后落库，**不发起任何网络请求**

早先打算「保存时顺便测一下，测不通就不给存」，那是错的：不少接收端会校验签名
或固定字段，对测试包直接回 401 —— 于是配置明明是对的，用户却永远存不上，
只能反复改一个没问题的地方。改成一保存就落库、测试走单独的 /test 端点，
用法和 Bark 完全一致；前端「发送测试」按钮是「先保存再发」，用户看到的一样。

「发不发」看 data.enabled，「发到哪」看 data.url。地址非空时完整校验一遍：
形态 + **域名解析出来的每个 IP 都必须是公网**。校验失败返回 400 带一句能直接
显示给用户的原因。

地址为空时强制归一成关闭：webhook 没有「学生档案邮箱」那种回退地址，空着地址
还开着开关就是个永远发不出去的状态，留在库里只会让人下次打开设置页时困惑。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`WebhookSettingRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `url` | string | 否 | 要 POST 过去的 https 地址；空 = 没配地址；默认：`""`；最长长度：`500` |
| `template` | string | 否 | 请求体 JSON 模板；空 = 用内置默认模板；默认：`""` |
| `headers` | string | 否 | 自定义请求头 JSON 对象；空 = 不带额外请求头；默认：`""` |
| `enabled` | boolean / null | 否 | 是否往这个地址发通知；不传 = 沿用旧规则 |
| `auto_read` | boolean / null | 否 | webhook 推送成功后是否自动标记站内信已读 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 往我配置的地址发一条测试通知

```http
POST /api/auth/webhook/test
```

**访问条件：** 需登录

同步发送、如实返回成败（同 Bark / 浏览器推送的测试端点）

**只发库里已经存好的地址，不接受请求体传 URL** —— 否则任何登录用户都能拿这个
接口当「任意地址 POST 器」，整套 SSRF 防护就从这儿被绕过去了。

**不看开关**：测试是「验证这个地址配得对不对」，和「现在要不要收通知」是两件事。
关着的时候也该能测，不然用户只能先开、收到一堆通知，才发现地址是错的。
但管理员在全局关闭了 Webhook 渠道时，测试同样会被拒绝。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 读取我的邮件通知设置

```http
GET /api/auth/email-notify
```

**访问条件：** 需登录

default_email 是学生档案里**可用**的邮箱，给前端显示「留空就用 xxx」，只回可用的。

域外账号没有学生记录，也是空串 —— 前端据 is_external 换成「得自己填一个」
（它压根没有档案可以回退）。**这里只读，不写。**

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 保存我的邮件通知设置

```http
PUT /api/auth/email-notify
```

**访问条件：** 需登录；仅浏览器 Cookie 会话，不接受访问令牌

**只写 users 表，绝不回写 students**

这也是「地址覆盖值放在 users 而不是复用 students.email」的原因：学生档案只能
由「基本信息 → 修改」那条审批流改，从表结构上就杜绝了「在这里顺手把档案改了」。
页面上的说明文案和这一点必须对得上。

管理员还没配 SMTP 时也允许保存 —— 等他配好就立即生效，不用麻烦用户再来一次。
但接口会如实说明现在开了也收不到，前端那边整块也是置灰的。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`EmailNotifyRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `email` | string | 否 | 收通知的邮箱；空 = 用学生档案邮箱；默认：`""`；最长长度：`100` |
| `enabled` | boolean | 否 | 是否接收通知邮件；默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 给我自己发一封测试邮件

```http
POST /api/auth/email-notify/test
```

**访问条件：** 需登录

同步发送、如实返回成败

**只发给当前账号自己的地址，不接受请求体传地址** —— 否则这就成了一个
人人可用的发信接口：可以拿它伪造出发自本站的邮件去轰炸别人，
而我们域名的 SPF 记录还会替这些信背书。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)
