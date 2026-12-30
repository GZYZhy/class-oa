# API · 电动车通行证

[返回 API 总览](api) · 20 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 我的电动车通行证申请

```http
GET /api/ev-passes/my
```

**访问条件：** 需登录

当前登录学生的所有申请，按时间倒序

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`EvPassRequestResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].student_id` | integer | 是 | — |
| `[].student_name` | string / null | 否 | — |
| `[].student_no` | string / null | 否 | — |
| `[].brand` | string / null | 否 | — |
| `[].plate_number` | string / null | 否 | — |
| `[].license_original_name` | string / null | 否 | — |
| `[].license_raw_name` | string / null | 否 | — |
| `[].status` | string / null | 否 | — |
| `[].created_at` | string (date-time) / null | 否 | — |
| `[].reviewer_name` | string / null | 否 | — |
| `[].reviewed_at` | string (date-time) / null | 否 | — |
| `[].reject_reason` | string / null | 否 | — |
| `[].correction_reason` | string / null | 否 | — |
| `[].sign_name` | string | 否 | 默认：`""` |
| `[].has_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 电动车通行证申请列表（班委及以上）

```http
GET /api/ev-passes
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `status` | query | 否 | string / null | 按状态筛选：pending/accepted/correcting/approved/rejected/revoked；open = 待处理（待受理+已受理），closed = 已办结（已通过+已驳回+已撤销） |
| `keyword` | query | 否 | string / null | 按提交人姓名或学号模糊搜索 |
| `start` | query | 否 | string (date) / null | 提交日期起始，含当天 |
| `end` | query | 否 | string (date) / null | 提交日期结束，含当天 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`EvPassRequestResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].student_id` | integer | 是 | — |
| `[].student_name` | string / null | 否 | — |
| `[].student_no` | string / null | 否 | — |
| `[].brand` | string / null | 否 | — |
| `[].plate_number` | string / null | 否 | — |
| `[].license_original_name` | string / null | 否 | — |
| `[].license_raw_name` | string / null | 否 | — |
| `[].status` | string / null | 否 | — |
| `[].created_at` | string (date-time) / null | 否 | — |
| `[].reviewer_name` | string / null | 否 | — |
| `[].reviewed_at` | string (date-time) / null | 否 | — |
| `[].reject_reason` | string / null | 否 | — |
| `[].correction_reason` | string / null | 否 | — |
| `[].sign_name` | string | 否 | 默认：`""` |
| `[].has_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 提交电动车通行证申请

```http
POST /api/ev-passes
```

**访问条件：** 需登录

学生提交补办申请（multipart form）

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_submit_application_api_ev_passes_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `brand` | string | 是 | 电动车品牌；最短长度：`1`；最长长度：`100` |
| `plate_number` | string | 是 | 车牌号；最短长度：`1`；最长长度：`50` |
| `license_file` | string | 是 | 行驶证照片（图片或 PDF） |
| `license_original` | string / null | 否 | 扫描处理前的原图，仅管理员可下载 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`EvPassRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_name` | string / null | 否 | — |
| `student_no` | string / null | 否 | — |
| `brand` | string / null | 否 | — |
| `plate_number` | string / null | 否 | — |
| `license_original_name` | string / null | 否 | — |
| `license_raw_name` | string / null | 否 | — |
| `status` | string / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reject_reason` | string / null | 否 | — |
| `correction_reason` | string / null | 否 | — |
| `sign_name` | string | 否 | 默认：`""` |
| `has_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 查看我的行驶证

```http
GET /api/ev-passes/{req_id}/license
```

**访问条件：** 需登录

学生查看自己的行驶证

是 PDF 就盖隐写水印（来源码 evl，file_id 指向 ev_pass_requests.id）——
和申请表（evpa）、承诺书（evpc）分开，免得溯源报错名。照片按原字节发。
预览与下载分开记 action（view / download），靠 download 参数区分。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |
| `download` | query | 否 | boolean | true=作为附件下载，false=浏览器内预览；默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 我的行驶证哈希（仅非水印文件）

```http
GET /api/ev-passes/{req_id}/license/hash
```

**访问条件：** 需登录

权限同 my_license；PDF 下载时会盖水印，不提供哈希

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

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

## 修改申请（未办结时）

```http
PUT /api/ev-passes/{req_id}
```

**访问条件：** 需登录

申请人自己改：待受理、待补正这两种状态能改，其余一律 400

字段是**整套覆盖**，跟重新提交一次一样 —— 少传一个就等于清空它，所以前端
编辑时必须把原值都带上。

改完的落点分两种（见 review_flow.resubmit）：原本待补正的回到「已受理」——
待补正也算已受理，受理没被撤销，只是材料要补齐，补完不必让班委再看一遍；
原本待受理的仍是待受理，它本来就还没人看过。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_update_application_api_ev_passes__req_id__put`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `brand` | string | 是 | 电动车品牌；最短长度：`1`；最长长度：`100` |
| `plate_number` | string | 是 | 车牌号；最短长度：`1`；最长长度：`50` |
| `license_file` | string / null | 否 | — |
| `license_original` | string / null | 否 | 扫描处理前的原图 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`EvPassRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_name` | string / null | 否 | — |
| `student_no` | string / null | 否 | — |
| `brand` | string / null | 否 | — |
| `plate_number` | string / null | 否 | — |
| `license_original_name` | string / null | 否 | — |
| `license_raw_name` | string / null | 否 | — |
| `status` | string / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reject_reason` | string / null | 否 | — |
| `correction_reason` | string / null | 否 | — |
| `sign_name` | string | 否 | 默认：`""` |
| `has_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 撤销申请（待受理时）

