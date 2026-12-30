# API · 请假申请

[返回 API 总览](api) · 27 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 我的请假记录

```http
GET /api/leaves/my
```

**访问条件：** 需登录；需绑定学生档案

当前登录学生自己的请假申请，按时间倒序

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`LeaveRequestResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].student_id` | integer | 是 | — |
| `[].student_no` | string | 是 | — |
| `[].student_name` | string | 是 | — |
| `[].leave_type` | string | 是 | — |
| `[].start_at` | string (date-time) | 是 | — |
| `[].end_at` | string (date-time) | 是 | — |
| `[].reason` | string | 是 | — |
| `[].travel_mode` | string | 否 | 默认：`""` |
| `[].travel_detail` | string | 否 | 默认：`""` |
| `[].destination` | string | 否 | 默认：`""` |
| `[].destination_phone` | string | 否 | 默认：`""` |
| `[].proof_original_name` | string / null | 否 | — |
| `[].proof_raw_name` | string / null | 否 | 保留的处理前原图下载名，仅管理员可下载 |
| `[].batch_no` | string | 否 | 默认：`""` |
| `[].proxy_by_no` | string | 否 | 默认：`""` |
| `[].proxy_by_name` | string | 否 | 默认：`""` |
| `[].status` | string | 是 | pending 待受理 / accepted 已受理 / correcting 待补正 / approved 已通过 / rejected 已驳回 / revoked 已撤销（终态） |
| `[].reviewer_name` | string / null | 否 | — |
| `[].reject_reason` | string | 否 | 默认：`""` |
| `[].correction_reason` | string | 否 | 默认：`""` |
| `[].created_at` | string (date-time) / null | 否 | — |
| `[].reviewed_at` | string (date-time) / null | 否 | — |
| `[].advisor_opinion` | string | 否 | 默认：`""` |
| `[].advisor_sign_no` | string | 否 | 默认：`""` |
| `[].advisor_sign_name` | string | 否 | 默认：`""` |
| `[].has_advisor_sign` | boolean | 否 | 默认：`false` |
| `[].college_opinion` | string | 否 | 默认：`""` |
| `[].college_sign_no` | string | 否 | 默认：`""` |
| `[].college_sign_name` | string | 否 | 默认：`""` |
| `[].has_college_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 请假申请列表（班委及以上可见）

```http
GET /api/leaves
```

**访问条件：** 班委及以上

班委可以看列表和详情，但只有管理员能审批（通过/驳回）和生成 Word

`open` 是「待处理」那一档：受理后状态会从 pending 变成 accepted，只看 pending
的话「受理」这个动作看起来像把申请弄丢了，而菜单红点还照数它 —— 所以待办口径
必须是「还没办结且轮到我动手的」，见 services/review_flow.py 的 ADMIN_TODO。
默认档是「全部」：进来先看见所有的，要收窄再自己点

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `status` | query | 否 | string / null | pending/accepted/correcting/approved/rejected/revoked；open = 待处理（待受理+已受理），closed = 已办结（已通过+已驳回+已撤销），不传为全部 |
| `keyword` | query | 否 | string / null | 按提交人姓名或学号模糊搜索 |
| `start` | query | 否 | string (date) / null | 提交日期起始，含当天 |
| `end` | query | 否 | string (date) / null | 提交日期结束，含当天 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`LeaveRequestResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].student_id` | integer | 是 | — |
| `[].student_no` | string | 是 | — |
| `[].student_name` | string | 是 | — |
| `[].leave_type` | string | 是 | — |
| `[].start_at` | string (date-time) | 是 | — |
| `[].end_at` | string (date-time) | 是 | — |
| `[].reason` | string | 是 | — |
| `[].travel_mode` | string | 否 | 默认：`""` |
| `[].travel_detail` | string | 否 | 默认：`""` |
| `[].destination` | string | 否 | 默认：`""` |
| `[].destination_phone` | string | 否 | 默认：`""` |
| `[].proof_original_name` | string / null | 否 | — |
| `[].proof_raw_name` | string / null | 否 | 保留的处理前原图下载名，仅管理员可下载 |
| `[].batch_no` | string | 否 | 默认：`""` |
| `[].proxy_by_no` | string | 否 | 默认：`""` |
| `[].proxy_by_name` | string | 否 | 默认：`""` |
| `[].status` | string | 是 | pending 待受理 / accepted 已受理 / correcting 待补正 / approved 已通过 / rejected 已驳回 / revoked 已撤销（终态） |
| `[].reviewer_name` | string / null | 否 | — |
| `[].reject_reason` | string | 否 | 默认：`""` |
| `[].correction_reason` | string | 否 | 默认：`""` |
| `[].created_at` | string (date-time) / null | 否 | — |
| `[].reviewed_at` | string (date-time) / null | 否 | — |
| `[].advisor_opinion` | string | 否 | 默认：`""` |
| `[].advisor_sign_no` | string | 否 | 默认：`""` |
| `[].advisor_sign_name` | string | 否 | 默认：`""` |
| `[].has_advisor_sign` | boolean | 否 | 默认：`false` |
| `[].college_opinion` | string | 否 | 默认：`""` |
| `[].college_sign_no` | string | 否 | 默认：`""` |
| `[].college_sign_name` | string | 否 | 默认：`""` |
| `[].has_college_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 提交请假申请

