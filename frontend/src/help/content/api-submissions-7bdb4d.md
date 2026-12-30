# API · 报送盖章

[返回 API 总览](api) · 22 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 我的报送材料申请

```http
GET /api/submissions/my
```

**访问条件：** 需登录

当前登录学生的所有申请，按时间倒序

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CertificateRequestResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].kind` | string | 否 | 默认：`"certificate"` |
| `[].student_id` | integer | 是 | — |
| `[].student_name` | string / null | 否 | — |
| `[].student_no` | string / null | 否 | — |
| `[].title` | string / null | 否 | — |
| `[].recipient` | string / null | 否 | — |
| `[].content` | string / null | 否 | — |
| `[].extra_request` | string / null | 否 | — |
| `[].attachments` | object[] | 否 | 附件列表 [{file, name, size}] |
| `[].status` | string | 否 | 默认：`"pending"` |
| `[].created_at` | string (date-time) / null | 否 | — |
| `[].reviewer_name` | string / null | 否 | — |
| `[].reviewed_at` | string (date-time) / null | 否 | — |
| `[].reject_reason` | string / null | 否 | — |
| `[].correction_reason` | string / null | 否 | — |
| `[].result_original_name` | string / null | 否 | — |
| `[].results` | object[] | 否 | 成品列表 [{index, name, size}] |

[通用认证与错误处理](api)

---

## 报送材料申请列表（班委及以上）

```http
GET /api/submissions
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

媒体类型：`application/json`；模型：`CertificateRequestResponse[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].kind` | string | 否 | 默认：`"certificate"` |
| `[].student_id` | integer | 是 | — |
| `[].student_name` | string / null | 否 | — |
| `[].student_no` | string / null | 否 | — |
| `[].title` | string / null | 否 | — |
| `[].recipient` | string / null | 否 | — |
| `[].content` | string / null | 否 | — |
| `[].extra_request` | string / null | 否 | — |
| `[].attachments` | object[] | 否 | 附件列表 [{file, name, size}] |
| `[].status` | string | 否 | 默认：`"pending"` |
| `[].created_at` | string (date-time) / null | 否 | — |
| `[].reviewer_name` | string / null | 否 | — |
| `[].reviewed_at` | string (date-time) / null | 否 | — |
| `[].reject_reason` | string / null | 否 | — |
| `[].correction_reason` | string / null | 否 | — |
| `[].result_original_name` | string / null | 否 | — |
| `[].results` | object[] | 否 | 成品列表 [{index, name, size}] |

[通用认证与错误处理](api)

---

## 提交报送盖章申请

```http
POST /api/submissions
```

**访问条件：** 需登录

学生提交报送盖章申请（multipart form）

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_submit_application_api_submissions_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `title` | string | 是 | 报送事项；最短长度：`1`；最长长度：`200` |
| `recipient` | string | 否 | 报送单位；默认：`""`；最长长度：`200` |
| `content` | string | 否 | 描述与要求；默认：`""`；最长长度：`3000` |
| `extra_request` | string | 否 | 备注；默认：`""`；最长长度：`1000` |
| `attachments` | string[] | 否 | 依据/范本附件，最多 5 个；默认：`[]` |
| `confirmed` | boolean | 否 | 是否确认信息真实并已联系班委；默认：`false` |
| `attachment_originals` | string[] | 否 | 处理前原图，仅管理员下载；默认：`[]` |
| `attachment_original_indexes` | integer[] | 否 | 每份原图对应的附件下标，与原图一一配对；默认：`[]` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CertificateRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `kind` | string | 否 | 默认：`"certificate"` |
| `student_id` | integer | 是 | — |
| `student_name` | string / null | 否 | — |
| `student_no` | string / null | 否 | — |
| `title` | string / null | 否 | — |
| `recipient` | string / null | 否 | — |
| `content` | string / null | 否 | — |
| `extra_request` | string / null | 否 | — |
| `attachments` | object[] | 否 | 附件列表 [{file, name, size}] |
| `status` | string | 否 | 默认：`"pending"` |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reject_reason` | string / null | 否 | — |
| `correction_reason` | string / null | 否 | — |
| `result_original_name` | string / null | 否 | — |
| `results` | object[] | 否 | 成品列表 [{index, name, size}] |

[通用认证与错误处理](api)

---

## 查看我的申请附件

```http
GET /api/submissions/{req_id}/attachment/{index}
```

**访问条件：** 需登录

学生查看自己提交的附件

是 PDF 就盖隐写水印（来源码 crt，file_id 指向 certificate_requests.id）：
依据/范本是学生自己传的，系统只是转手发出去，泄出去也要能查出「谁取走的」。
图片按原字节发。预览与下载分开记 action（view / download），靠 download 参数区分。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |
| `index` | path | 是 | integer | 附件下标；最小值：`0` |
| `download` | query | 否 | boolean | true=作为附件下载，false=浏览器内预览；默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 报送材料申请附件哈希（本人，仅非水印文件）

```http
GET /api/submissions/{req_id}/attachment/{index}/hash
```

**访问条件：** 需登录

权限同 my_attachment；PDF 下载时会盖水印，不提供哈希

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |
| `index` | path | 是 | integer | 附件下标；最小值：`0` |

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

## 修改报送材料申请（未办结时）

```http
PUT /api/submissions/{req_id}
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

