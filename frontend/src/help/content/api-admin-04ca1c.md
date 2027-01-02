# API · 系统管理

[返回 API 总览](api) · 48 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 账号列表

```http
GET /api/admin/users
```

**访问条件：** 管理员

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AdminUserResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].student_no` | string | 是 | — |
| `[].name` | string | 是 | — |
| `[].role` | string | 是 | — |
| `[].must_change_password` | boolean | 是 | — |
| `[].is_external` | boolean | 否 | 默认：`false` |
| `[].has_id_card` | boolean | 是 | — |
| `[].has_avatar` | boolean | 否 | 默认：`false` |
| `[].has_sign_photo` | boolean | 否 | 默认：`false` |
| `[].last_login_at` | string (date-time) / null | 否 | — |
| `[].last_login_ip` | string / null | 否 | — |
| `[].is_frozen` | boolean | 否 | 默认：`false` |
| `[].two_factor_method` | string | 否 | 默认：`""` |
| `[].is_league_member` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 设置角色

```http
PUT /api/admin/users/{student_no}/role
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_no` | path | 是 | string | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`RoleUpdateRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `role` | string | 是 | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 重置密码

```http
POST /api/admin/users/{student_no}/reset-password
```

**访问条件：** 管理员

两种账号，两种重置方式：

- 学生账号：重置成「身份证号后 6 位」并重新要求首次登录改密。
  没有身份证号的退回学号后 6 位，那种情况下接口会把密码回带给管理员，
  好让管理员转告学生（学号后 6 位本来就不是秘密）。
  这里会忽略请求体里的密码 —— 学生账号不允许管理员指定密码。
- 域外账号：没有身份证号可依据，由管理员在请求体里直接指定新密码，
  设完即可用、不再要求首次登录改密。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_no` | path | 是 | string | — |

### 请求体

媒体类型：`application/json`；请求体可省略。

模型：`ResetPasswordRequest / null`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `password` | string / null | 否 | 域外账号的新密码 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ResetPasswordResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `message` | string | 是 | — |
| `password` | string / null | 否 | — |
| `fallback` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 冻结账号

```http
POST /api/admin/users/{student_no}/freeze
```

**访问条件：** 管理员

冻结学生账号和域外账号都行（_get_user 不区分类别）

不需要额外判断「是不是最后一个未冻结的管理员」——下面那道「不能冻自己」
已经把它盖住了，理由是：
  调用者此刻**必定是未冻结的管理员**（admin_required 查的是库里的实时角色，
   冻结的账号在 get_current_user 里就被 401 挡掉，根本进不到这个函数），
  而它冻不了自己，所以冻完任何一个目标之后，系统里至少还剩它这一个
   未冻结管理员。目标不是自己、又是个管理员时，未冻结管理员必然 ≥ 2 个，
  「冻完就没管理员了」这种情况不可能出现。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_no` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 解冻账号

```http
POST /api/admin/users/{student_no}/unfreeze
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_no` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 清除该账号的全部通行密钥

```http
DELETE /api/admin/users/{student_no}/passkeys
```

**访问条件：** 管理员

换手机、丢了手机又没开云同步时的退路：清掉之后用密码登录即可

只删通行密钥，不动密码、不踢会话 —— 通行密钥是「多一种进门方式」，
清掉它不会让正在用的人掉线，也不会让账号失去密码登录能力。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_no` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 清除该账号的二次验证

```http
DELETE /api/admin/users/{student_no}/2fa
```

**访问条件：** 管理员

手机丢了、验证器又没备份恢复码时的退路：关掉之后用密码登录即可

只清二次验证相关的数据，不动密码、不踢会话 —— 和清除通行密钥同理，
这是「少一道门槛」，不是「让账号下线」。
待确认的开启挑战和正在等待校验的登录挑战一并删掉：留着的话，
用户下一次输入的码会因为「设置已变化」被拒，反而更困惑。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_no` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 看某个学生的访问令牌（仅管理员）

```http
GET /api/admin/users/{student_no}/tokens
```

**访问条件：** 管理员

管理员视角的令牌清单：谁有几把、哪把还在用、权限多大

学生自己那页只能看自己的，出了问题管理员需要一个能查的地方 —— 但这里
**只给元信息**：明文签名完就取不回来，hash 更不该出网。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_no` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 吊销某个学生的一把令牌（仅管理员）

```http
DELETE /api/admin/users/{student_no}/tokens/{token_id}
```

**访问条件：** 管理员

只吊销这一把。学生自己的正常脚本不该跟着陪葬

「吊销所有会话」那种一刀切留给泄密应急；这里针对的是「就这一把不太对」。
属于别的账号的 id 一律 404，不告诉试探的人「这把存在，只是不归你管」。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_no` | path | 是 | string | — |
| `token_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 吊销该账号的所有会话

```http
POST /api/admin/users/{student_no}/revoke-sessions
```

**访问条件：** 管理员

把这个账号在所有设备上的登录一次性踢掉，但**不禁止它重新登录**

用途是「密码可能泄露了，先把所有设备登出」这类不想停用账号的场合。
和冻结的区别：冻结是禁止登录（is_frozen），这个是允许登录、只让已签发的 cookie 作废。

会话是签名 Cookie、服务端没有会话表，所以这里不是去删什么记录，而是把
session_epoch +1；deps.get_current_user 每次请求拿 cookie 里的代次和这一列比对，
对不上的下一个请求就 401。全部设备一起生效，不用挨个通知。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_no` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 某个账号的日志