```http
POST /api/leaves
```

**访问条件：** 需登录；需绑定学生档案

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_submit_leave_api_leaves_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `leave_type` | string | 是 | 病假/事假/公假 |
| `start_at` | string (date-time) | 是 | 开始时间，精确到小时 |
| `end_at` | string (date-time) | 是 | 结束时间，精确到小时 |
| `reason` | string | 是 | 请假事由 |
| `travel_mode` | string | 否 | 默认：`""` |
| `travel_detail` | string | 否 | 默认：`""` |
| `destination` | string | 否 | 默认：`""` |
| `destination_phone` | string | 否 | 默认：`""` |
| `proof` | string / null | 否 | 请假辅助证明（图片或 PDF，选填；可后由管理员补录） |
| `proof_original` | string / null | 否 | 扫描处理前的原图，仅管理员可下载 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`LeaveRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `leave_type` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `reason` | string | 是 | — |
| `travel_mode` | string | 否 | 默认：`""` |
| `travel_detail` | string | 否 | 默认：`""` |
| `destination` | string | 否 | 默认：`""` |
| `destination_phone` | string | 否 | 默认：`""` |
| `proof_original_name` | string / null | 否 | — |
| `proof_raw_name` | string / null | 否 | 保留的处理前原图下载名，仅管理员可下载 |
| `batch_no` | string | 否 | 默认：`""` |
| `proxy_by_no` | string | 否 | 默认：`""` |
| `proxy_by_name` | string | 否 | 默认：`""` |
| `status` | string | 是 | pending 待受理 / accepted 已受理 / correcting 待补正 / approved 已通过 / rejected 已驳回 / revoked 已撤销（终态） |
| `reviewer_name` | string / null | 否 | — |
| `reject_reason` | string | 否 | 默认：`""` |
| `correction_reason` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `advisor_opinion` | string | 否 | 默认：`""` |
| `advisor_sign_no` | string | 否 | 默认：`""` |
| `advisor_sign_name` | string | 否 | 默认：`""` |
| `has_advisor_sign` | boolean | 否 | 默认：`false` |
| `college_opinion` | string | 否 | 默认：`""` |
| `college_sign_no` | string | 否 | 默认：`""` |
| `college_sign_name` | string | 否 | 默认：`""` |
| `has_college_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 修改请假申请（未办结时）

```http
PUT /api/leaves/{leave_id}
```

**访问条件：** 需登录；需绑定学生档案

申请人自己改：待受理、待补正这两种状态能改，其余一律 400

字段是**整套覆盖**，跟重新提交一次一样 —— 少传一个就等于清空它，所以前端
编辑时必须把原值都带上。

改完的落点分两种（见 review_flow.resubmit）：原本待补正的回到「已受理」——
待补正也算已受理，受理没被撤销，只是材料要补齐，补完不必让班委再看一遍；
原本待受理的仍是待受理，它本来就还没人看过。补正后重交也走这里，不必另开接口。

