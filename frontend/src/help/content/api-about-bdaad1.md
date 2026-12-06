# API · 关于班级

[返回 API 总览](api) · 1 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 班级概况（公开：人数、性别分布、班委名单、简介）

```http
GET /api/about
```

**访问条件：** 可匿名访问；登录后可附加本人状态

公开页：返回的人数统计与班委名单不含任何联系方式或学号

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`AboutResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `gender` | object | 是 | — |
| `committee` | CommitteeMember[] | 是 | — |
| `committee[].name` | string | 是 | — |
| `committee[].position` | string | 是 | — |
| `version` | string | 否 | 默认：`""` |
| `intro` | AboutIntro | 否 | — |
| `intro.enabled` | boolean | 否 | 默认：`false` |
| `intro.markdown` | string | 否 | 默认：`""` |
| `roster_enabled` | boolean | 否 | 默认：`true` |

[通用认证与错误处理](api)

---
