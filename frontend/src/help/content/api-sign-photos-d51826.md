# API · 签字

[返回 API 总览](api) · 9 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 签字查看申请列表（仅管理员）

```http
GET /api/sign-photos/requests
```

**访问条件：** 管理员

审批用的列表。待审的排前面，其余按时间倒序

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `status` | query | 否 | string / null | 按状态筛选：pending / approved / rejected |
| `keyword` | query | 否 | string / null | 按提交人姓名或学号模糊搜索 |
| `start` | query | 否 | string (date) / null | 提交日期起始，含当天 |
| `end` | query | 否 | string (date) / null | 提交日期结束，含当天 |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`20`；最小值：`1`；最大值：`100` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`SignPhotoRequestListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `items` | SignPhotoRequestResponse[] | 是 | — |
| `items[].id` | integer | 是 | — |
| `items[].student_id` | integer | 是 | — |
| `items[].student_no` | string | 是 | — |
| `items[].student_name` | string | 是 | — |
| `items[].applicant_no` | string | 是 | — |
| `items[].applicant_name` | string | 是 | — |
| `items[].status` | string | 是 | — |
| `items[].reason` | string / null | 否 | — |
| `items[].created_at` | string (date-time) / null | 否 | — |
| `items[].reviewed_at` | string (date-time) / null | 否 | — |
| `items[].reviewer_name` | string / null | 否 | — |

[通用认证与错误处理](api)

---

## 申请查看签字（班委及以上）

```http
POST /api/sign-photos/requests
```

**访问条件：** 班委及以上

班委申请看某个学生的签字图，等管理员批

同一个学生对同一个申请人只留一条有效的：待审的不许重复提交，批下来还没过期的
也不必再申请（否则自己反复申请就能把有效期无限往后滚）。过期或已被驳回的可以重来。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`SignPhotoRequestCreate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `student_id` | integer | 是 | 被查看签字的学生 ID |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`SignPhotoRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `applicant_no` | string | 是 | — |
| `applicant_name` | string | 是 | — |
| `status` | string | 是 | — |
| `reason` | string / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |

[通用认证与错误处理](api)

---

## 我自己的签字图状态（学生本人）

```http
GET /api/sign-photos/my-status
```

**访问条件：** 需登录；需绑定学生档案

只回答「传没传」，**连文件名都不给**

学生可以上传自己的签字图，但不能查看、下载或删除，所以这里不能复用
/status/{student_id}（那条要班委且会返回 download_name）。页面只靠这个
布尔值决定按钮写「上传签字图」还是「重新上传」。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 我对某学生签字的状态（班委及以上）

```http
GET /api/sign-photos/status/{student_id}
```

**访问条件：** 班委及以上

详情页那个按钮的状态，顺带给出预览要用的下载名

管理员不用申请：有图就是能看，状态直接是 approved。

**有图就一定有 download_name**，哪怕当前状态是「没申请过」—— 前端靠它区分
「这学生根本没有签字图」（不渲染按钮）和「有图但我还没申请」（渲染「申请签署」）。
只有 download_name 一个信号，状态字符串不够用。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`SignPhotoStatusResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `status` | string | 是 | — |
| `expires_at` | string (date-time) / null | 否 | — |
| `download_name` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## 通过签字查看申请（仅管理员）

```http
POST /api/sign-photos/requests/{request_id}/approve
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `request_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`SignPhotoRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `applicant_no` | string | 是 | — |
| `applicant_name` | string | 是 | — |
| `status` | string | 是 | — |
| `reason` | string / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |

[通用认证与错误处理](api)

---

## 驳回签字查看申请（仅管理员）

```http
POST /api/sign-photos/requests/{request_id}/reject
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `request_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`RejectRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `reason` | string | 是 | 驳回理由；最长长度：`200` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`SignPhotoRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `applicant_no` | string | 是 | — |
| `applicant_name` | string | 是 | — |
| `status` | string | 是 | — |
| `reason` | string / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |

[通用认证与错误处理](api)

---

## 取签字图（管理员，或获批的那个班委）

```http
GET /api/sign-photos/image/{student_id}
```

**访问条件：** 需登录

签字图的唯一出口

判定顺序是有意排的：先看「你是谁」（学生和外部用户直接 403，不让他们知道
有这么个东西），再看「你有没有权限」，最后才碰文件。管理员短路放行，不需要申请。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 上传/替换签字图（管理员，或学生本人）

```http
POST /api/sign-photos/image/{student_id}
```

**访问条件：** 需登录

管理员可以给任何学生传，学生只能传自己的。页面里都不显示这张图

权限判定只有两种放行情形：管理员；或当前账号就是这个学生本人。班委传别人的
一律 403 —— 「能看名单」不等于「能替人签字」。

落盘顺序照项目既有约定：新文件先写盘 → 写库 → 提交成功后才删旧文件。任何一步
失败，库里那行指向的文件都还在（宁可留一个没人引用的孤儿文件，也不能让档案
指向一张不存在的图）。

换图之后**已批准的班委自动看到新图**，旧的有效期不作废 —— 权限是「看这个学生的
签字」，不是「看这一版签字」。要作废得另说。

学生本人上传后会提醒管理员「确认一下」，但**不进入审批**：图已经生效。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_upload_sign_image_api_sign_photos_image__student_id__post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `file` | string | 是 | 签字图片 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 删除签字图（仅管理员）

```http
DELETE /api/sign-photos/image/{student_id}
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---