**不发通知**：这条申请从头到尾都在管理员的「待处理」列表里（open 档含这两档状态），
不需要再喊一声。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `leave_id` | path | 是 | integer | — |

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_update_leave_api_leaves__leave_id__put`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `leave_type` | string | 是 | 病假/事假/公假 |
| `start_at` | string (date-time) | 是 | 开始时间，精确到小时 |
| `end_at` | string (date-time) | 是 | 结束时间，精确到小时 |
| `reason` | string | 是 | 请假事由 |
| `travel_mode` | string | 否 | 默认：`""` |
| `travel_detail` | string | 否 | 默认：`""` |
| `destination` | string | 否 | 默认：`""` |
| `destination_phone` | string | 否 | 默认：`""` |
| `proof` | string / null | 否 | — |
| `proof_original` | string / null | 否 | 扫描处理前的原图，与 proof 一起更换 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`LeaveRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `leave_type` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `reason` | string | 是 | — |
| `travel_mode` | string | 否 | 默认：`""` |
| `travel_detail` | string | 否 | 默认：`""` |
| `destination` | string | 否 | 默认：`""` |
| `destination_phone` | string | 否 | 默认：`""` |
| `proof_original_name` | string / null | 否 | — |
| `proof_raw_name` | string / null | 否 | 保留的处理前原图下载名，仅管理员可下载 |
| `batch_no` | string | 否 | 默认：`""` |
| `proxy_by_no` | string | 否 | 默认：`""` |
| `proxy_by_name` | string | 否 | 默认：`""` |
| `status` | string | 是 | pending 待受理 / accepted 已受理 / correcting 待补正 / approved 已通过 / rejected 已驳回 / revoked 已撤销（终态） |
| `reviewer_name` | string / null | 否 | — |
| `reject_reason` | string | 否 | 默认：`""` |
| `correction_reason` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `advisor_opinion` | string | 否 | 默认：`""` |
| `advisor_sign_no` | string | 否 | 默认：`""` |
| `advisor_sign_name` | string | 否 | 默认：`""` |
| `has_advisor_sign` | boolean | 否 | 默认：`false` |
| `college_opinion` | string | 否 | 默认：`""` |
| `college_sign_no` | string | 否 | 默认：`""` |
| `college_sign_name` | string | 否 | 默认：`""` |
| `has_college_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 撤销请假申请（待受理时）

```http
DELETE /api/leaves/{leave_id}
```

**访问条件：** 需登录；需绑定学生档案

申请人自己撤：**只有「待受理」能撤**，直接删掉记录和盘上的证明材料

已受理的不给撤（那是班委看过、正在走流程的单子，要撤得先让班委撤回受理）；
待补正的不给撤（是让补材料，不是让放弃，真不想办了跟班委说一声）。
撤销**不留档、不通知**：撤回一条自己刚交的东西，不需要惊动谁。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `leave_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 查看/下载我的请假证明

```http
GET /api/leaves/{leave_id}/proof
```

**访问条件：** 需登录；需绑定学生档案

学生只能看自己的证明文件

证明材料是 PDF 时盖隐写水印（来源码 lep，file_id 指向 leave_requests.id）——
和系统生成的请假表用 lea 分开，免得溯源时报成「请假审批表」。照片按原字节发。

预览与下载分开记 action（view / download），靠 URL 上那个 download 参数区分。
溯源核对时不筛 action，核到 view 也算「这份确实是本实例下发的」。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `leave_id` | path | 是 | integer | — |
| `download` | query | 否 | boolean | true=作为附件下载，false=浏览器内预览；默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 补录请假证明（仅管理员）

```http
POST /api/leaves/{leave_id}/proof
```

**访问条件：** 管理员

给一条已有请假补上证明材料（已驳回的除外）。

证明提交时是选填项；补录只换文件，不改变审核状态，也不发通知。
旧文件在新文件提交成功后才删，失败时档案仍指向原来那份。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `leave_id` | path | 是 | integer | — |

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_upload_proof_api_leaves__leave_id__proof_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `proof` | string | 是 | 请假辅助证明（图片或 PDF） |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`LeaveRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `leave_type` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `reason` | string | 是 | — |
| `travel_mode` | string | 否 | 默认：`""` |
| `travel_detail` | string | 否 | 默认：`""` |
| `destination` | string | 否 | 默认：`""` |
| `destination_phone` | string | 否 | 默认：`""` |
| `proof_original_name` | string / null | 否 | — |
| `proof_raw_name` | string / null | 否 | 保留的处理前原图下载名，仅管理员可下载 |
| `batch_no` | string | 否 | 默认：`""` |
| `proxy_by_no` | string | 否 | 默认：`""` |
| `proxy_by_name` | string | 否 | 默认：`""` |
| `status` | string | 是 | pending 待受理 / accepted 已受理 / correcting 待补正 / approved 已通过 / rejected 已驳回 / revoked 已撤销（终态） |
| `reviewer_name` | string / null | 否 | — |
| `reject_reason` | string | 否 | 默认：`""` |
| `correction_reason` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `advisor_opinion` | string | 否 | 默认：`""` |
| `advisor_sign_no` | string | 否 | 默认：`""` |
| `advisor_sign_name` | string | 否 | 默认：`""` |
| `has_advisor_sign` | boolean | 否 | 默认：`false` |
| `college_opinion` | string | 否 | 默认：`""` |
| `college_sign_no` | string | 否 | 默认：`""` |
| `college_sign_name` | string | 否 | 默认：`""` |
| `has_college_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 我的请假证明文件哈希（仅非水印文件）

```http
GET /api/leaves/{leave_id}/proof/hash
```

