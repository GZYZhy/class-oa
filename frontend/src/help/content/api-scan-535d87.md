# API · 扫描件

[返回 API 总览](api) · 3 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 扫描件增强：自动裁边 + 去阴影变白

```http
POST /api/scan/enhance
```

**访问条件：** 需登录

需要登录；Cookie 会话和 Bearer 令牌均可，令牌权限取签发范围与账号角色中较低者。

返回 image/jpeg 二进制而不是 JSON，前端拿 blob 直接 `URL.createObjectURL`。
判定结果在响应头：`X-Scan-Cropped` 为 1 表示找到纸面并做了透视矫正，
`X-Scan-Strength` 是实际生效的档位（彩色纸面会把 normal 自动降成 preserve）。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `strength` | query | 否 | string | 白化强度：light 轻 / normal 标准 / strong 强 / preserve 保色；默认：`"normal"`；格式：`^(light&#124;normal&#124;strong&#124;preserve)$` |
| `crop` | query | 否 | boolean | 是否自动裁边（关掉就只做白化）；默认：`true` |

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_enhance_scan_api_scan_enhance_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `file` | string | 是 | 原始照片（jpg/png/bmp/webp） |

### 响应

**200 · 处理后的图片，不是 JSON**

媒体类型：`image/jpeg`；模型：`string (binary)`。

[通用认证与错误处理](api)

---

## 扫描件提亮：只去阴影变白，不动画面几何

```http
POST /api/scan/whiten
```

**访问条件：** 需登录

需要登录。只做背景归一化，不找纸边、不透视矫正、不裁切，输出尺寸与原图一致。

和 `/enhance?crop=false` 效果相同，单独开一个是为了前端的「只提亮」按钮不用
再传一个 false —— 少一个可以传错的参数。

返回 image/jpeg 二进制，`X-Scan-Strength` 是实际生效的档位。这个接口不看纸色、
不会把 normal 自动降成 preserve（那一步依赖裁边后才知道的纸面区域），要保色
就自己传 preserve，否则蓝底证件会被当阴影压白。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `strength` | query | 否 | string | 白化强度：light 轻 / normal 标准 / strong 强 / preserve 保色；默认：`"normal"`；格式：`^(light&#124;normal&#124;strong&#124;preserve)$` |

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_whiten_scan_api_scan_whiten_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `file` | string | 是 | 原始照片（jpg/png/bmp/webp） |

### 响应

**200 · 处理后的图片，不是 JSON**

媒体类型：`image/jpeg`；模型：`string (binary)`。

[通用认证与错误处理](api)

---

## 可用的白化档位

```http
GET /api/scan/strengths
```

**访问条件：** 需登录

档位清单，供前端做下拉框；带默认项标记，省得前端再硬编码一份对不上的。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`StrengthList`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `strengths` | StrengthOption[] | 是 | — |
| `strengths[].value` | string | 是 | — |
| `strengths[].label` | string | 是 | — |
| `strengths[].default` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---