```http
DELETE /api/ev-passes/{req_id}
```

**访问条件：** 需登录

申请人自己撤：**只有「待受理」能撤**，直接删掉记录和盘上的行驶证

已受理的不给撤（那是班委看过、正在走流程的单子，要撤得先让班委撤回受理）；
待补正的不给撤（是让补材料，不是让放弃，真不想办了跟班委说一声）。
撤销**不留档、不通知**：撤回一条自己刚交的东西，不需要惊动谁。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 获取电动车通行证申请表 PDF

```http
GET /api/ev-passes/{req_id}/pass-pdf
```

**访问条件：** 需登录

获取申请表 PDF：本人或班委及以上，且仅已通过的可获取

默认 inline 供在线预览，带 download=1 才作为附件下载；两种都记一条文件访问
日志，动作分开写（view / download）。经办班委那一行的签字取**批准当时**存下的
那张副本（见 _save_committee_signature）—— 原图后来换了或删了，都不该让这张表
掉签字。没签字就不加那一行。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |
| `download` | query | 否 | boolean | true=作为附件下载，false=浏览器内预览；默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 获取电动车使用承诺书 PDF

```http
GET /api/ev-passes/{req_id}/promise-pdf
```

**访问条件：** 需登录

获取承诺书 PDF：本人或班委及以上，且仅已通过的可获取

默认 inline 供在线预览，带 download=1 才作为附件下载；访问日志和申请表同口径。
「本人签字：」那行印**学生本人**的签字图（申请里传过才有，没传就留一条空下划线手签）

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |
| `download` | query | 否 | boolean | true=作为附件下载，false=浏览器内预览；默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 生成电动车行驶证复印件 PDF（管理员）

```http
GET /api/ev-passes/{req_id}/copy-pdf
```

**访问条件：** 管理员

管理员打印行驶证复印件用。

学生可能把行驶证扫描处理过（license_file 是处理后的图、原图另存 .original），
也可能直接用了原图（这时 license_file 就是原图、没有单独的 .original）。
选 original 但原图不存在时就用 license_file —— 那本来就是提交的原图。
照片贴到 A4 上按证件实尺略放大，左上角印申请人姓名和学号，盖不可见溯源水印。