**访问条件：** 需登录；需绑定学生档案

权限同下载；PDF 下载时会盖水印，不提供哈希

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `leave_id` | path | 是 | integer | — |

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

## 代理请假（班委及以上，一次替多名同学）

```http
POST /api/leaves/proxy-batch
```

**访问条件：** 班委及以上

班委替多名同学一次性提请假：同一套时间、事由与证明材料

证明材料**选填、一批共用一份**（可后补）。被代理人不能自己改或撤（这是别人
代提的），审核也只在批次上做。批准之后每个人照常收到通知、办件中心里各有自己
的一条、也能各自下载自己的审批表；代提的班委和管理员可以把整批打成 zip。

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_submit_proxy_batch_api_leaves_proxy_batch_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `student_nos` | string | 是 | 学号 JSON 数组 |
| `leave_type` | string | 是 | 病假/事假/公假 |
| `start_at` | string (date-time) | 是 | 开始时间，精确到小时 |
| `end_at` | string (date-time) | 是 | 结束时间，精确到小时 |
| `reason` | string | 是 | 请假事由（一批共用） |
| `travel_mode` | string | 否 | 默认：`""` |
| `travel_detail` | string | 否 | 默认：`""` |
| `destination` | string | 否 | 默认：`""` |
| `destination_phone` | string | 否 | 默认：`""` |
| `proof` | string / null | 否 | 辅助证明（图片或 PDF，选填；一批共用一份，可后由管理员补录） |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 请假批次（审核页用，一批一行）

```http
GET /api/leaves/batches
```

**访问条件：** 班委及以上

审核页用的聚合视图：**一批一行**，单人申请也各占一行（count=1）

为什么不在 /leaves 上加个 group 参数：那个接口被「我的请假」「工作台」等好几处
在用，改它的返回形状会牵连一片；审核页要的是另一种形状，单独给一条路更省事。

**关键词命中就返回整批**：搜批号、搜代提交人的姓名/学号，要看的是「那一批」，
而不是把一批里的某几个人挑出来。所以先按关键词找出命中的行，再把这些行所在的
整批全部取回（见 _rows_of_matched_batches），而不是直接拿过滤后的行去分组 ——
后者会让 10 人的代提批只剩匹配上的两三个人，count 也跟着变小。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `status` | query | 否 | string / null | 与单人列表同口径：pending/accepted/correcting/approved/rejected/revoked，open = 待处理，closed = 已办结 |
| `keyword` | query | 否 | string / null | 按批号、代提交人（姓名/学号）或被代理学生的姓名/学号搜索 |
| `start` | query | 否 | string (date) / null | — |
| `end` | query | 否 | string (date) / null | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 受理整批代理请假（管理员）

```http
POST /api/leaves/batches/{batch_no}/accept
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `batch_no` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 通过整批代理请假（管理员）

```http
POST /api/leaves/batches/{batch_no}/approve
```

**访问条件：** 管理员

一批一起通过：班导师意见与签字（选填）对这一批每个人都生效

状态不齐就整批不批 —— 只批一半会让审核页那一行不知道该显什么。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `batch_no` | path | 是 | string | — |

### 请求体

媒体类型：`application/json`；请求体可省略。

模型：`LeaveAdvisorSignature / null`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `advisor_opinion` | string | 否 | 班导师意见（选填）；默认：`""`；最长长度：`200` |
| `advisor_sign_no` | string | 否 | 签字人的登录名，空串 = 暂不签字；默认：`""` |
| `college_opinion` | string | 否 | 学院意见（选填）；默认：`""`；最长长度：`200` |
| `college_sign_no` | string | 否 | 辅导员签字人登录名，空串 = 暂不签字；默认：`""` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 驳回整批代理请假（管理员）

```http
POST /api/leaves/batches/{batch_no}/reject
```

**访问条件：** 管理员

一批一起驳回：理由对每个人都一样

代理请假**不支持退回补正**：补正是针对某一个人的材料，一批里挑不出谁该补。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `batch_no` | path | 是 | string | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`LeaveRejectRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `reason` | string | 是 | 驳回理由；最短长度：`1`；最长长度：`500` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 打包下载整批请假审批表（班委或管理员）

```http
GET /api/leaves/batches/{batch_no}/pdf/zip
```

**访问条件：** 班委及以上

把整批已经通过的审批表打成一个 zip

包里的每一份都是**下载人**的水印 —— 谁把包拿出去，水印就指向谁。
只要有一份没通过就整批不给：混着未通过的批次打出来没有意义。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `batch_no` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 下载请假审批表 PDF（申请人本人或管理员）

```http
GET /api/leaves/{leave_id}/pdf
```

