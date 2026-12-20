# API · 班级云盘

[返回 API 总览](api) · 3 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 读取班级云盘开关与空间限额（仅管理员）

```http
GET /api/work-archive/limits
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
PUT /api/work-archive/limits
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
POST /api/work-archive/prepare
```

**访问条件：** 需登录

管理员进入时授予管理员组目录入口。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)