**行驶证本身是 PDF 的不提供复印件** —— 原件就是打印件，再生成一份复印件没有意义；
接口直接 400，前端也不给这个按钮。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |
| `source` | query | 否 | string | processed=扫描处理图，original=处理前原图；可选：`processed`、`original`；默认：`"processed"` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 受理申请（管理员）

```http
POST /api/ev-passes/{req_id}/accept
```

**访问条件：** 管理员

受理：这份材料看过了，可以进入审批

前端在管理员打开行驶证时顺手发一个，另有一个「受理」按钮兜底（没附件的单子
只看是受理不了的）。已经受理过的原样返回（幂等）—— 反复打开材料不该报错。

**不发通知**（用户口径）：受理只是审批人自己的一步，学生那边只看到状态变了；
也不碰 reviewer_no / reviewed_at —— 那是审批结果的一部分。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`EvPassRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_name` | string / null | 否 | — |
| `student_no` | string / null | 否 | — |
| `brand` | string / null | 否 | — |
| `plate_number` | string / null | 否 | — |
| `license_original_name` | string / null | 否 | — |
| `license_raw_name` | string / null | 否 | — |
| `status` | string / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reject_reason` | string / null | 否 | — |
| `correction_reason` | string / null | 否 | — |
| `sign_name` | string | 否 | 默认：`""` |
| `has_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 撤回受理（管理员）

```http
POST /api/ev-passes/{req_id}/unaccept
```

**访问条件：** 管理员

受理点错了的回头路：已受理 → 待受理

只退受理，不动审批结果 —— 已办结（通过/驳回）的单子本来就退不回来：审批一旦
发出（通知已推送、PDF 已生成、签字图已快照），静默改写等于篡改已发出的正式单据
（与「补签字不重审」同一条口径）。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`EvPassRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_name` | string / null | 否 | — |
| `student_no` | string / null | 否 | — |
| `brand` | string / null | 否 | — |
| `plate_number` | string / null | 否 | — |
| `license_original_name` | string / null | 否 | — |
| `license_raw_name` | string / null | 否 | — |
| `status` | string / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reject_reason` | string / null | 否 | — |
| `correction_reason` | string / null | 否 | — |
| `sign_name` | string | 否 | 默认：`""` |
| `has_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 退回补正（管理员）

```http
POST /api/ev-passes/{req_id}/correcting
```

**访问条件：** 管理员

材料不对，打回让申请人补齐（带理由，申请人看得见）

和驳回分开：驳回是「这件事不批了」，补正是「补齐了还能批」。学生改完重交会回到
「已受理」—— 受理没被撤销，不必让班委再看一遍。