**访问条件：** 需登录

只有审核通过的申请才能生成表；申请人本人和管理员下到的是**同一份**文件

学生端那个「下载请假表」按钮就在走这条接口 —— 以前它是 admin_required，
学生点下去必定 403，是个死按钮（见 LeaveApply.vue）。

表里的水印用来溯源「谁下载的」，需要下载人是谁，所以不再用 admin_required 那种
只认角色的依赖，改成拿当前账号自己比对。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `leave_id` | path | 是 | integer | — |
| `download` | query | 否 | boolean | true=作为附件下载，false=浏览器内预览；默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 下载请假证明文件（班委及以上）

```http
GET /api/leaves/{leave_id}/proof/admin
```

**访问条件：** 班委及以上

班委/管理员看证明文件

是 PDF 就盖隐写水印（来源码 lep，file_id 指向 leave_requests.id），
令牌记的是下这份文件的人。照片按原字节发。预览/下载靠 download 参数分开记。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `leave_id` | path | 是 | integer | — |
| `download` | query | 否 | boolean | true=作为附件下载，false=浏览器内预览；默认：`false` |
| `original` | query | 否 | boolean | 下载处理前原图，仅管理员可用；默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 请假证明文件哈希（班委及以上，仅非水印文件）

```http
GET /api/leaves/{leave_id}/proof/admin/hash
```

**访问条件：** 班委及以上

权限同 admin_proof；PDF 下载时会盖水印，不提供哈希

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `leave_id` | path | 是 | integer | — |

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

## 受理请假申请

```http
POST /api/leaves/{leave_id}/accept
```

**访问条件：** 管理员

受理：这份材料看过了，可以进入审批

前端在管理员打开证明材料时顺手发一个，另有一个「受理」按钮兜底（材料文件丢了、
或者根本没附件的单子，只看是受理不了的）。已经受理过的原样返回（幂等）——
反复打开材料不该报错。

**不发通知**（用户口径）：受理只是审批人自己的一步，学生那边只看到状态变了；
受理也不碰 reviewer_no / reviewed_at —— 那是审批结果的一部分，记上去会让这条
申请提前出现在「我审批的」里。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `leave_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`LeaveRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `leave_type` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `reason` | string | 是 | — |
| `travel_mode` | string | 否 | 默认：`""` |
| `travel_detail` | string | 否 | 默认：`""` |
| `destination` | string | 否 | 默认：`""` |
| `destination_phone` | string | 否 | 默认：`""` |
| `proof_original_name` | string / null | 否 | — |
| `proof_raw_name` | string / null | 否 | 保留的处理前原图下载名，仅管理员可下载 |
| `batch_no` | string | 否 | 默认：`""` |
| `proxy_by_no` | string | 否 | 默认：`""` |
| `proxy_by_name` | string | 否 | 默认：`""` |
| `status` | string | 是 | pending 待受理 / accepted 已受理 / correcting 待补正 / approved 已通过 / rejected 已驳回 / revoked 已撤销（终态） |
| `reviewer_name` | string / null | 否 | — |
| `reject_reason` | string | 否 | 默认：`""` |
| `correction_reason` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `advisor_opinion` | string | 否 | 默认：`""` |
| `advisor_sign_no` | string | 否 | 默认：`""` |
| `advisor_sign_name` | string | 否 | 默认：`""` |
| `has_advisor_sign` | boolean | 否 | 默认：`false` |
| `college_opinion` | string | 否 | 默认：`""` |
| `college_sign_no` | string | 否 | 默认：`""` |
| `college_sign_name` | string | 否 | 默认：`""` |
| `has_college_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 撤回受理

```http
POST /api/leaves/{leave_id}/unaccept
```

**访问条件：** 管理员

受理点错了的回头路：已受理 → 待受理

只退受理，不动审批结果 —— 但已办结（通过/驳回）的单子本来就退不回来：审批一旦
发出（通知已推送、PDF 已生成、签字图已快照），静默改写等于篡改已发出的正式单据
（与「补签字不重审」同一条口径）。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `leave_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`LeaveRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `leave_type` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `reason` | string | 是 | — |
| `travel_mode` | string | 否 | 默认：`""` |
| `travel_detail` | string | 否 | 默认：`""` |
| `destination` | string | 否 | 默认：`""` |
| `destination_phone` | string | 否 | 默认：`""` |
| `proof_original_name` | string / null | 否 | — |
| `proof_raw_name` | string / null | 否 | 保留的处理前原图下载名，仅管理员可下载 |
| `batch_no` | string | 否 | 默认：`""` |
| `proxy_by_no` | string | 否 | 默认：`""` |
| `proxy_by_name` | string | 否 | 默认：`""` |
| `status` | string | 是 | pending 待受理 / accepted 已受理 / correcting 待补正 / approved 已通过 / rejected 已驳回 / revoked 已撤销（终态） |
| `reviewer_name` | string / null | 否 | — |
| `reject_reason` | string | 否 | 默认：`""` |
| `correction_reason` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `advisor_opinion` | string | 否 | 默认：`""` |
| `advisor_sign_no` | string | 否 | 默认：`""` |
| `advisor_sign_name` | string | 否 | 默认：`""` |
| `has_advisor_sign` | boolean | 否 | 默认：`false` |
| `college_opinion` | string | 否 | 默认：`""` |
| `college_sign_no` | string | 否 | 默认：`""` |
| `college_sign_name` | string | 否 | 默认：`""` |
| `has_college_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 退回补正