```http
GET /api/admin/users/{student_no}/logs
```

**访问条件：** 管理员

三块内容：

- 操作日志：这个账号**作为操作人**留下的全部记录，分页
- 被操作记录：这个账号**作为操作对象**的记录（别人重置他的密码、改他的
  角色、改他的学生信息、审批他的申请……），分页
- 账号事件：这个账号最近 7 天的登录 / 自行改密

事件那块只能查到本功能上线之后 —— 之前这两种行为压根没入库，
不存在的历史补不回来（不是漏查，是从来没有）。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_no` | path | 是 | string | — |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`20`；最小值：`1`；最大值：`200` |
| `target_page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `target_page_size` | query | 否 | integer | 默认：`20`；最小值：`1`；最大值：`200` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AdminUserLogsResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `student_no` | string | 是 | — |
| `name` | string | 是 | — |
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
| `targeted` | OperationLogListResponse | 是 | — |
| `targeted.total` | integer | 是 | — |
| `targeted.items` | OperationLogResponse[] | 是 | — |
| `targeted.items[].id` | integer | 是 | — |
| `targeted.items[].created_at` | string (date-time) / null | 否 | — |
| `targeted.items[].operator_no` | string / null | 否 | — |
| `targeted.items[].operator_name` | string / null | 否 | — |
| `targeted.items[].action` | string / null | 否 | — |
| `targeted.items[].target` | string / null | 否 | — |
| `targeted.items[].detail` | string / null | 否 | — |
| `targeted.items[].ip` | string / null | 否 | — |
| `events` | AccountEventResponse[] | 是 | — |
| `events[].id` | integer | 是 | — |
| `events[].created_at` | string (date-time) / null | 否 | — |
| `events[].event` | string | 是 | — |
| `events[].ip` | string / null | 否 | — |
| `events_total` | integer | 是 | — |
| `events_since` | string (date-time) | 是 | — |

[通用认证与错误处理](api)

---

## 新建域外账号

```http
POST /api/admin/external-users
```

**访问条件：** 管理员

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_create_external_user_api_admin_external_users_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `login_name` | string | 是 | 登录名（就是登录时填在学号那一栏的东西） |
| `display_name` | string | 是 | 展示用户名（姓名、水印都用它） |
| `password` | string | 是 | 初始密码 |
| `role` | string | 否 | 等效权限；默认：`"student"` |
| `avatar` | string / null | 否 | 头像，可选 |
| `sign_photo` | string / null | 否 | 签字图，可选 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 修改域外账号

```http
PUT /api/admin/external-users/{login_name}
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `login_name` | path | 是 | string | — |

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_update_external_user_api_admin_external_users__login_name__put`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `display_name` | string | 是 | — |
| `role` | string | 是 | — |
| `remove_avatar` | boolean | 否 | 是否删掉现有头像；默认：`false` |
| `avatar` | string / null | 否 | 新头像，可选；传了就换掉旧的 |
| `remove_sign_photo` | boolean | 否 | 是否删掉现有签字图；默认：`false` |
| `sign_photo` | string / null | 否 | 新签字图，可选；传了就换掉旧的 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 删除域外账号

```http
DELETE /api/admin/external-users/{login_name}
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `login_name` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 取域外账号的签字图（仅管理员）

```http
GET /api/admin/external-users/{login_name}/sign-photo
```

**访问条件：** 管理员

域外账号的签字图**只有管理员能取**

域外账号本人、学生、班委一律 403（admin_required 就挡住了）—— 签字是审批落款
用的，不拿去给谁看。地址固定而图会随替换改变，所以 no-store，绝不能缓存。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `login_name` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 操作日志

```http
GET /api/admin/logs
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `operator` | query | 否 | string / null | 按操作人姓名或学号模糊搜索 |
| `action` | query | 否 | string / null | 按动作模糊搜索 |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`50`；最小值：`1`；最大值：`200` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`OperationLogListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `items` | OperationLogResponse[] | 是 | — |
| `items[].id` | integer | 是 | — |
| `items[].created_at` | string (date-time) / null | 否 | — |
| `items[].operator_no` | string / null | 否 | — |
| `items[].operator_name` | string / null | 否 | — |
| `items[].action` | string / null | 否 | — |
| `items[].target` | string / null | 否 | — |
| `items[].detail` | string / null | 否 | — |
| `items[].ip` | string / null | 否 | — |

[通用认证与错误处理](api)

---

## 清空操作日志

```http
DELETE /api/admin/logs
```

**访问条件：** 管理员

删除全部操作日志，**然后补一条「清空了日志」**

清空本身也是要留痕的动作 —— 否则日志突然变空之后谁也说不清是清过、
还是库出问题了。清掉了多少条写进 detail，两次清空之间对得上账。

顺序是先删后写，`query.delete()` 是立即执行的批量删除（不是挂到 flush 上），
所以补的那条不会被自己删掉。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 封禁中的 IP 列表

```http
GET /api/admin/ip-bans
```

**访问条件：** 管理员

只列**生效中**的封禁（过期行在 SQL 里过滤掉）。

过期行留在表里不清：清的理由只有「列表好看」，
而清的动作要么放在 GET 里（写库还忘了 commit 就静默无效，没人会注意），
要么加一堆定时任务。启动时 purge 一次已经够，平时让它们躺着不影响任何判定。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `target` | query | 否 | string / null | 按 IP 或网段模糊搜索 |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`50`；最小值：`1`；最大值：`200` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`IpBanListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `items` | IpBanResponse[] | 是 | — |
| `items[].id` | integer | 是 | — |
| `items[].target` | string | 是 | — |
| `items[].reason` | string / null | 否 | — |
| `items[].is_manual` | boolean | 是 | — |
| `items[].created_at` | string (date-time) / null | 否 | — |
| `items[].expires_at` | string (date-time) / null | 否 | — |
| `items[].operator_no` | string / null | 否 | — |
| `items[].operator_name` | string / null | 否 | — |
| `self_ip` | string / null | 否 | — |

