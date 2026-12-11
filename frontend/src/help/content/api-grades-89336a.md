# API · 成绩

[返回 API 总览](api) · 13 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 解析成绩 Excel 并预览（班委及以上，不写库）

```http
POST /api/grades/import/preview
```

**访问条件：** 班委及以上

上传 Excel，返回识别结果与逐行结论（不写库，10 分钟内有效）

认不出的人、填错的格子都在返回里；确认入库时不再重新解析。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `sheet_name` | query | 否 | string / null | 工作表名，留空用第一张 |

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_import_preview_api_grades_import_preview_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `file` | string | 是 | Excel 文件 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`GradePreviewResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `token` | string | 是 | — |
| `sheet_name` | string | 是 | — |
| `available_sheets` | string[] | 是 | — |
| `columns` | GradeColumnPreview[] | 是 | — |
| `columns[].name` | string | 是 | — |
| `columns[].keep_default` | boolean | 否 | 默认：`true` |
| `columns[].suggest_pass_fail` | boolean | 否 | 默认：`false` |
| `columns[].sample` | string[] | 否 | 前几个非空值，帮班委判断该不该勾 |
| `sample_rows` | object[] | 否 | 前几行的原样回显：{学号, 姓名, 列名: 原值} |
| `student_count` | integer | 否 | 学号非空、能解析的行数；默认：`0` |
| `matched_count` | integer | 否 | 其中学号能在名单里找到的；默认：`0` |
| `unmatched` | GradeUnmatchedRow[] | 否 | — |
| `unmatched[].row` | integer | 是 | — |
| `unmatched[].student_no` | string | 否 | 默认：`""` |
| `unmatched[].student_name` | string | 否 | 默认：`""` |
| `unmatched[].reason` | string | 是 | — |
| `name_mismatch` | GradeNameMismatchRow[] | 否 | — |
| `name_mismatch[].row` | integer | 是 | — |
| `name_mismatch[].student_no` | string | 是 | — |
| `name_mismatch[].excel_name` | string | 是 | — |
| `name_mismatch[].db_name` | string | 是 | — |
| `duplicates` | GradeDuplicateRow[] | 否 | — |
| `duplicates[].row` | integer | 是 | — |
| `duplicates[].student_no` | string | 是 | — |
| `problems` | GradeProblemRow[] | 否 | — |
| `problems[].row` | integer | 是 | — |
| `problems[].student_no` | string | 否 | 默认：`""` |
| `problems[].column` | string | 否 | 默认：`""` |
| `problems[].raw` | string | 否 | 默认：`""` |
| `problems[].reason` | string | 是 | — |
| `mark_values` | string[] | 否 | 允许的标记词表。服务端是唯一口径，前端照它显示、不再自己抄一份 |
| `warnings` | string[] | 否 | — |

[通用认证与错误处理](api)

---

## 确认录入成绩（班委及以上）

```http
POST /api/grades/import
```

**访问条件：** 班委及以上

按预览令牌把成绩写进库，然后给有成绩的学生发通知

subjects 是**保留**的科目名（勾掉的列连数据一起不要）：必须是预览里出现过的，
瞎传一个名字会让那一列静默变成 0 条成绩。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`GradeImportConfirm`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `token` | string | 是 | 预览令牌 |
| `name` | string | 是 | 测试名称；最长长度：`100` |
| `tested_at` | string (date) | 是 | 测试日期（YYYY-MM-DD） |
| `remark` | string | 否 | 备注；默认：`""`；最长长度：`2000` |
| `subjects` | string[] | 是 | 要录入的科目名，顺序即列序；最少项数：`1` |
| `subject_modes` | object | 否 | 科目名 → score / pass_fail，没给的按计分 |
| `subject_full_scores` | object | 否 | 科目名 → 满分，没给的按 100（只对计分科目有意义） |
| `notify` | boolean | 否 | 录入后要不要给这些学生发通知；默认：`true` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`GradeImportResultResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `test_id` | integer | 是 | — |
| `name` | string | 是 | — |
| `subject_count` | integer | 是 | — |
| `student_count` | integer | 是 | — |
| `cell_count` | integer | 是 | — |
| `skipped` | integer | 否 | 没入库的行数（学号对不上 + 表内重复）；默认：`0` |
| `message` | string | 是 | — |
| `warnings` | string[] | 否 | — |

