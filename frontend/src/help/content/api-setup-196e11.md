# API · 初始化

[返回 API 总览](api) · 2 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 初始化状态

```http
GET /api/setup/state
```

**访问条件：** 需登录

还差不差东西

只读，任何登录用户都能问（完成后前端偶尔还会问一次，返回 needs_setup=false）。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`SetupStateResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `needs_setup` | boolean | 是 | — |
| `has_students` | boolean | 是 | — |
| `students` | SetupStudentItem[] | 否 | 默认：`[]` |
| `students[].student_no` | string | 是 | — |
| `students[].name` | string | 是 | — |

[通用认证与错误处理](api)

---

## 完成初始化：指定管理员并废止临时账号

```http
POST /api/setup/finish
```

**访问条件：** 需登录

把指定学号设为管理员；条件满足则当场删掉临时账号

只允许**临时账号自己**调：不然这就成了管理员改角色的一个侧门，
绕过了系统管理页那套操作日志。真实的提权走 PUT /api/admin/users/{no}/role。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`SetupFinishRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `admin_student_no` | string | 是 | 最短长度：`1`；最长长度：`20` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---
