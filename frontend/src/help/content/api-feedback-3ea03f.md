# API · 意见反馈

[返回 API 总览](api) · 9 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 我的反馈

```http
GET /api/feedback/my
```

**访问条件：** 需登录；需绑定学生档案

当前登录学生自己的反馈列表，按时间倒序

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`FeedbackResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].student_id` | integer | 是 | — |
| `[].student_no` | string | 是 | — |
| `[].student_name` | string | 是 | — |
| `[].title` | string | 是 | — |
| `[].content` | string | 是 | — |
| `[].status` | string | 是 | — |
| `[].attachments` | FeedbackAttachment[] | 否 | 默认：`[]` |
| `[].attachments[].index` | integer | 是 | 下载用下标（对应 /attachments/{index}） |
| `[].attachments[].name` | string | 是 | 原始文件名（下载时显示） |
| `[].attachments[].size` | integer | 是 | 字节数 |
| `[].reply_content` | string / null | 否 | — |
| `[].reply_name` | string / null | 否 | — |
| `[].reply_no` | string / null | 否 | — |
| `[].reply_at` | string (date-time) / null | 否 | — |
| `[].created_at` | string (date-time) / null | 否 | — |

[通用认证与错误处理](api)

---

## 反馈列表（班委及以上）

```http
GET /api/feedback
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `status` | query | 否 | string / null | unread/read/replied，不传为全部 |
| `keyword` | query | 否 | string / null | 按提交人姓名或学号模糊搜索 |
| `start` | query | 否 | string (date) / null | 提交日期起始，含当天 |
| `end` | query | 否 | string (date) / null | 提交日期结束，含当天 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`FeedbackResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].student_id` | integer | 是 | — |
| `[].student_no` | string | 是 | — |
| `[].student_name` | string | 是 | — |
| `[].title` | string | 是 | — |
| `[].content` | string | 是 | — |
| `[].status` | string | 是 | — |
| `[].attachments` | FeedbackAttachment[] | 否 | 默认：`[]` |
| `[].attachments[].index` | integer | 是 | 下载用下标（对应 /attachments/{index}） |
| `[].attachments[].name` | string | 是 | 原始文件名（下载时显示） |
| `[].attachments[].size` | integer | 是 | 字节数 |
| `[].reply_content` | string / null | 否 | — |
| `[].reply_name` | string / null | 否 | — |
| `[].reply_no` | string / null | 否 | — |
| `[].reply_at` | string (date-time) / null | 否 | — |
| `[].created_at` | string (date-time) / null | 否 | — |

[通用认证与错误处理](api)

---

## 提交意见反馈

```http
POST /api/feedback
```

**访问条件：** 需登录；需绑定学生档案

提交反馈（multipart：正文和附件一起发）

附件条数上限没用注解表达，因为超限时 FastAPI 抛的是 422、detail 是
list of dict，前端弹出来是 [object Object]。手写 400 + 中文原因更好排查。

另一个会抛 422 的地方：multipart 里 filename 为空串的 part 会被 FastAPI
当成普通字段（Expected UploadFile, received: str），而且是在进这个函数
之前就整单拒掉，这里接不住。el-upload 只会送用户真实选中的 File
（一定有名字），正常路径碰不到，所以不为此加防御。

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_submit_feedback_api_feedback_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `title` | string | 是 | 标题；最短长度：`1`；最长长度：`100` |
| `content` | string | 是 | 正文；最短长度：`1`；最长长度：`5000` |
| `attachments` | string[] | 否 | 附件，最多 3 个；默认：`[]` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`FeedbackResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `title` | string | 是 | — |
| `content` | string | 是 | — |
| `status` | string | 是 | — |
| `attachments` | FeedbackAttachment[] | 否 | 默认：`[]` |
| `attachments[].index` | integer | 是 | 下载用下标（对应 /attachments/{index}） |
| `attachments[].name` | string | 是 | 原始文件名（下载时显示） |
| `attachments[].size` | integer | 是 | 字节数 |
| `reply_content` | string / null | 否 | — |
| `reply_name` | string / null | 否 | — |
| `reply_no` | string / null | 否 | — |
| `reply_at` | string (date-time) / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |

[通用认证与错误处理](api)

---

## 查看我的反馈详情

```http
GET /api/feedback/{feedback_id}
```

**访问条件：** 需登录；需绑定学生档案

学生只能看自己的

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `feedback_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`FeedbackResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `title` | string | 是 | — |
| `content` | string | 是 | — |
| `status` | string | 是 | — |
| `attachments` | FeedbackAttachment[] | 否 | 默认：`[]` |
| `attachments[].index` | integer | 是 | 下载用下标（对应 /attachments/{index}） |
| `attachments[].name` | string | 是 | 原始文件名（下载时显示） |
| `attachments[].size` | integer | 是 | 字节数 |
| `reply_content` | string / null | 否 | — |
| `reply_name` | string / null | 否 | — |
| `reply_no` | string / null | 否 | — |
| `reply_at` | string (date-time) / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |

[通用认证与错误处理](api)

---

## 下载反馈附件

```http
GET /api/feedback/{feedback_id}/attachments/{index}
```

**访问条件：** 需登录

班委及以上能下任意反馈的附件，普通学生只能下自己那条

越权时用 404 而不是 403：不泄露「这条反馈存在，只是不属于你」
（同 my_feedback_detail 的处理）。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `feedback_id` | path | 是 | integer | — |
| `index` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 反馈附件哈希（md5 / sha1 / sha256）

```http
GET /api/feedback/{feedback_id}/attachments/{index}/hash
```

**访问条件：** 需登录

反馈附件原样下发，不加水印；权限同下载

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `feedback_id` | path | 是 | integer | — |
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

## 反馈详情（班委）

```http
GET /api/feedback/{feedback_id}/detail
```

**访问条件：** 班委及以上

班委查看详情。如果状态是 unread，自动标记为已读。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `feedback_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`FeedbackResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `title` | string | 是 | — |
| `content` | string | 是 | — |
| `status` | string | 是 | — |
| `attachments` | FeedbackAttachment[] | 否 | 默认：`[]` |
| `attachments[].index` | integer | 是 | 下载用下标（对应 /attachments/{index}） |
| `attachments[].name` | string | 是 | 原始文件名（下载时显示） |
| `attachments[].size` | integer | 是 | 字节数 |
| `reply_content` | string / null | 否 | — |
| `reply_name` | string / null | 否 | — |
| `reply_no` | string / null | 否 | — |
| `reply_at` | string (date-time) / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |

[通用认证与错误处理](api)

---

## 标记已读（班委）

```http
POST /api/feedback/{feedback_id}/mark-read
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `feedback_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`FeedbackResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `title` | string | 是 | — |
| `content` | string | 是 | — |
| `status` | string | 是 | — |
| `attachments` | FeedbackAttachment[] | 否 | 默认：`[]` |
| `attachments[].index` | integer | 是 | 下载用下标（对应 /attachments/{index}） |
| `attachments[].name` | string | 是 | 原始文件名（下载时显示） |
| `attachments[].size` | integer | 是 | 字节数 |
| `reply_content` | string / null | 否 | — |
| `reply_name` | string / null | 否 | — |
| `reply_no` | string / null | 否 | — |
| `reply_at` | string (date-time) / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |

[通用认证与错误处理](api)

---

## 回复反馈（班委）

```http
POST /api/feedback/{feedback_id}/reply
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `feedback_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`FeedbackReply`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `content` | string | 是 | 回复内容；最短长度：`1`；最长长度：`2000` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`FeedbackResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `title` | string | 是 | — |
| `content` | string | 是 | — |
| `status` | string | 是 | — |
| `attachments` | FeedbackAttachment[] | 否 | 默认：`[]` |
| `attachments[].index` | integer | 是 | 下载用下标（对应 /attachments/{index}） |
| `attachments[].name` | string | 是 | 原始文件名（下载时显示） |
| `attachments[].size` | integer | 是 | 字节数 |
| `reply_content` | string / null | 否 | — |
| `reply_name` | string / null | 否 | — |
| `reply_no` | string / null | 否 | — |
| `reply_at` | string (date-time) / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |

[通用认证与错误处理](api)