[通用认证与错误处理](api)

---

## 成绩列表（班委及以上）

```http
GET /api/grades
```

**访问条件：** 班委及以上

列表只带两个聚合计数，不带明细（明细走 GET /{test_id}）

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `keyword` | query | 否 | string / null | 按考试名称模糊搜索 |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`20`；最小值：`1`；最大值：`100` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`GradeListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `page` | integer | 是 | — |
| `page_size` | integer | 是 | — |
| `items` | GradeListItem[] | 是 | — |
| `items[].id` | integer | 是 | — |
| `items[].name` | string | 是 | — |
| `items[].tested_at` | string (date) | 是 | — |
| `items[].remark` | string | 否 | 默认：`""` |
| `items[].creator_no` | string | 否 | 默认：`""` |
| `items[].creator_name` | string | 否 | 默认：`""` |
| `items[].created_at` | string (date-time) / null | 否 | — |
| `items[].subject_count` | integer | 否 | 默认：`0` |
| `items[].student_count` | integer | 否 | 默认：`0` |

[通用认证与错误处理](api)

---

## 我的成绩（学生）

```http
GET /api/grades/mine
```

**访问条件：** 需登录；需绑定学生档案

只看自己的。**接口里没有任何能带别人学号的参数** —— 越权在形状上就不可能

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `keyword` | query | 否 | string | 按考试名称模糊搜索；默认：`""` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`MyGradeItem[]`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `[].test_id` | integer | 是 | — |
| `[].name` | string | 是 | — |
| `[].tested_at` | string (date) | 是 | — |
| `[].remark` | string | 否 | 默认：`""` |
| `[].scores` | MyGradeEntry[] | 否 | — |
| `[].scores[].subject` | string | 是 | — |
| `[].scores[].value` | string | 否 | 数字，或缺考/免修/缓考/违纪；空串 = 没录；默认：`""` |
| `[].scores[].mode` | string | 否 | score=计分 / pass_fail=通过制；默认：`"score"` |
| `[].scores[].rank_percent` | number / null | 否 | 排在前百分之几；算不出来就是 null |

[通用认证与错误处理](api)

---

## 学生详情中的考试成绩汇总（班委及以上）

```http
GET /api/grades/student/{student_id}
```

**访问条件：** 班委及以上

按考试日期、ID 倒序，每场保留全部科目；只返回该学生的成绩与个人百分位。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |
| `keyword` | query | 否 | string | 按考试名称搜索；默认：`""` |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`10`；最小值：`1`；最大值：`100` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`StudentGradePage`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | 该学生有成绩记录且匹配考试名的考试场数 |
| `page` | integer | 是 | — |
| `page_size` | integer | 是 | — |
| `items` | StudentGradeItem[] | 否 | — |
| `items[].test_id` | integer | 是 | — |
| `items[].name` | string | 是 | — |
| `items[].tested_at` | string (date) | 是 | — |
| `items[].remark` | string | 否 | 默认：`""` |
| `items[].scores` | StudentGradeEntry[] | 否 | — |
| `items[].scores[].subject` | string | 是 | — |
| `items[].scores[].value` | string | 否 | 数字，或缺考/免修/缓考/违纪；空串 = 没录；默认：`""` |
| `items[].scores[].mode` | string | 否 | score=计分 / pass_fail=通过制；默认：`"score"` |
| `items[].scores[].rank_percent` | number / null | 否 | 排在前百分之几；算不出来就是 null |
| `items[].scores[].subject_id` | integer | 是 | — |
| `items[].scores[].full_score` | number / null | 否 | 计分科目满分；通过制为 null |
| `items[].scores[].result` | string | 是 | 及格、不及格、通过、不通过、未录入或原标记 |
| `items[].scores[].passed` | boolean / null | 否 | 仅数字成绩、通过制有布尔值，未录入和标记为 null |

[通用认证与错误处理](api)

---

## 成绩明细（班委及以上）

```http
GET /api/grades/{test_id}
```

**访问条件：** 班委及以上

测试信息 + 科目列表 + 每个学生每格的成绩（每行每科都给键，空串 = 没录）

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `test_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`GradeDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `name` | string | 是 | — |
| `tested_at` | string (date) | 是 | — |
| `remark` | string | 否 | 默认：`""` |
| `creator_no` | string | 否 | 默认：`""` |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `subjects` | GradeSubjectResponse[] | 否 | — |
| `subjects[].id` | integer | 是 | — |
| `subjects[].name` | string | 是 | — |
| `subjects[].sort` | integer | 否 | 默认：`0` |
| `subjects[].mode` | string | 否 | score=计分 / pass_fail=通过制；默认：`"score"` |
| `subjects[].full_score` | number | 否 | 满分；决定及格线与分数段划分；默认：`100` |
| `rows` | GradeDetailRow[] | 否 | — |
| `rows[].student_no` | string | 是 | — |
| `rows[].student_name` | string | 否 | 默认：`""` |
| `rows[].in_roster` | boolean | 否 | 还在学生表里；false = 只剩成绩里的快照（已删档）；默认：`true` |
| `rows[].school_status` | string | 否 | 默认：`""` |
| `rows[].values` | object | 否 | 键是 str(subject_id)，值是归一化后的成绩文本；空串 = 这格没录。**每行每科都给键**（不省略），前端 `row.values[String(s.id)]` 才不会踩到 undefined |
| `mark_values` | string[] | 否 | — |
| `subject_count` | integer | 否 | 默认：`0` |
| `student_count` | integer | 否 | 默认：`0` |

[通用认证与错误处理](api)

---

## 改测试信息（班委及以上）

```http
PATCH /api/grades/{test_id}
```

**访问条件：** 班委及以上

名称 / 日期 / 备注，传了才改（明细页改完就地刷新，所以回整个明细）

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `test_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`GradeTestUpdate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `name` | string / null | 否 | — |
| `tested_at` | string (date) / null | 否 | — |
| `remark` | string / null | 否 | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`GradeDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `name` | string | 是 | — |
| `tested_at` | string (date) | 是 | — |
| `remark` | string | 否 | 默认：`""` |
| `creator_no` | string | 否 | 默认：`""` |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `subjects` | GradeSubjectResponse[] | 否 | — |
| `subjects[].id` | integer | 是 | — |
| `subjects[].name` | string | 是 | — |
| `subjects[].sort` | integer | 否 | 默认：`0` |
| `subjects[].mode` | string | 否 | score=计分 / pass_fail=通过制；默认：`"score"` |
| `subjects[].full_score` | number | 否 | 满分；决定及格线与分数段划分；默认：`100` |
| `rows` | GradeDetailRow[] | 否 | — |
| `rows[].student_no` | string | 是 | — |
| `rows[].student_name` | string | 否 | 默认：`""` |
| `rows[].in_roster` | boolean | 否 | 还在学生表里；false = 只剩成绩里的快照（已删档）；默认：`true` |
| `rows[].school_status` | string | 否 | 默认：`""` |
| `rows[].values` | object | 否 | 键是 str(subject_id)，值是归一化后的成绩文本；空串 = 这格没录。**每行每科都给键**（不省略），前端 `row.values[String(s.id)]` 才不会踩到 undefined |
| `mark_values` | string[] | 否 | — |
| `subject_count` | integer | 否 | 默认：`0` |
| `student_count` | integer | 否 | 默认：`0` |