```http
POST /api/leaves/{leave_id}/correcting
```

**访问条件：** 管理员

材料不对，打回让申请人补齐（带理由，申请人看得见）

和驳回分开：驳回是「这件事不批了」，补正是「补齐了还能批」。学生改完重交会回到
「已受理」—— 受理没被撤销，不必让班委再看一遍。

退回补正**要发通知**：这是一句需要学生动手的交代，不喊一声他不会知道材料被退回来了。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `leave_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`LeaveCorrectRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `reason` | string | 是 | 要补什么材料；最短长度：`1`；最长长度：`500` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`LeaveRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `leave_type` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `reason` | string | 是 | — |
| `travel_mode` | string | 否 | 默认：`""` |
| `travel_detail` | string | 否 | 默认：`""` |
| `destination` | string | 否 | 默认：`""` |
| `destination_phone` | string | 否 | 默认：`""` |
| `proof_original_name` | string / null | 否 | — |
| `proof_raw_name` | string / null | 否 | 保留的处理前原图下载名，仅管理员可下载 |
| `batch_no` | string | 否 | 默认：`""` |
| `proxy_by_no` | string | 否 | 默认：`""` |
| `proxy_by_name` | string | 否 | 默认：`""` |
| `status` | string | 是 | pending 待受理 / accepted 已受理 / correcting 待补正 / approved 已通过 / rejected 已驳回 / revoked 已撤销（终态） |
| `reviewer_name` | string / null | 否 | — |
| `reject_reason` | string | 否 | 默认：`""` |
| `correction_reason` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `advisor_opinion` | string | 否 | 默认：`""` |
| `advisor_sign_no` | string | 否 | 默认：`""` |
| `advisor_sign_name` | string | 否 | 默认：`""` |
| `has_advisor_sign` | boolean | 否 | 默认：`false` |
| `college_opinion` | string | 否 | 默认：`""` |
| `college_sign_no` | string | 否 | 默认：`""` |
| `college_sign_name` | string | 否 | 默认：`""` |
| `has_college_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 能当班导师签字人的账号（管理员）

```http
GET /api/leaves/advisor-signers
```

**访问条件：** 管理员

列管理员、且签字图在盘上的账号，供批准时选「用谁的签字」

口径与电动车那份（GET /api/ev-passes/signers）共用，见 services/signer_service.py

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 通过请假申请

```http
POST /api/leaves/{leave_id}/approve
```

**访问条件：** 管理员

批准时可顺带填班导师意见、选一个管理员的签字（两者都选填）