模型：`Body_update_application_api_submissions__req_id__put`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `title` | string | 是 | 报送事项；最短长度：`1`；最长长度：`200` |
| `recipient` | string | 否 | 报送单位；默认：`""`；最长长度：`200` |
| `content` | string | 否 | 描述与要求；默认：`""`；最长长度：`3000` |
| `extra_request` | string | 否 | 备注；默认：`""`；最长长度：`1000` |
| `attachments` | string[] / null | 否 | — |
| `attachment_originals` | string[] | 否 | 处理前原图，仅管理员下载；默认：`[]` |
| `attachment_original_indexes` | integer[] | 否 | 每份原图对应的附件下标，与原图一一配对；默认：`[]` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CertificateRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `kind` | string | 否 | 默认：`"certificate"` |
| `student_id` | integer | 是 | — |
| `student_name` | string / null | 否 | — |
| `student_no` | string / null | 否 | — |
| `title` | string / null | 否 | — |
| `recipient` | string / null | 否 | — |
| `content` | string / null | 否 | — |
| `extra_request` | string / null | 否 | — |
| `attachments` | object[] | 否 | 附件列表 [{file, name, size}] |
| `status` | string | 否 | 默认：`"pending"` |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reject_reason` | string / null | 否 | — |
| `correction_reason` | string / null | 否 | — |
| `result_original_name` | string / null | 否 | — |
| `results` | object[] | 否 | 成品列表 [{index, name, size}] |

[通用认证与错误处理](api)

---

## 撤销报送材料申请（待受理时）

```http
DELETE /api/submissions/{req_id}
```

**访问条件：** 需登录

申请人自己撤：**只有「待受理」能撤**，直接删掉记录和盘上的附件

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

## 下载一份成品报送材料（本人或管理员）

```http
GET /api/submissions/{req_id}/result/{index}
```

**访问条件：** 需登录

单份成品直接下

**裸 PDF 一律盖隐写水印**（来源码 crt，file_id 指向 certificate_requests.id），
令牌记「谁、何时、下载了哪一单」，外流后把文件传回溯源接口就能查出来。
成品只收 PDF 与压缩包，压缩包按原字节发；单独上传的 PDF 末页左下角加印逐文件校验码，
7pt 浅灰色，距左、下边约6毫米，不另加页码；打包下载采用相同的码。

`download=false`（默认）回 inline，给页面上的预览用；带 `download=1` 才是
下载。两种都记一条下发记录，动作分开写，免得「谁只是看了一眼」被当成下载。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |
| `index` | path | 是 | integer | — |
| `download` | query | 否 | boolean | 默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 删除一份成品报送材料（管理员）

```http
DELETE /api/submissions/{req_id}/result/{index}
```

**访问条件：** 管理员

传错了、传重了要能撤掉一份

删完一份不剩的话，申请人那边的按钮会自动退回「成品上传中」。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |
| `index` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 成品报送材料哈希（本人或管理员，仅非水印文件）

```http
GET /api/submissions/{req_id}/result/{index}/hash
```

**访问条件：** 需登录

权限同 download_result；PDF 下载时会加印校验码并盖水印，不提供哈希

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |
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

## 打包下载成品报送材料（本人或管理员）

```http
GET /api/submissions/{req_id}/results/zip
```

**访问条件：** 需登录

多份成品打成一个 zip

包里的 PDF **逐份盖水印**（同一个令牌）：不然打个包就把「裸 PDF 必带水印」
这条口径绕过去了。成品本身是压缩包的，原样放进包里，不再套第二层。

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

## 查看申请附件（管理员）

```http
GET /api/submissions/{req_id}/attachment/{index}/admin
```

**访问条件：** 管理员

管理员查看某条申请的依据/范本

是 PDF 就盖隐写水印（来源码 crt，file_id 指向 certificate_requests.id），
令牌记的是下这份文件的管理员。图片按原字节发。预览与下载分开记 action。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |
| `index` | path | 是 | integer | 附件下标；最小值：`0` |
| `download` | query | 否 | boolean | true=作为附件下载，false=浏览器内预览；默认：`false` |
| `original` | query | 否 | boolean | 下载处理前原图，仅管理员可用；默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 报送材料申请附件哈希（管理员，仅非水印文件）

```http
GET /api/submissions/{req_id}/attachment/{index}/admin/hash
```

**访问条件：** 管理员

权限同 admin_attachment；PDF 下载时会盖水印，不提供哈希

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |
| `index` | path | 是 | integer | 附件下标；最小值：`0` |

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

## 打包下载依据/范本（申请人本人或管理员）

```http
GET /api/submissions/{req_id}/attachments/zip
```

**访问条件：** 需登录

把这条申请的依据/范本打成一个 zip 带走

学生一次交五个附件是常事，审核的人一个个点开、再一个个另存太费事；
多附件时前端直接给这个口子。**申请人本人也能打**：交上去的东西自己留个底、
或者转给别人对一下都用得上。班委仍然不行 —— 附件内容对他们一律不可见，
与列表脱敏是同一口径。

压缩包里保留原始文件名，重名的自动加序号（同名文件存一起，解压时后一个
会把前一个盖掉）。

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

## 补录依据/范本附件（管理员）

```http
POST /api/submissions/{req_id}/attachments
```

**访问条件：** 管理员

学生提交时依据/范本是选填的，没交或交得不够，由管理员补上。

只**追加**不替换：替换会把学生原来那批冲掉，补一个丢两个。累计最多 5 个，
与提交时同一个上限。补材料不改变审核状态，也不发通知 —— 请假补报送材料也是这个口径。
已撤销的单子不给补，那条记录只剩下归档的意义。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_append_attachments_api_submissions__req_id__attachments_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `files` | string[] | 是 | 依据/范本附件，累计不超过 5 个 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CertificateRequestResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `kind` | string | 否 | 默认：`"certificate"` |
| `student_id` | integer | 是 | — |
| `student_name` | string / null | 否 | — |
| `student_no` | string / null | 否 | — |
| `title` | string / null | 否 | — |
| `recipient` | string / null | 否 | — |
| `content` | string / null | 否 | — |
| `extra_request` | string / null | 否 | — |
| `attachments` | object[] | 否 | 附件列表 [{file, name, size}] |
| `status` | string | 否 | 默认：`"pending"` |
| `created_at` | string (date-time) / null | 否 | — |
| `reviewer_name` | string / null | 否 | — |
| `reviewed_at` | string (date-time) / null | 否 | — |
| `reject_reason` | string / null | 否 | — |
| `correction_reason` | string / null | 否 | — |
| `result_original_name` | string / null | 否 | — |
| `results` | object[] | 否 | 成品列表 [{index, name, size}] |

[通用认证与错误处理](api)

---

## 受理申请（管理员）

```http
POST /api/submissions/{req_id}/accept
```

**访问条件：** 管理员

受理：这份材料看过了，可以进入审批

前端在管理员打开附件时顺手发一个，另有一个「受理」按钮兜底 —— 报送材料的附件是
**可选**的，一条没带附件的申请没有「打开材料」这个动作，只靠自动受理会永久卡死。
已经受理过的原样返回（幂等）。

**不发通知**（用户口径）：受理只是审批人自己的一步，学生那边只看到状态变了；
也不碰 reviewer_no / reviewed_at —— 那是审批结果的一部分。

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

## 撤回受理（管理员）

```http
POST /api/submissions/{req_id}/unaccept
```

**访问条件：** 管理员

受理点错了的回头路：已受理 → 待受理

只退受理，不动审批结果 —— 已办结（通过/驳回）的单子本来就退不回来：审批一旦
发出（通知已推送、成品 PDF 已上传），静默改写等于篡改已发出的正式单据
（与「补签字不重审」同一条口径）。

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

## 退回补正（管理员）

```http
POST /api/submissions/{req_id}/correcting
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

