# API · 电子名单

[返回 API 总览](api) · 10 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 电子名单列表（班委只读，管理员及名单管理人可管理）

```http
GET /api/checklists
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `keyword` | query | 否 | string | 默认：`""` |
| `state` | query | 否 | string | 默认：`"all"`；格式：`^(all&#124;active&#124;archived)$` |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 新建电子名单（班委及以上）

```http
POST /api/checklists
```

**访问条件：** 班委及以上

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`ChecklistInput`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `title` | string | 是 | 最短长度：`1`；最长长度：`120` |
| `description` | string | 否 | 默认：`""`；最长长度：`2000` |
| `targets` | string[] | 是 | 最少项数：`1`；最多项数：`500` |
| `columns` | ChecklistColumnInput[] | 是 | 最少项数：`1`；最多项数：`20` |
| `columns[].id` | integer / null | 否 | — |
| `columns[].title` | string | 是 | 最短长度：`1`；最长长度：`80` |
| `columns[].kind` | string | 否 | 可选：`check`、`text`；默认：`"check"` |
| `columns[].description` | string | 否 | 默认：`""`；最长长度：`300` |
| `manager_nos` | string[] | 否 | 最多项数：`100` |
| `revision` | integer / null | 否 | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 电子名单详情（班委及以上）

```http
GET /api/checklists/{sheet_id}
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `sheet_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 调整电子名单及共同管理人（创建人或管理员）

```http
PUT /api/checklists/{sheet_id}
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `sheet_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`ChecklistInput`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `title` | string | 是 | 最短长度：`1`；最长长度：`120` |
| `description` | string | 否 | 默认：`""`；最长长度：`2000` |
| `targets` | string[] | 是 | 最少项数：`1`；最多项数：`500` |
| `columns` | ChecklistColumnInput[] | 是 | 最少项数：`1`；最多项数：`20` |
| `columns[].id` | integer / null | 否 | — |
| `columns[].title` | string | 是 | 最短长度：`1`；最长长度：`80` |
| `columns[].kind` | string | 否 | 可选：`check`、`text`；默认：`"check"` |
| `columns[].description` | string | 否 | 默认：`""`；最长长度：`300` |
| `manager_nos` | string[] | 否 | 最多项数：`100` |
| `revision` | integer / null | 否 | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 永久删除电子名单及其登记历史（创建人或管理员）

```http
DELETE /api/checklists/{sheet_id}
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `sheet_id` | path | 是 | integer | — |
| `revision` | query | 是 | integer | 最小值：`1` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 电子名单状态（归档名单监听重新开放）

```http
GET /api/checklists/{sheet_id}/status
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `sheet_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 登记单格或批量登记（名单管理人，版本冲突整批拒绝）

```http
PATCH /api/checklists/{sheet_id}/cells
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `sheet_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`ChecklistCellsInput`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `cells` | ChecklistCellInput[] | 是 | 最少项数：`1`；最多项数：`500` |
| `cells[].id` | integer | 是 | — |
| `cells[].version` | integer | 是 | 最小值：`1.0` |
| `cells[].status` | string | 是 | 可选：`pending`、`done`、`na` |
| `cells[].note` | string | 否 | 默认：`""`；最长长度：`300` |
| `cells[].text` | string | 否 | 默认：`""`；最长长度：`500` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 归档或重新开放电子名单（创建人或管理员）

```http
POST /api/checklists/{sheet_id}/archive
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `sheet_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`ChecklistArchiveInput`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `archived` | boolean | 是 | — |
| `revision` | integer | 是 | 最小值：`1.0` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 电子名单独立历史（班委及以上）

```http
GET /api/checklists/{sheet_id}/history
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `sheet_id` | path | 是 | integer | — |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 导出当前电子名单 Excel（班委及以上）

```http
GET /api/checklists/{sheet_id}/export
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `sheet_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

[通用认证与错误处理](api)