body 整个是可选的：老前端那句 `approveLeave(id)` 不带 body 也得照样能用。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `leave_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体可省略。

模型：`LeaveAdvisorSignature / null`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `advisor_opinion` | string | 否 | 班导师意见（选填）；默认：`""`；最长长度：`200` |
| `advisor_sign_no` | string | 否 | 签字人的登录名，空串 = 暂不签字；默认：`""` |
| `college_opinion` | string | 否 | 学院意见（选填）；默认：`""`；最长长度：`200` |
| `college_sign_no` | string | 否 | 辅导员签字人登录名，空串 = 暂不签字；默认：`""` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`LeaveRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `leave_type` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `reason` | string | 是 | — |
| `travel_mode` | string | 否 | 默认：`""` |
| `travel_detail` | string | 否 | 默认：`""` |
| `destination` | string | 否 | 默认：`""` |
| `destination_phone` | string | 否 | 默认：`""` |
| `proof_original_name` | string / null | 否 | — |
| `proof_raw_name` | string / null | 否 | 保留的处理前原图下载名，仅管理员可下载 |
| `batch_no` | string | 否 | 默认：`""` |
| `proxy_by_no` | string | 否 | 默认：`""` |
| `proxy_by_name` | string | 否 | 默认：`""` |
| `status` | string | 是 | pending 待受理 / accepted 已受理 / correcting 待补正 / approved 已通过 / rejected 已驳回 / revoked 已撤销（终态） |
| `reviewer_name` | string / null | 否 | — |
| `reject_reason` | string | 否 | 默认：`""` |
| `correction_reason` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `advisor_opinion` | string | 否 | 默认：`""` |
| `advisor_sign_no` | string | 否 | 默认：`""` |
| `advisor_sign_name` | string | 否 | 默认：`""` |
| `has_advisor_sign` | boolean | 否 | 默认：`false` |
| `college_opinion` | string | 否 | 默认：`""` |
| `college_sign_no` | string | 否 | 默认：`""` |
| `college_sign_name` | string | 否 | 默认：`""` |
| `has_college_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 撤销已通过的请假申请

```http
POST /api/leaves/{leave_id}/revoke
```

**访问条件：** 管理员

管理员把一条已通过的申请撤了：状态变成「已撤销」，学生端不再显示审核意见

撤销后这条单子不能再编辑、不再生成审批表（下载接口按状态拦）；它也不再能批、
不能补签字 —— **撤销是终态，没有反向操作**。

要发通知：申请人手里的表可能已经打印出去了，不喊一声他不会知道这张表作废了。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `leave_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`LeaveRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `leave_type` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `reason` | string | 是 | — |
| `travel_mode` | string | 否 | 默认：`""` |
| `travel_detail` | string | 否 | 默认：`""` |
| `destination` | string | 否 | 默认：`""` |
| `destination_phone` | string | 否 | 默认：`""` |
| `proof_original_name` | string / null | 否 | — |
| `proof_raw_name` | string / null | 否 | 保留的处理前原图下载名，仅管理员可下载 |
| `batch_no` | string | 否 | 默认：`""` |
| `proxy_by_no` | string | 否 | 默认：`""` |
| `proxy_by_name` | string | 否 | 默认：`""` |
| `status` | string | 是 | pending 待受理 / accepted 已受理 / correcting 待补正 / approved 已通过 / rejected 已驳回 / revoked 已撤销（终态） |
| `reviewer_name` | string / null | 否 | — |
| `reject_reason` | string | 否 | 默认：`""` |
| `correction_reason` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `advisor_opinion` | string | 否 | 默认：`""` |
| `advisor_sign_no` | string | 否 | 默认：`""` |
| `advisor_sign_name` | string | 否 | 默认：`""` |
| `has_advisor_sign` | boolean | 否 | 默认：`false` |
| `college_opinion` | string | 否 | 默认：`""` |
| `college_sign_no` | string | 否 | 默认：`""` |
| `college_sign_name` | string | 否 | 默认：`""` |
| `has_college_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 撤销整批已通过的代理请假（管理员）

```http
POST /api/leaves/batches/{batch_no}/revoke
```

**访问条件：** 管理员

一批已通过的申请一起撤掉

审核页一行就是一批，撤销也该一次撤一批 —— 只撤其中一个人的话，那一行的状态
会变成「一半已撤销」，而这一行只有一格状态，显示不出这种情况。

撤销是终态，没有反向操作；每人都要单独通知，因为他手里那张表已经作废了。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `batch_no` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 补签字（批准时选了「暂不签字」之后）

```http
POST /api/leaves/{leave_id}/advisor-sign
```

**访问条件：** 管理员

给一条已批准、当初没签字的请假记录补上签字

单独开一个接口、而不是「再批一次」，是为了不碰 status / reviewer / 审核时间 ——
补的是签字，不是重新审一遍。意见也顺带收，那时候没填的可以一起补上。