模型：`CertificateCorrectRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `reason` | string | 是 | 要补什么材料；最短长度：`1`；最长长度：`500` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 通过申请（管理员）

```http
POST /api/submissions/{req_id}/approve
```

**访问条件：** 管理员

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

## 驳回申请（管理员）

```http
POST /api/submissions/{req_id}/reject
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`CertificateRejectRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `reason` | string | 是 | 驳回理由；最短长度：`1`；最长长度：`500` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 撤销已通过的申请（管理员）

```http
POST /api/submissions/{req_id}/revoke
```

**访问条件：** 管理员

把一条已通过的申请撤了：状态变成「已撤销」，申请人不能再编辑、不再下载成品

**撤销是终态，没有反向操作**：撤销后它也不能再批，成品也不能再上传（上传接口
要求已通过）。要发通知 —— 申请人可能已经拿到打印件，不喊一声不会知道作废了。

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

## 上传成品报送材料（管理员，最多 5 份）

```http
POST /api/submissions/{req_id}/results
```

**访问条件：** 管理员

管理员上传成品报送材料，**追加**到已有的成品里，最多 5 份

一份报送材料可能是正本 + 副本，也可能是整包扫描件压成一个 zip，所以按列表存。
只有从「一份都没有」变成「有」的时候才通知申请人 —— 一次补传三份不该发三条。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `req_id` | path | 是 | integer | — |

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_upload_results_api_submissions__req_id__results_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `files` | string[] | 是 | 成品 PDF / 压缩包 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)