[通用认证与错误处理](api)

---

## 手动封禁 IP 或网段

```http
POST /api/admin/ip-bans
```

**访问条件：** 管理员

手动封禁。三步校验的顺序是有讲究的，别调换（见下面每条的理由）。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`IpBanRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `target` | string | 是 | IP 或 CIDR 网段，如 203.0.113.9 或 203.0.113.0/24 |
| `minutes` | integer / null | 否 | 封禁分钟数，留空表示永久（上限 10 年） |
| `reason` | string | 否 | 封禁原因；默认：`""`；最长长度：`200` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 令牌限流现状（仅管理员）

```http
GET /api/admin/rate-limits
```

**访问条件：** 管理员

当前这一分钟内，哪些令牌 / 哪些来源 IP 已经被限流计数占了多少

**这不是封禁**：令牌限速是 60 秒固定窗口，过窗自动恢复，没有「解除」这个动作，
也不进 ip_bans 表。后台把它和封禁分开显示，免得有人以为需要手动解封。

令牌条目在这里补上「谁的、什么权限」以及当前有效/已吊销/已过期状态，
后台据此提供直接吊销；IP 条目标注是否已进持久封禁区（含网段命中）以及
是否当前管理员自己的 IP。IP 维度统计全部令牌请求，包含无效令牌的 401 等状态。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 清零令牌限流计数（仅管理员）

```http
POST /api/admin/rate-limits/reset
```

**访问条件：** 管理员

窗口本来只有 60 秒，一般用不着；留着是为了「改了上限想立刻生效」这种场合

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 解除 IP 封禁

```http
DELETE /api/admin/ip-bans/{ban_id}
```

**访问条件：** 管理员

按主键解封。

接口参数用自增 id 而不是 target：IPv6 和网段里的 / : % 在 URL 路径里
都要转义，转完还可能被中间层还原错，踩一次很难查。前端列表里本来就有 id。

解封后必须清掉内存里的失败计数，否则该 IP 下次输错一次立刻又被自动封，
管理员会以为「解封没生效」。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `ban_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 资料列表（管理员用）

```http
GET /api/admin/resources
```

**访问条件：** 管理员

返回所有资料条目，不分组，按分类+排序。
管理界面用，方便做拖拽排序和增删改。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 上传新资料

```http
POST /api/admin/resources
```

**访问条件：** 管理员

上传一个新资料到指定分类

文件存到 data/downloads/，文件名用 UUID 前缀（防路径穿越和重名覆盖）。

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_upload_resource_api_admin_resources_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `name` | string | 是 | 显示名称；最短长度：`1`；最长长度：`200` |
| `category` | string | 是 | 分类名称；最短长度：`1`；最长长度：`50` |
| `file` | string | 是 | 资料文件 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 修改资料信息

```http
PUT /api/admin/resources/{resource_id}
```

**访问条件：** 管理员

只改名称和/或分类，不改文件本身

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `resource_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/x-www-form-urlencoded`；请求体可省略。

模型：`Body_update_resource_api_api_admin_resources__resource_id__put`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `name` | string | 否 | 新的显示名称；最长长度：`200` |
| `category` | string | 否 | 新的分类；最长长度：`50` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 删除资料

```http
DELETE /api/admin/resources/{resource_id}
```

**访问条件：** 管理员

