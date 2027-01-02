# API · 班级云盘

[返回 API 总览](api) · 6 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 读取班级云盘开关与空间限额（仅管理员）

```http
GET /api/space/limits
```

**访问条件：** 管理员

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 修改班级云盘开关与空间限额（仅管理员）

```http
PUT /api/space/limits
```

**访问条件：** 管理员

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`ArchiveLimitsUpdate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `enabled` | boolean | 否 | 默认：`true` |
| `personal_student_mb` | integer | 是 | 最大值：`1048576.0`；须大于：`0.0` |
| `personal_committee_mb` | integer | 是 | 最大值：`1048576.0`；须大于：`0.0` |
| `public_gb` | number | 是 | 最大值：`1048576.0`；须大于：`0.0` |
| `work_gb` | number | 是 | 最大值：`1048576.0`；须大于：`0.0` |
| `league_gb` | number | 是 | 最大值：`1048576.0`；须大于：`0.0` |
| `management_gb` | number | 是 | 最大值：`1048576.0`；须大于：`0.0` |
| `announcement_gb` | number | 是 | 最大值：`1048576.0`；须大于：`0.0` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## Prepare Archive

```http
POST /api/space/prepare
```

**访问条件：** 需登录

管理员进入时授予管理员组目录入口。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 个人空间下发留样列表（仅管理员）

```http
GET /api/space/pushes
```

**访问条件：** 管理员

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PersonalPushRecord[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].id` | integer | 是 | — |
| `[].filename` | string | 是 | — |
| `[].size` | integer | 是 | — |
| `[].target_dir` | string | 是 | — |
| `[].created_by_no` | string | 是 | — |
| `[].created_by_name` | string | 否 | 默认：`""` |
| `[].notified` | boolean | 是 | — |
| `[].success_count` | integer | 是 | — |
| `[].failure_count` | integer | 是 | — |
| `[].created_at` | string (date-time) | 是 | — |
| `[].download_url` | string | 是 | — |

[通用认证与错误处理](api)

---

## 向个人空间下发单个文件（仅管理员）

```http
POST /api/space/pushes
```

**访问条件：** 管理员

把一个文件复制到所选账号的个人空间，单次只接受一个文件

目标目录默认「下发文件」，同名文件覆盖；每个目标账号写成功/失败分别记录。
文件会先存一份留样到 PUSH_DIR，之后管理员可在「个人空间下发」里下载原件。

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_create_personal_push_api_space_pushes_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `file` | string | 是 | — |
| `targets` | string | 是 | — |
| `target_dir` | string | 否 | 默认：`"下发文件"` |
| `notify` | boolean | 否 | 默认：`true` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PersonalPushCreated`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `filename` | string | 是 | — |
| `size` | integer | 是 | — |
| `target_dir` | string | 是 | — |
| `created_by_no` | string | 是 | — |
| `created_by_name` | string | 否 | 默认：`""` |
| `notified` | boolean | 是 | — |
| `success_count` | integer | 是 | — |
| `failure_count` | integer | 是 | — |
| `created_at` | string (date-time) | 是 | — |
| `download_url` | string | 是 | — |
| `results` | PersonalPushResultItem[] | 否 | 默认：`[]` |
| `results[].student_no` | string | 是 | — |
| `results[].name` | string | 否 | 默认：`""` |
| `results[].success` | boolean | 是 | — |
| `results[].error` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## 下载个人空间下发留样文件（仅管理员）

```http
GET /api/space/pushes/{batch_id}/download
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `batch_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)