**已经签过的一律 400**：快照语义下静默改写等于篡改已经发出去的那张表。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `leave_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`LeaveAdvisorSignature`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `advisor_opinion` | string | 否 | 班导师意见（选填）；默认：`""`；最长长度：`200` |
| `advisor_sign_no` | string | 否 | 签字人的登录名，空串 = 暂不签字；默认：`""` |
| `college_opinion` | string | 否 | 学院意见（选填）；默认：`""`；最长长度：`200` |
| `college_sign_no` | string | 否 | 辅导员签字人登录名，空串 = 暂不签字；默认：`""` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`LeaveRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `leave_type` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `reason` | string | 是 | — |
| `travel_mode` | string | 否 | 默认：`""` |
| `travel_detail` | string | 否 | 默认：`""` |
| `destination` | string | 否 | 默认：`""` |
| `destination_phone` | string | 否 | 默认：`""` |
| `proof_original_name` | string / null | 否 | — |
| `proof_raw_name` | string / null | 否 | 保留的处理前原图下载名，仅管理员可下载 |
| `batch_no` | string | 否 | 默认：`""` |
| `proxy_by_no` | string | 否 | 默认：`""` |
| `proxy_by_name` | string | 否 | 默认：`""` |
| `status` | string | 是 | pending 待受理 / accepted 已受理 / correcting 待补正 / approved 已通过 / rejected 已驳回 / revoked 已撤销（终态） |
| `reviewer_name` | string / null | 否 | — |
| `reject_reason` | string | 否 | 默认：`""` |
| `correction_reason` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `advisor_opinion` | string | 否 | 默认：`""` |
| `advisor_sign_no` | string | 否 | 默认：`""` |
| `advisor_sign_name` | string | 否 | 默认：`""` |
| `has_advisor_sign` | boolean | 否 | 默认：`false` |
| `college_opinion` | string | 否 | 默认：`""` |
| `college_sign_no` | string | 否 | 默认：`""` |
| `college_sign_name` | string | 否 | 默认：`""` |
| `has_college_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 补学院意见或辅导员签字

```http
POST /api/leaves/{leave_id}/college-sign
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `leave_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`LeaveCollegeSignature`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `college_opinion` | string | 否 | 学院意见（选填）；默认：`""`；最长长度：`200` |
| `college_sign_no` | string | 否 | 辅导员签字人登录名，空串 = 暂不签字；默认：`""` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`LeaveRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `leave_type` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `reason` | string | 是 | — |
| `travel_mode` | string | 否 | 默认：`""` |
| `travel_detail` | string | 否 | 默认：`""` |
| `destination` | string | 否 | 默认：`""` |
| `destination_phone` | string | 否 | 默认：`""` |
| `proof_original_name` | string / null | 否 | — |
| `proof_raw_name` | string / null | 否 | 保留的处理前原图下载名，仅管理员可下载 |
| `batch_no` | string | 否 | 默认：`""` |
| `proxy_by_no` | string | 否 | 默认：`""` |
| `proxy_by_name` | string | 否 | 默认：`""` |
| `status` | string | 是 | pending 待受理 / accepted 已受理 / correcting 待补正 / approved 已通过 / rejected 已驳回 / revoked 已撤销（终态） |
| `reviewer_name` | string / null | 否 | — |
| `reject_reason` | string | 否 | 默认：`""` |
| `correction_reason` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `advisor_opinion` | string | 否 | 默认：`""` |
| `advisor_sign_no` | string | 否 | 默认：`""` |
| `advisor_sign_name` | string | 否 | 默认：`""` |
| `has_advisor_sign` | boolean | 否 | 默认：`false` |
| `college_opinion` | string | 否 | 默认：`""` |
| `college_sign_no` | string | 否 | 默认：`""` |
| `college_sign_name` | string | 否 | 默认：`""` |
| `has_college_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 驳回请假申请

```http
POST /api/leaves/{leave_id}/reject
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `leave_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`LeaveRejectRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `reason` | string | 是 | 驳回理由；最短长度：`1`；最长长度：`500` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`LeaveRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `student_id` | integer | 是 | — |
| `student_no` | string | 是 | — |
| `student_name` | string | 是 | — |
| `leave_type` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `reason` | string | 是 | — |
| `travel_mode` | string | 否 | 默认：`""` |
| `travel_detail` | string | 否 | 默认：`""` |
| `destination` | string | 否 | 默认：`""` |
| `destination_phone` | string | 否 | 默认：`""` |
| `proof_original_name` | string / null | 否 | — |
| `proof_raw_name` | string / null | 否 | 保留的处理前原图下载名，仅管理员可下载 |
| `batch_no` | string | 否 | 默认：`""` |
| `proxy_by_no` | string | 否 | 默认：`""` |
| `proxy_by_name` | string | 否 | 默认：`""` |
| `status` | string | 是 | pending 待受理 / accepted 已受理 / correcting 待补正 / approved 已通过 / rejected 已驳回 / revoked 已撤销（终态） |
| `reviewer_name` | string / null | 否 | — |
| `reject_reason` | string | 否 | 默认：`""` |
| `correction_reason` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `advisor_opinion` | string | 否 | 默认：`""` |
| `advisor_sign_no` | string | 否 | 默认：`""` |
| `advisor_sign_name` | string | 否 | 默认：`""` |
| `has_advisor_sign` | boolean | 否 | 默认：`false` |
| `college_opinion` | string | 否 | 默认：`""` |
| `college_sign_no` | string | 否 | 默认：`""` |
| `college_sign_name` | string | 否 | 默认：`""` |
| `has_college_sign` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)