同时删除数据库记录和磁盘文件。不可恢复。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `resource_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 调整资料分类的展示顺序

```http
PUT /api/admin/resources/categories/order
```

**访问条件：** 管理员

按给定顺序显示分类（数组顺序即页面顺序）

只影响「分类之间」的先后；分类里的资料顺序仍由 /resources/reorder/{category} 管。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`string[]`。表中嵌套字段的必需性以所属对象存在为前提。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 重排某分类下的资料顺序

```http
PUT /api/admin/resources/reorder/{category}
```

**访问条件：** 管理员

按给定的 ID 列表重排某个分类内的资料顺序

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `category` | path | 是 | string | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`integer[]`。表中嵌套字段的必需性以所属对象存在为前提。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 资料分享外链列表（管理员）

```http
GET /api/admin/resource-shares
```

**访问条件：** 管理员

全部资料外链：创建人、创建时间、有效期、经链接的下载次数、最近下载时间

按创建时间倒序，新的在最上面。过期 / 已吊销的行照样返回 ——
管理员要看的是「我分享过什么」，不是「还有哪些能用」。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 吊销资料分享外链

```http
POST /api/admin/resource-shares/{link_id}/revoke
```

**访问条件：** 管理员

立刻让一条外链失效。已下载的文件收不回来，但链接此后打不开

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

## 文件访问日志（查看/下载）

```http
GET /api/admin/file-access-logs
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `user` | query | 否 | string / null | 按访问人姓名或学号模糊搜索 |
| `file` | query | 否 | string / null | 按文件标题模糊搜索 |
| `action` | query | 否 | string / null | 按动作筛选：view / download，留空=全部 |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`50`；最小值：`1`；最大值：`200` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`FileAccessLogListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `items` | FileAccessLogResponse[] | 是 | — |
| `items[].id` | integer | 是 | — |
| `items[].created_at` | string (date-time) / null | 否 | — |
| `items[].user_no` | string / null | 否 | — |
| `items[].user_name` | string / null | 否 | — |
| `items[].source` | string / null | 否 | — |
| `items[].file_id` | integer / null | 否 | — |
| `items[].file_title` | string / null | 否 | — |
| `items[].action` | string / null | 否 | — |
| `items[].ip` | string / null | 否 | — |

[通用认证与错误处理](api)

---

## 从 PDF 中提取不可见水印（溯源）

```http
POST /api/admin/file-access-logs/extract
```

**访问条件：** 班委及以上

上传一份 PDF，提取里面的不可见水印令牌，解析出下载人、时间、文件信息

口径：系统直接发出去的裸 PDF 一律带这层水印（成品证明与依据、请假审批表与证明材料、
通行证 / 承诺书 / 行驶证、选票与计票报告、导出文件、收集答卷附件、学生备注附件）。
例外是本来就公开的东西：通知附件、资料下载、公开公告，以及反馈附件 —— 那些谁都
拿得到，打水印没有溯源意义。令牌里的来源段决定 file_id 指哪张表（各表 id 都从 1
开始，必然撞号）：ann = 公告文件、exp = 导出文件、lea = 请假审批表、lep = 请假
证明材料、evpa = 通行证申请表、evpc = 使用承诺书、evl = 行驶证、evcp = 行驶证复印件、pvb = 选票、
pvt = 计票报告、crt = 证明（成品与依据/范本）、col = 收集答卷附件、
sra = 学生备注附件。

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_extract_watermark_from_pdf_api_admin_file_access_logs_extract_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `file` | string | 是 | 待提取水印的 PDF 文件 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`WatermarkExtractResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `found` | boolean | 是 | — |
| `token` | string / null | 否 | — |
| `file_id` | integer / null | 否 | — |
| `user_no` | string / null | 否 | — |
| `user_name` | string / null | 否 | — |
| `file_title` | string / null | 否 | — |
| `accessed_at` | string (date-time) / null | 否 | — |
| `source_type` | string / null | 否 | — |
| `export_type` | string / null | 否 | — |
| `export_scope` | string / null | 否 | — |
| `export_status` | string / null | 否 | — |
| `export_reviewer` | string / null | 否 | — |
| `action` | string / null | 否 | — |
| `ip` | string / null | 否 | — |
| `log_matched` | boolean | 否 | 默认：`false` |
| `file_deleted` | boolean | 否 | 默认：`false` |
| `verify_error` | string | 否 | 默认：`""` |
| `candidates` | object[] | 否 | — |
| `message` | string / null | 否 | — |

[通用认证与错误处理](api)

---

## 按校验码调出材料应有的样子（仅管理员）

```http
GET /api/admin/code-lookup
```

**访问条件：** 班委及以上

输码查记录：这串码指向的那份材料，本来应该长什么样

纸质件没法重算摘要，只能反过来查库 —— 拿着手里的纸对着屏幕上的记录逐项
核：名称、当事人、勾选、章上几个数、日期都对得上，就说明纸上的字没人动过。
办件成品（请假审批表 / 电动车申请表 / 承诺书）补过签字或意见后，旧码也认可，
返回里 outdated 标出它是否已不是当前版本，changes 是相对当前版本的改动摘要。
证明开具、报送盖章的上传 PDF 成品按文件分别核对，仅管理员可查询；已移除的文件
仍可查询原记录并提示缺失，不会转而显示同一申请中的另一份成品。
点名与签到的签字记录同样仅管理员可核对，状态、签字图、成员或纸面日期变化后生成新版本。

只给元信息，「应有的样子」另外走 `/code-lookup/pdf`。