退回补正**要发通知**：这是一句需要学生动手的交代，不喊一声他不会知道材料被退回来了。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`EvPassCorrectRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `reason` | string | 是 | 要补什么材料；最短长度：`1`；最长长度：`500` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`EvPassRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_name` | string / null | 否 | — |
| `student_no` | string / null | 否 | — |
| `brand` | string / null | 否 | — |
| `plate_number` | string / null | 否 | — |
| `license_original_name` | string / null | 否 | — |
| `license_raw_name` | string / null | 否 | — |
| `status` | string / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reject_reason` | string / null | 否 | — |
| `correction_reason` | string / null | 否 | — |
| `sign_name` | string | 否 | 默认：`""` |
| `has_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 通过申请（管理员）

```http
POST /api/ev-passes/{req_id}/approve
```

**访问条件：** 管理员

批准时可顺带选一位管理员的签字（或「暂不签署」）

body 整个是可选的：老前端那句 `approveEvPass(id)` 不带 body 也得照样能用。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体可省略。

模型：`EvPassSignature / null`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `sign_no` | string | 否 | 签字人登录名，空串=暂不签署；默认：`""`；最长长度：`20` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`EvPassRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_name` | string / null | 否 | — |
| `student_no` | string / null | 否 | — |
| `brand` | string / null | 否 | — |
| `plate_number` | string / null | 否 | — |
| `license_original_name` | string / null | 否 | — |
| `license_raw_name` | string / null | 否 | — |
| `status` | string / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reject_reason` | string / null | 否 | — |
| `correction_reason` | string / null | 否 | — |
| `sign_name` | string | 否 | 默认：`""` |
| `has_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 撤销已通过的申请（管理员）

```http
POST /api/ev-passes/{req_id}/revoke
```

**访问条件：** 管理员

把一条已通过的申请撤了：状态变成「已撤销」，申请人不能再编辑、不再提供两份 PDF

**撤销是终态，没有反向操作**：撤销后它也不能再批、不能补签字。
要发通知 —— 申请人手里可能已经打印出来了，不喊一声不会知道作废了。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`EvPassRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_name` | string / null | 否 | — |
| `student_no` | string / null | 否 | — |
| `brand` | string / null | 否 | — |
| `plate_number` | string / null | 否 | — |
| `license_original_name` | string / null | 否 | — |
| `license_raw_name` | string / null | 否 | — |
| `status` | string / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reject_reason` | string / null | 否 | — |
| `correction_reason` | string / null | 否 | — |
| `sign_name` | string | 否 | 默认：`""` |
| `has_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 补签字（批准时选了「暂不签署」之后）

```http
POST /api/ev-passes/{req_id}/sign
```

**访问条件：** 管理员

给一条已批准、当初没签字的申请补上经办班委签字

单独开一个接口、而不是「再批一次」，是为了不碰 status / reviewer / 审核时间 ——
补的是签字，不是重新审一遍。

**已经签过的一律 400**：快照语义下静默改写等于篡改已经发出去的那张表。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`EvPassSignature`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `sign_no` | string | 否 | 签字人登录名，空串=暂不签署；默认：`""`；最长长度：`20` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`EvPassRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_name` | string / null | 否 | — |
| `student_no` | string / null | 否 | — |
| `brand` | string / null | 否 | — |
| `plate_number` | string / null | 否 | — |
| `license_original_name` | string / null | 否 | — |
| `license_raw_name` | string / null | 否 | — |
| `status` | string / null | 否 | — |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reject_reason` | string / null | 否 | — |
| `correction_reason` | string / null | 否 | — |
| `sign_name` | string | 否 | 默认：`""` |
| `has_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 能当经办班委签字人的账号（管理员）

```http
GET /api/ev-passes/signers
```

**访问条件：** 管理员

列**班委及以上**、且签字图在盘上的账号，供批准时选「用谁的签字」

口径与请假的 GET /api/leaves/advisor-signers 共用（见 services/signer_service.py），
只是这边把可选范围放到了班委：落款是「经办班委」，班委本人的签字也应当能选。
接口名不叫 advisor-signers：这边签字的是经办班委，不是班导师。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 驳回申请（管理员）

```http
POST /api/ev-passes/{req_id}/reject
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`EvPassRejectRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `reason` | string | 是 | 驳回理由；最短长度：`1`；最长长度：`500` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 查看行驶证（班委及以上）

```http
GET /api/ev-passes/{req_id}/license/admin
```

**访问条件：** 班委及以上

班委及以上查看行驶证

是 PDF 就盖隐写水印（来源码 evl，file_id 指向 ev_pass_requests.id），
令牌记的是下这份文件的人。照片按原字节发。预览与下载分开记 action。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |
| `download` | query | 否 | boolean | true=作为附件下载，false=浏览器内预览；默认：`false` |
| `original` | query | 否 | boolean | 下载处理前原图，仅管理员可用；默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 行驶证哈希（班委及以上，仅非水印文件）

```http
GET /api/ev-passes/{req_id}/license/admin/hash
```

**访问条件：** 班委及以上

权限同 admin_license；PDF 下载时会盖水印，不提供哈希

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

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