[通用认证与错误处理](api)

---

## 删除整次测试（班委及以上）

```http
DELETE /api/grades/{test_id}
```

**访问条件：** 班委及以上

删整次测试：明细 → 科目 → 测试，一次提交

**顺序不能动**：SQLite 默认不开外键约束（database.py 没开 PRAGMA），
先删父行的话子行就留在库里成了孤儿 —— 谁也删不掉、还占着「录入人数」的聚合。
同 api/polls.py 删投票的写法（那边也是逐表 delete 再删主表）。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `test_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 单科统计（班委及以上）

```http
GET /api/grades/{test_id}/stats
```

**访问条件：** 班委及以上

单科的平均分 / 最高 / 最低 / 及格率 / 分数段（通过制科目是「通过率」）。

**只有单科，没有总分、也没有跨科合计** —— 这个模块里不存在总分这个概念。
学生在「我的信息 → 我的成绩」里只看得到自己那一格的位次，
班级层面的这些数一律班委及以上（用户口径）。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `test_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`GradeStatsResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `test_id` | integer | 是 | — |
| `name` | string | 是 | — |
| `tested_at` | string (date) | 是 | — |
| `subjects` | GradeSubjectStat[] | 否 | — |
| `subjects[].subject_id` | integer | 是 | — |
| `subjects[].name` | string | 是 | — |
| `subjects[].mode` | string | 否 | 默认：`"score"` |
| `subjects[].full_score` | number | 否 | 默认：`100` |
| `subjects[].scored_count` | integer | 否 | 默认：`0` |
| `subjects[].marked_count` | integer | 否 | 默认：`0` |
| `subjects[].blank_count` | integer | 否 | 默认：`0` |
| `subjects[].avg` | number / null | 否 | — |
| `subjects[].max` | number / null | 否 | — |
| `subjects[].min` | number / null | 否 | — |
| `subjects[].pass_count` | integer | 否 | 默认：`0` |
| `subjects[].ranges` | GradeRangeBucket[] | 否 | — |
| `subjects[].ranges[].label` | string | 是 | — |
| `subjects[].ranges[].count` | integer | 否 | 默认：`0` |
| `subjects[].passed_count` | integer | 否 | 默认：`0` |
| `subjects[].failed_count` | integer | 否 | 默认：`0` |
| `subjects[].pass_rate` | number / null | 否 | 百分比，0~100 |
| `roster_count` | integer | 否 | 统计范围内的人数（名单上的 + 已删档但有成绩的）；默认：`0` |

[通用认证与错误处理](api)

---

## 加一科（班委及以上）

```http
POST /api/grades/{test_id}/subjects
```

**访问条件：** 班委及以上

只建一行科目，格子按需补（新科目下所有人都还没成绩）

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `test_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`GradeSubjectCreate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `name` | string | 是 | 科目名；最长长度：`50` |
| `mode` | string | 否 | score=计分 / pass_fail=通过制；默认：`"score"` |
| `full_score` | number | 否 | 满分（只对计分科目有意义）；默认：`100`；须大于：`0.0` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`GradeSubjectResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `name` | string | 是 | — |
| `sort` | integer | 否 | 默认：`0` |
| `mode` | string | 否 | score=计分 / pass_fail=通过制；默认：`"score"` |
| `full_score` | number | 否 | 满分；决定及格线与分数段划分；默认：`100` |