**返回里的 label / pdf_label 是给界面直接显示的名字**（「选票」「计票报告」，
「票面」「报告」）。前端不按 kind 写死文案：以后新增一种印了校验码的材料，
在这里给上这两个词就行，页面不用改。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `code` | query | 是 | string | 材料上的校验码（票面章／报告落款／办件成品页脚） |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 按校验码取「应有材料」（仅管理员）

```http
GET /api/admin/code-lookup/pdf
```

**访问条件：** 班委及以上

把码指向的那张票／那份报告／那份办件成品拿出来，和手里的纸逐项对

选票是按数据库记录重排的一份：勾选、章上四数、票名、日期与原件一致，
但**不印「导出自…导出时间」那行** —— 那是当时导出人的信息，纸上有、
重排的副本里没有，印上反而让人以为哪里不对。
计票报告直接给存档原件（每场只生成一次、生成即落盘），逐字一致。
办件成品按当前库里的签字、意见生成当前版本（旧码查到的也是当前版本，带当前码）；
已撤销的仍会生成，但页面中央盖一枚可见的「已撤销」标记，避免被当成现行材料。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `code` | query | 是 | string | 材料上的校验码（票面章／报告落款／办件成品页脚） |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 学生数据体检（仅管理员）

```http
GET /api/admin/data-health
```

**访问条件：** 管理员

把学生表里的脏数据逐项查出来（只报告，不改数据）

每次都全表扫一遍，不缓存也不落库：一个班几十人，查询本身就是毫秒级，
而「上次体检是什么时候」这种状态一旦存下来就得考虑失效。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`DataHealthResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `checked_at` | string (date-time) | 是 | — |
| `total_students` | integer | 是 | — |
| `groups` | DataHealthGroup[] | 是 | — |
| `groups[].key` | string | 是 | — |
| `groups[].label` | string | 是 | — |
| `groups[].level` | string | 是 | — |
| `groups[].items` | DataHealthItem[] | 是 | — |
| `groups[].items[].id` | integer / null | 否 | — |
| `groups[].items[].student_no` | string / null | 否 | — |
| `groups[].items[].name` | string / null | 否 | — |
| `groups[].items[].subject` | string / null | 否 | — |
| `groups[].items[].reason` | string | 是 | — |
| `groups[].items[].domain` | string / null | 否 | — |
| `groups[].items[].file` | string / null | 否 | — |
| `groups[].items[].size` | integer / null | 否 | — |
| `groups[].can_cleanup` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 清理孤儿文件（仅管理员）

```http
POST /api/admin/data-health/orphans/cleanup
```

**访问条件：** 管理员

删掉「磁盘上有、数据库没有任何记录指向」的文件

**只删文件，不删数据库记录**：这些文件没有任何记录引用，删掉不会让任何页面
变成 404。反过来、「登记了但文件丢失」只报告、不尝试修复 —— 该补哪一份
得由人决定。删除前会重新算一遍引用，1 小时内新写的文件一律不动。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`OrphanCleanupRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `domains` | string[] / null | 否 | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`OrphanCleanupResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `message` | string | 是 | — |
| `deleted` | integer | 是 | — |
| `freed_bytes` | integer | 是 | — |
| `failed` | integer | 是 | — |
| `by_domain` | OrphanCleanupDomain[] | 否 | — |
| `by_domain[].domain` | string | 是 | — |
| `by_domain[].label` | string | 是 | — |
| `by_domain[].deleted` | integer | 是 | — |
| `by_domain[].freed_bytes` | integer | 是 | — |
| `skipped_domains` | string[] | 否 | — |

[通用认证与错误处理](api)

---

## 「关于班级」页的配置（仅管理员）

```http
GET /api/admin/about
```

**访问条件：** 管理员

班级简介、任职表开关与顺序

members 已经按保存的顺序排好：前端照着这个顺序显示，用上下箭头调整完
把整串学号交回来就行，不需要它自己再排一次。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AboutAdminResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `intro_enabled` | boolean | 是 | — |
| `intro_markdown` | string | 是 | — |
| `roster_enabled` | boolean | 是 | — |
| `order` | string[] | 否 | — |
| `members` | AboutMember[] | 否 | — |
| `members[].student_no` | string | 是 | — |
| `members[].name` | string | 是 | — |
| `members[].position` | string | 是 | — |

[通用认证与错误处理](api)

---

## 保存「关于班级」页的配置（仅管理员）

```http
PUT /api/admin/about
```

**访问条件：** 管理员

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`AboutSettingsUpdate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `intro_enabled` | boolean | 否 | 默认：`false` |
| `intro_markdown` | string | 否 | 默认：`""` |
| `roster_enabled` | boolean | 否 | 默认：`true` |
| `order` | string[] | 否 | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 首页天气横幅配置（仅管理员）

```http
GET /api/admin/weather-banner
```

**访问条件：** 管理员

广播横幅：和「个人天气提醒」共用同一套判断，只是受众是所有人