[通用认证与错误处理](api)

---

## 改一科的形态 / 满分（班委及以上）

```http
PATCH /api/grades/{test_id}/subjects/{subject_id}
```

**访问条件：** 班委及以上

改某科记分数还是记通过 / 不通过，以及满分是多少（满分决定及格线与分数段）。

改形态前先看那一科**已有的数据跟不跟新形态对得上**：有分数却要改成通过制、
有「通过 / 不通过」却要改成计分，一律拒绝并说清是哪一科、有多少条。
**不做静默清空** —— 那是在替班委删数据：他点一下「改成通过制」不该弄丢一学期的分数。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `test_id` | path | 是 | integer | — |
| `subject_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`GradeSubjectUpdate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `mode` | string / null | 否 | score=计分 / pass_fail=通过制 |
| `full_score` | number / null | 否 | 满分 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`GradeSubjectResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `name` | string | 是 | — |
| `sort` | integer | 否 | 默认：`0` |
| `mode` | string | 否 | score=计分 / pass_fail=通过制；默认：`"score"` |
| `full_score` | number | 否 | 满分；决定及格线与分数段划分；默认：`100` |

[通用认证与错误处理](api)

---

## 删一科（班委及以上）

```http
DELETE /api/grades/{test_id}/subjects/{subject_id}
```

**访问条件：** 班委及以上

删一科，连带它下面所有格子（先明细后科目，理由同删整次测试）

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `test_id` | path | 是 | integer | — |
| `subject_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 写一个格子（班委及以上）

```http
PUT /api/grades/{test_id}/scores
```

**访问条件：** 班委及以上

upsert 一个格子：没有记录就新建，清空（空串）就删除

按 (测试, 科目, 学号) 定位而不是按记录 id —— 这样「补录一个 Excel 里没有的学生」
才做得成（没有记录也有得写）。值不合法回 400 带一句具体的中文。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `test_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`GradeScoreIn`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `student_no` | string | 是 | 学号 |
| `subject_id` | integer | 是 | 科目 ID |
| `value` | string | 否 | 空串 = 清空；分数；或标记词；默认：`""` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`GradeScoreResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `student_no` | string | 是 | — |
| `subject_id` | integer | 是 | — |
| `value` | string | 是 | — |

[通用认证与错误处理](api)