preview_active / preview_lines 是按**当前**预报算出来的结果 ——
管理员改完保存就能知道「今天到底会不会冒出来」，不用等明天早上。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`WeatherBannerResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `name` | string | 否 | 默认：`""` |
| `lat` | number / null | 否 | — |
| `lng` | number / null | 否 | — |
| `site_url` | string | 否 | 默认：`""` |
| `notify_interval_minutes` | integer | 否 | 默认：`10` |
| `source` | string | 否 | 默认：`"open_meteo"` |
| `source_label` | string | 否 | 默认：`"Open-Meteo"` |
| `qweather_key` | string | 否 | 默认：`""` |
| `qweather_key_set` | boolean | 否 | 默认：`false` |
| `qweather_host` | string | 否 | 默认：`""` |
| `enabled` | boolean | 是 | — |
| `conditions` | string[] | 是 | — |
| `rain_threshold` | integer | 是 | — |
| `heat_threshold` | integer | 是 | — |
| `cold_threshold` | integer | 是 | — |
| `wind_threshold` | integer | 是 | — |
| `window` | string | 是 | — |
| `quiet_start` | integer | 否 | 默认：`22` |
| `quiet_end` | integer | 否 | 默认：`7` |
| `available_conditions` | WeatherNotifyOption[] | 否 | — |
| `available_conditions[].code` | string | 是 | — |
| `available_conditions[].label` | string | 是 | — |
| `windows` | WeatherNotifyOption[] | 否 | — |
| `windows[].code` | string | 是 | — |
| `windows[].label` | string | 是 | — |
| `preview_active` | boolean | 否 | 默认：`false` |
| `preview_lines` | string[] | 否 | — |

[通用认证与错误处理](api)

---

## 保存首页天气横幅配置（仅管理员）

```http
PUT /api/admin/weather-banner
```

**访问条件：** 管理员

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`WeatherBannerSettingsUpdate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `name` | string | 否 | 天气卡显示的地点名称；默认：`""`；最长长度：`100` |
| `lat` | number / null | 否 | 纬度；与 lng 同时给 |
| `lng` | number / null | 否 | 经度；与 lat 同时给 |
| `site_url` | string | 否 | 天气卡跳转的网站，空=不可点；默认：`""`；最长长度：`500` |
| `notify_interval_minutes` | integer | 否 | 天气巡检间隔（分钟，1–1440）；默认：`10` |
| `source` | string | 否 | 数据源：open_meteo（默认）/ qweather（和风天气）；默认：`"open_meteo"` |
| `qweather_key` | string | 否 | 和风天气 API Key；选 qweather 时必填；默认：`""`；最长长度：`200` |
| `qweather_host` | string | 否 | 和风 API Host，留空用 devapi.qweather.com；默认：`""`；最长长度：`200` |
| `enabled` | boolean | 否 | 默认：`false` |
| `conditions` | string[] | 否 | — |
| `rain_threshold` | integer | 否 | 默认：`60` |
| `heat_threshold` | integer | 否 | 默认：`35` |
| `cold_threshold` | integer | 否 | 默认：`0` |
| `wind_threshold` | integer | 否 | 默认：`39` |
| `window` | string | 否 | 默认：`"today"` |
| `quiet_start` | integer | 否 | 默认：`22` |
| `quiet_end` | integer | 否 | 默认：`7` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 运行时配置（仅管理员）

```http
GET /api/admin/ops/config
```

**访问条件：** 管理员

当前所有运行时配置：分组、生效值、值是从哪来的（库 / 环境变量 / 默认）

顺带把库里的值同步进本进程 —— 多个实例部署时，管理员打开这一页就能让
当前实例立刻用上别处保存的配置（平时由中间件每分钟自己回查一次）。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`OpsConfigResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `groups` | string[] | 是 | — |
| `fields` | OpsConfigField[] | 是 | — |
| `fields[].key` | string | 是 | — |
| `fields[].label` | string | 是 | — |
| `fields[].group` | string | 是 | — |
| `fields[].kind` | string | 是 | — |
| `fields[].help` | string | 否 | 默认：`""` |
| `fields[].choices` | string[] | 否 | — |
| `fields[].min` | integer / null | 否 | — |
| `fields[].max` | integer / null | 否 | — |
| `fields[].value` | string | 否 | 默认：`""` |
| `fields[].source` | string | 否 | 默认：`"default"` |
| `fields[].updated_at` | string (date-time) / null | 否 | — |
| `fields[].updated_by_name` | string | 否 | 默认：`""` |
| `env_only` | OpsEnvOnly[] | 是 | — |
| `env_only[].keys` | string | 是 | — |
| `env_only[].label` | string | 是 | — |
| `env_only[].reason` | string | 是 | — |
| `version` | OpsVersionInfo | 是 | — |
| `version.app_version` | string | 是 | — |
| `version.app_name` | string | 是 | — |

[通用认证与错误处理](api)

---

## 保存运行时配置（仅管理员）

```http
PUT /api/admin/ops/config
```

**访问条件：** 管理员

只改传上来的项；空串表示清除覆盖、回落到环境变量

校验不通过时整批不落库（先校验再写），避免一半生效一半没生效。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`OpsConfigUpdate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `values` | object | 否 | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`OpsConfigSaved`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `message` | string | 是 | — |
| `changed` | string[] | 是 | — |

[通用认证与错误处理](api)

---

## 消息通知全局设置与统计（仅管理员）

```http
GET /api/admin/notify-settings
```

**访问条件：** 管理员

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`NotifySettingsResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `email` | NotifyEmailStats | 是 | — |
| `email.enabled` | boolean | 是 | — |
| `email.enabled_users` | integer | 是 | — |
| `email.total_users` | integer | 是 | — |
| `email.smtp_enabled` | boolean | 否 | 默认：`false` |
| `bark` | NotifyChannelStats | 是 | — |
| `bark.enabled` | boolean | 是 | — |
| `bark.enabled_users` | integer | 是 | — |
| `bark.total_users` | integer | 是 | — |
| `webhook` | NotifyWebhookStats | 是 | — |
| `webhook.enabled` | boolean | 是 | — |
| `webhook.enabled_users` | integer | 是 | — |
| `webhook.total_users` | integer | 是 | — |
| `webhook.domains` | string | 否 | 默认：`""` |
| `webhook.global_url` | string | 否 | 默认：`""` |
| `webhook.global_template` | string | 否 | 默认：`""` |
| `webhook.global_headers` | string | 否 | 默认：`""` |
| `webhook.default_global_template` | string | 否 | 默认：`""` |
| `webhook.placeholders` | string[] | 否 | — |
| `pushplus` | NotifyChannelStats | 是 | — |
| `pushplus.enabled` | boolean | 是 | — |
| `pushplus.enabled_users` | integer | 是 | — |
| `pushplus.total_users` | integer | 是 | — |
| `serverchan` | NotifyChannelStats | 是 | — |
| `serverchan.enabled` | boolean | 是 | — |
| `serverchan.enabled_users` | integer | 是 | — |
| `serverchan.total_users` | integer | 是 | — |
| `weather` | NotifyWeatherStats | 是 | — |
| `weather.enabled` | boolean | 是 | — |
| `weather.enabled_users` | integer | 是 | — |
| `weather.total_users` | integer | 是 | — |
| `weather.defaults` | NotifyWeatherDefaults | 是 | — |
| `weather.defaults.conditions` | string[] | 否 | — |
| `weather.defaults.rain_threshold` | integer | 否 | 默认：`60` |
| `weather.defaults.heat_threshold` | integer | 否 | 默认：`35` |
| `weather.defaults.cold_threshold` | integer | 否 | 默认：`0` |
| `weather.defaults.wind_threshold` | integer | 否 | 默认：`39` |
| `weather.defaults.window` | string | 否 | 默认：`"tomorrow"` |
| `weather.defaults.quiet_start` | integer | 否 | 默认：`22` |
| `weather.defaults.quiet_end` | integer | 否 | 默认：`7` |
| `weather.available_conditions` | WeatherNotifyOption[] | 否 | — |
| `weather.available_conditions[].code` | string | 是 | — |
| `weather.available_conditions[].label` | string | 是 | — |
| `weather.windows` | WeatherNotifyOption[] | 否 | — |
| `weather.windows[].code` | string | 是 | — |
| `weather.windows[].label` | string | 是 | — |
| `browser` | NotifyBrowserStats | 是 | — |
| `browser.enabled_users` | integer | 是 | — |
| `browser.subscriptions` | integer | 是 | — |
| `browser.total_users` | integer | 是 | — |

[通用认证与错误处理](api)

---

## 保存消息通知全局设置（仅管理员）

```http
PUT /api/admin/notify-settings
```

**访问条件：** 管理员

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`NotifySettingsUpdate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `email_enabled` | boolean | 否 | 默认：`true` |
| `bark_enabled` | boolean | 否 | 默认：`true` |
| `webhook_enabled` | boolean | 否 | 默认：`true` |
| `pushplus_enabled` | boolean | 否 | 默认：`true` |
| `serverchan_enabled` | boolean | 否 | 默认：`true` |
| `weather_enabled` | boolean | 否 | 默认：`true` |
| `webhook_domains` | string | 否 | 默认：`""` |
| `global_webhook_url` | string | 否 | 默认：`""` |
| `global_webhook_template` | string | 否 | 默认：`""` |
| `global_webhook_headers` | string | 否 | 默认：`""` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`NotifySettingsResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `email` | NotifyEmailStats | 是 | — |
| `email.enabled` | boolean | 是 | — |
| `email.enabled_users` | integer | 是 | — |
| `email.total_users` | integer | 是 | — |
| `email.smtp_enabled` | boolean | 否 | 默认：`false` |
| `bark` | NotifyChannelStats | 是 | — |
| `bark.enabled` | boolean | 是 | — |
| `bark.enabled_users` | integer | 是 | — |
| `bark.total_users` | integer | 是 | — |
| `webhook` | NotifyWebhookStats | 是 | — |
| `webhook.enabled` | boolean | 是 | — |
| `webhook.enabled_users` | integer | 是 | — |
| `webhook.total_users` | integer | 是 | — |
| `webhook.domains` | string | 否 | 默认：`""` |
| `webhook.global_url` | string | 否 | 默认：`""` |
| `webhook.global_template` | string | 否 | 默认：`""` |
| `webhook.global_headers` | string | 否 | 默认：`""` |
| `webhook.default_global_template` | string | 否 | 默认：`""` |
| `webhook.placeholders` | string[] | 否 | — |
| `pushplus` | NotifyChannelStats | 是 | — |
| `pushplus.enabled` | boolean | 是 | — |
| `pushplus.enabled_users` | integer | 是 | — |
| `pushplus.total_users` | integer | 是 | — |
| `serverchan` | NotifyChannelStats | 是 | — |
| `serverchan.enabled` | boolean | 是 | — |
| `serverchan.enabled_users` | integer | 是 | — |
| `serverchan.total_users` | integer | 是 | — |
| `weather` | NotifyWeatherStats | 是 | — |
| `weather.enabled` | boolean | 是 | — |
| `weather.enabled_users` | integer | 是 | — |
| `weather.total_users` | integer | 是 | — |
| `weather.defaults` | NotifyWeatherDefaults | 是 | — |
| `weather.defaults.conditions` | string[] | 否 | — |
| `weather.defaults.rain_threshold` | integer | 否 | 默认：`60` |
| `weather.defaults.heat_threshold` | integer | 否 | 默认：`35` |
| `weather.defaults.cold_threshold` | integer | 否 | 默认：`0` |
| `weather.defaults.wind_threshold` | integer | 否 | 默认：`39` |
| `weather.defaults.window` | string | 否 | 默认：`"tomorrow"` |
| `weather.defaults.quiet_start` | integer | 否 | 默认：`22` |
| `weather.defaults.quiet_end` | integer | 否 | 默认：`7` |
| `weather.available_conditions` | WeatherNotifyOption[] | 否 | — |
| `weather.available_conditions[].code` | string | 是 | — |
| `weather.available_conditions[].label` | string | 是 | — |
| `weather.windows` | WeatherNotifyOption[] | 否 | — |
| `weather.windows[].code` | string | 是 | — |
| `weather.windows[].label` | string | 是 | — |
| `browser` | NotifyBrowserStats | 是 | — |
| `browser.enabled_users` | integer | 是 | — |
| `browser.subscriptions` | integer | 是 | — |
| `browser.total_users` | integer | 是 | — |

[通用认证与错误处理](api)

---

## 强制开启或关闭所有人的邮件通知（仅管理员）

```http
POST /api/admin/notify-settings/email/force
```

**访问条件：** 管理员

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`EmailForceRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `enabled` | boolean | 是 | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`NotifyActionResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `message` | string | 是 | — |
| `affected` | integer | 否 | 默认：`0` |
| `users` | integer | 否 | 默认：`0` |

[通用认证与错误处理](api)

---

## 强制开启或关闭所有人的天气提醒（仅管理员）

```http
POST /api/admin/notify-settings/weather/force
```

**访问条件：** 管理员

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`WeatherForceRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `conditions` | string[] | 否 | — |
| `rain_threshold` | integer | 否 | 默认：`60` |
| `heat_threshold` | integer | 否 | 默认：`35` |
| `cold_threshold` | integer | 否 | 默认：`0` |
| `wind_threshold` | integer | 否 | 默认：`39` |
| `window` | string | 否 | 默认：`"tomorrow"` |
| `quiet_start` | integer | 否 | 默认：`22` |
| `quiet_end` | integer | 否 | 默认：`7` |
| `enabled` | boolean | 否 | 默认：`true` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`NotifyActionResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `message` | string | 是 | — |
| `affected` | integer | 否 | 默认：`0` |
| `users` | integer | 否 | 默认：`0` |

[通用认证与错误处理](api)

---

## 吊销全部浏览器通知订阅（仅管理员）

```http
POST /api/admin/notify-settings/webpush/revoke-all
```

**访问条件：** 管理员

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`NotifyActionResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `message` | string | 是 | — |
| `affected` | integer | 否 | 默认：`0` |
| `users` | integer | 否 | 默认：`0` |

[通用认证与错误处理](api)

---

## 检查是否有新版本（仅管理员）

```http
GET /api/admin/update-check
```

**访问条件：** 管理员

问一次 GitHub Releases，结果缓存 6 小时（失败缓存 10 分钟）

查不到时**不报错**：返回 error=unreachable，页面说一句「暂时查不到」即可。
这里也不写操作日志 —— 只读操作不进日志（见 log_service 的说明）。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`UpdateCheckResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `current_version` | string | 是 | — |
| `current_parsed` | boolean | 是 | — |
| `latest_version` | string | 否 | 默认：`""` |
| `latest_tag` | string | 否 | 默认：`""` |
| `published_at` | string | 否 | 默认：`""` |
| `release_url` | string | 否 | 默认：`""` |
| `update_available` | boolean | 否 | 默认：`false` |
| `checked_at` | string | 否 | 默认：`""` |
| `cached` | boolean | 否 | 默认：`false` |
| `error` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)
