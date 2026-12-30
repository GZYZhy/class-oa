# API · 学生信息

[返回 API 总览](api) · 20 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 学生列表（支持筛选、搜索、排序）

```http
GET /api/students
```

**访问条件：** 班委及以上

学生列表。班委只能看到允许的字段，也不能用敏感条件反查

「近期生日」「贫困生」筛选和按出生日期 / 高考分数 / 报到时间排序，都会把被隐藏
的字段重新暴露出来（哪怕只暴露顺序或是否命中），所以只给管理员用。关键词搜索
同理：见 services/student_service.py 里的 PUBLIC_KEYWORD_SEARCH_COLUMNS。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`20`；最小值：`1`；最大值：`500` |
| `keyword` | query | 否 | string / null | — |
| `gender` | query | 否 | string / null | — |
| `ethnicity` | query | 否 | string / null | — |
| `political_status` | query | 否 | string / null | — |
| `hometown` | query | 否 | string / null | — |
| `dormitory` | query | 否 | string / null | — |
| `class_position` | query | 否 | string / null | — |
| `league_position` | query | 否 | string / null | — |
| `is_poor` | query | 否 | string / null | — |
| `is_commuting` | query | 否 | string / null | — |
| `school_status` | query | 否 | string / null | — |
| `birthday_days` | query | 否 | integer / null | — |
| `sort_by` | query | 否 | string / null | — |
| `sort_order` | query | 否 | string | 默认：`"asc"` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`StudentListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `items` | StudentListItem[] | 是 | — |
| `items[].student_no` | string / null | 否 | 学号 |
| `items[].name` | string / null | 否 | 姓名 |
| `items[].gender` | string / null | 否 | 性别 |
| `items[].major` | string / null | 否 | 专业 |
| `items[].class_name` | string / null | 否 | 班级 |
| `items[].birth_date` | string (date) / null | 否 | 出生日期 |
| `items[].ethnicity` | string / null | 否 | 民族 |
| `items[].political_status` | string / null | 否 | 政治面貌 |
| `items[].hometown` | string / null | 否 | 生源地 |
| `items[].id_card` | string / null | 否 | 身份证号 |
| `items[].exam_no` | string / null | 否 | 考生号 |
| `items[].exam_category` | string / null | 否 | 考生类别 |
| `items[].subject_type` | string / null | 否 | 科类 |
| `items[].exam_type` | string / null | 否 | 考试类型 |
| `items[].admission_batch` | string / null | 否 | 录取批次 |
| `items[].gaokao_score` | integer / null | 否 | 高考总分 |
| `items[].high_school` | string / null | 否 | 毕业中学 |
| `items[].registration_status` | string / null | 否 | 报到状态 |
| `items[].registration_time` | string (date-time) / null | 否 | 报到时间 |
| `items[].school_status` | string / null | 否 | 在校状态；默认：`"正常"` |
| `items[].phone` | string / null | 否 | 本人电话 |
| `items[].family_phone` | string / null | 否 | 家庭电话 |
| `items[].qq` | string / null | 否 | QQ号码 |
| `items[].email` | string / null | 否 | 本人电子邮箱 |
| `items[].family_address` | string / null | 否 | 家庭通信地址 |
| `items[].postal_code` | string / null | 否 | 邮政编码 |
| `items[].dormitory` | string / null | 否 | 宿舍 |
| `items[].bed` | string / null | 否 | 床位 |
| `items[].class_position` | string / null | 否 | 班委职务 |
| `items[].league_position` | string / null | 否 | 团学会职务 |
| `items[].is_poor` | string / null | 否 | 是否贫困生；默认：`"否"` |
| `items[].is_commuting` | string / null | 否 | 是否走读；默认：`"否"` |
| `items[].remark` | string / null | 否 | 备注 |
| `items[].gaokao_photo` | string / null | 否 | 高考照片URL |
| `items[].on_site_photo` | string / null | 否 | 实地采集照片URL |
| `items[].id_photo` | string / null | 否 | 自备证件照URL |
| `items[].id` | integer | 是 | — |
| `items[].remark_attachments` | RemarkAttachment[] | 否 | 默认：`[]` |
| `items[].remark_attachments[].index` | integer | 否 | 默认：`0` |
| `items[].remark_attachments[].file` | string | 否 | 默认：`""` |
| `items[].remark_attachments[].name` | string | 否 | 默认：`""` |
| `items[].remark_attachments[].size` | integer | 否 | 默认：`0` |
| `items[].sensitive_hidden` | boolean | 否 | 默认：`false` |
| `items[].has_sign_photo` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 新增学生（仅管理员）

```http
POST /api/students
```

**访问条件：** 管理员

新增学生，并同步给他开一个登录账号

密码规则与批量建号（`scripts/init_users.py`）完全一致，共用 `default_password`：
身份证号后 6 位；还没有身份证号的新生（刚入学常见）退化成学号后 6 位 ——
那种情况下接口会把明文回带，因为学号后 6 位本来就不是秘密，回带是为了让
管理员知道要单独提醒谁去改密。账号建成即带「首次登录必须改密」标记。

注意：管理员事后补录身份证号**不会**改动已设的密码 —— 密码只在建号、
重置这两个时点确定，避免改个资料就把人的密码悄悄换掉。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`StudentCreate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `student_no` | string | 是 | 学号 |
| `name` | string | 是 | 姓名 |
| `gender` | string / null | 否 | 性别 |
| `major` | string / null | 否 | 专业 |
| `class_name` | string / null | 否 | 班级 |
| `birth_date` | string (date) / null | 否 | 出生日期 |
| `ethnicity` | string / null | 否 | 民族 |
| `political_status` | string / null | 否 | 政治面貌 |
| `hometown` | string / null | 否 | 生源地 |
| `id_card` | string / null | 否 | 身份证号 |
| `exam_no` | string / null | 否 | 考生号 |
| `exam_category` | string / null | 否 | 考生类别 |
| `subject_type` | string / null | 否 | 科类 |
| `exam_type` | string / null | 否 | 考试类型 |
| `admission_batch` | string / null | 否 | 录取批次 |
| `gaokao_score` | integer / null | 否 | 高考总分 |
| `high_school` | string / null | 否 | 毕业中学 |
| `registration_status` | string / null | 否 | 报到状态 |
| `registration_time` | string (date-time) / null | 否 | 报到时间 |
| `school_status` | string / null | 否 | 在校状态；默认：`"正常"` |
| `phone` | string / null | 否 | 本人电话 |
| `family_phone` | string / null | 否 | 家庭电话 |
| `qq` | string / null | 否 | QQ号码 |
| `email` | string / null | 否 | 本人电子邮箱 |
| `family_address` | string / null | 否 | 家庭通信地址 |
| `postal_code` | string / null | 否 | 邮政编码 |
| `dormitory` | string / null | 否 | 宿舍 |
| `bed` | string / null | 否 | 床位 |
| `class_position` | string / null | 否 | 班委职务 |
| `league_position` | string / null | 否 | 团学会职务 |
| `is_poor` | string / null | 否 | 是否贫困生；默认：`"否"` |
| `is_commuting` | string / null | 否 | 是否走读；默认：`"否"` |
| `remark` | string / null | 否 | 备注 |
| `gaokao_photo` | string / null | 否 | 高考照片URL |
| `on_site_photo` | string / null | 否 | 实地采集照片URL |
| `id_photo` | string / null | 否 | 自备证件照URL |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`StudentCreateResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `message` | string | 是 | — |
| `student` | StudentResponse | 是 | — |
| `student.student_no` | string / null | 否 | 学号 |
| `student.name` | string / null | 否 | 姓名 |
| `student.gender` | string / null | 否 | 性别 |
| `student.major` | string / null | 否 | 专业 |
| `student.class_name` | string / null | 否 | 班级 |
| `student.birth_date` | string (date) / null | 否 | 出生日期 |
| `student.ethnicity` | string / null | 否 | 民族 |
| `student.political_status` | string / null | 否 | 政治面貌 |
| `student.hometown` | string / null | 否 | 生源地 |
| `student.id_card` | string / null | 否 | 身份证号 |
| `student.exam_no` | string / null | 否 | 考生号 |
| `student.exam_category` | string / null | 否 | 考生类别 |
| `student.subject_type` | string / null | 否 | 科类 |
| `student.exam_type` | string / null | 否 | 考试类型 |
| `student.admission_batch` | string / null | 否 | 录取批次 |
| `student.gaokao_score` | integer / null | 否 | 高考总分 |
| `student.high_school` | string / null | 否 | 毕业中学 |
| `student.registration_status` | string / null | 否 | 报到状态 |
| `student.registration_time` | string (date-time) / null | 否 | 报到时间 |
| `student.school_status` | string / null | 否 | 在校状态；默认：`"正常"` |
| `student.phone` | string / null | 否 | 本人电话 |
| `student.family_phone` | string / null | 否 | 家庭电话 |
| `student.qq` | string / null | 否 | QQ号码 |
| `student.email` | string / null | 否 | 本人电子邮箱 |
| `student.family_address` | string / null | 否 | 家庭通信地址 |
| `student.postal_code` | string / null | 否 | 邮政编码 |
| `student.dormitory` | string / null | 否 | 宿舍 |
| `student.bed` | string / null | 否 | 床位 |
| `student.class_position` | string / null | 否 | 班委职务 |
| `student.league_position` | string / null | 否 | 团学会职务 |
| `student.is_poor` | string / null | 否 | 是否贫困生；默认：`"否"` |
| `student.is_commuting` | string / null | 否 | 是否走读；默认：`"否"` |
| `student.remark` | string / null | 否 | 备注 |
| `student.gaokao_photo` | string / null | 否 | 高考照片URL |
| `student.on_site_photo` | string / null | 否 | 实地采集照片URL |
| `student.id_photo` | string / null | 否 | 自备证件照URL |
| `student.id` | integer | 是 | — |
| `student.remark_attachments` | RemarkAttachment[] | 否 | 默认：`[]` |
| `student.remark_attachments[].index` | integer | 否 | 默认：`0` |
| `student.remark_attachments[].file` | string | 否 | 默认：`""` |
| `student.remark_attachments[].name` | string | 否 | 默认：`""` |
| `student.remark_attachments[].size` | integer | 否 | 默认：`0` |
| `student.sensitive_hidden` | boolean | 否 | 默认：`false` |
| `password` | string / null | 否 | 仅退化为学号后 6 位时返回 |
| `fallback` | boolean | 否 | 密码是否因缺身份证号而退化；默认：`false` |

[通用认证与错误处理](api)

---

## 统计数据

```http
GET /api/students/statistics
```

**访问条件：** 班委及以上

班委只拿公开范围内的分布；敏感分布（贫困、分数、年龄、考生信息）只给管理员

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 筛选下拉选项

```http
GET /api/students/filter-options
```

**访问条件：** 班委及以上

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 上报抽签（写操作日志）

```http
POST /api/students/draw
```

**访问条件：** 班委及以上

抽签结束后记一条日志

权限沿用列表接口的 committee_required。「点一回取一个」在一次会话里可能点
几十下，但那属于同一次抽签 —— 由前端在关闭弹窗时上报一次，这里只收一条。

**日志里不写抽中了谁**，详情只有人数：抽签结果是当场用掉的，把名字留下来
反而成了「谁被抽中过」的名册。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`DrawLogRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `scope` | string | 是 | 抽取范围：从表格里选 / 男生 / 女生 / 全班 |
| `count` | integer | 是 | 本次抽中的人数；最小值：`0.0` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 当前用户头像（自己的高考照片）

```http
GET /api/students/me/photo
```

**访问条件：** 需登录

u 参数仅用于前端绕过浏览器缓存（切换账号时 URL 不同），后端不使用

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `u` | query | 否 | string | 默认：`""` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 我的信息（当前登录者自己那条）

```http
GET /api/students/me
```

**访问条件：** 需登录；需绑定学生档案

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`StudentResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `student_no` | string / null | 否 | 学号 |
| `name` | string / null | 否 | 姓名 |
| `gender` | string / null | 否 | 性别 |
| `major` | string / null | 否 | 专业 |
| `class_name` | string / null | 否 | 班级 |
| `birth_date` | string (date) / null | 否 | 出生日期 |
| `ethnicity` | string / null | 否 | 民族 |
| `political_status` | string / null | 否 | 政治面貌 |
| `hometown` | string / null | 否 | 生源地 |
| `id_card` | string / null | 否 | 身份证号 |
| `exam_no` | string / null | 否 | 考生号 |
| `exam_category` | string / null | 否 | 考生类别 |
| `subject_type` | string / null | 否 | 科类 |
| `exam_type` | string / null | 否 | 考试类型 |
| `admission_batch` | string / null | 否 | 录取批次 |
| `gaokao_score` | integer / null | 否 | 高考总分 |
| `high_school` | string / null | 否 | 毕业中学 |
| `registration_status` | string / null | 否 | 报到状态 |
| `registration_time` | string (date-time) / null | 否 | 报到时间 |
| `school_status` | string / null | 否 | 在校状态；默认：`"正常"` |
| `phone` | string / null | 否 | 本人电话 |
| `family_phone` | string / null | 否 | 家庭电话 |
| `qq` | string / null | 否 | QQ号码 |
| `email` | string / null | 否 | 本人电子邮箱 |
| `family_address` | string / null | 否 | 家庭通信地址 |
| `postal_code` | string / null | 否 | 邮政编码 |
| `dormitory` | string / null | 否 | 宿舍 |
| `bed` | string / null | 否 | 床位 |
| `class_position` | string / null | 否 | 班委职务 |
| `league_position` | string / null | 否 | 团学会职务 |
| `is_poor` | string / null | 否 | 是否贫困生；默认：`"否"` |
| `is_commuting` | string / null | 否 | 是否走读；默认：`"否"` |
| `remark` | string / null | 否 | 备注 |
| `gaokao_photo` | string / null | 否 | 高考照片URL |
| `on_site_photo` | string / null | 否 | 实地采集照片URL |
| `id_photo` | string / null | 否 | 自备证件照URL |
| `id` | integer | 是 | — |
| `remark_attachments` | RemarkAttachment[] | 否 | 默认：`[]` |
| `remark_attachments[].index` | integer | 否 | 默认：`0` |
| `remark_attachments[].file` | string | 否 | 默认：`""` |
| `remark_attachments[].name` | string | 否 | 默认：`""` |
| `remark_attachments[].size` | integer | 否 | 默认：`0` |
| `sensitive_hidden` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 指定学生照片

```http
GET /api/students/{student_id}/photo
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |
| `type` | query | 否 | string | gaokao=高考照片, on_site=实地采集, id=自备证件照；默认：`"gaokao"` |
| `v` | query | 否 | string | 默认：`""` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 上传/替换学生照片（仅管理员）

```http
POST /api/students/{student_id}/photo
```

**访问条件：** 管理员

传新照片就换掉旧的；旧文件在提交成功之后才删

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |
| `type` | query | 否 | string | gaokao=高考照片, on_site=实地采集, id=自备证件照；默认：`"gaokao"` |

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_upload_student_photo_api_students__student_id__photo_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `file` | string | 是 | 照片文件 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 删除学生照片（仅管理员）

```http
DELETE /api/students/{student_id}/photo
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |
| `type` | query | 否 | string | gaokao=高考照片, on_site=实地采集, id=自备证件照；默认：`"gaokao"` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 学生详情

```http
GET /api/students/{student_id}
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`StudentResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `student_no` | string / null | 否 | 学号 |
| `name` | string / null | 否 | 姓名 |
| `gender` | string / null | 否 | 性别 |
| `major` | string / null | 否 | 专业 |
| `class_name` | string / null | 否 | 班级 |
| `birth_date` | string (date) / null | 否 | 出生日期 |
| `ethnicity` | string / null | 否 | 民族 |
| `political_status` | string / null | 否 | 政治面貌 |
| `hometown` | string / null | 否 | 生源地 |
| `id_card` | string / null | 否 | 身份证号 |
| `exam_no` | string / null | 否 | 考生号 |
| `exam_category` | string / null | 否 | 考生类别 |
| `subject_type` | string / null | 否 | 科类 |
| `exam_type` | string / null | 否 | 考试类型 |
| `admission_batch` | string / null | 否 | 录取批次 |
| `gaokao_score` | integer / null | 否 | 高考总分 |
| `high_school` | string / null | 否 | 毕业中学 |
| `registration_status` | string / null | 否 | 报到状态 |
| `registration_time` | string (date-time) / null | 否 | 报到时间 |
| `school_status` | string / null | 否 | 在校状态；默认：`"正常"` |
| `phone` | string / null | 否 | 本人电话 |
| `family_phone` | string / null | 否 | 家庭电话 |
| `qq` | string / null | 否 | QQ号码 |
| `email` | string / null | 否 | 本人电子邮箱 |
| `family_address` | string / null | 否 | 家庭通信地址 |
| `postal_code` | string / null | 否 | 邮政编码 |
| `dormitory` | string / null | 否 | 宿舍 |
| `bed` | string / null | 否 | 床位 |
| `class_position` | string / null | 否 | 班委职务 |
| `league_position` | string / null | 否 | 团学会职务 |
| `is_poor` | string / null | 否 | 是否贫困生；默认：`"否"` |
| `is_commuting` | string / null | 否 | 是否走读；默认：`"否"` |
| `remark` | string / null | 否 | 备注 |
| `gaokao_photo` | string / null | 否 | 高考照片URL |
| `on_site_photo` | string / null | 否 | 实地采集照片URL |
| `id_photo` | string / null | 否 | 自备证件照URL |
| `id` | integer | 是 | — |
| `remark_attachments` | RemarkAttachment[] | 否 | 默认：`[]` |
| `remark_attachments[].index` | integer | 否 | 默认：`0` |
| `remark_attachments[].file` | string | 否 | 默认：`""` |
| `remark_attachments[].name` | string | 否 | 默认：`""` |
| `remark_attachments[].size` | integer | 否 | 默认：`0` |
| `sensitive_hidden` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 更新学生信息

```http
PUT /api/students/{student_id}
```

**访问条件：** 班委及以上

管理员可改所有字段；班委只能改备注和附件，其余的字段静静忽略（不是报错）

请求体用 multipart/form-data，原因是备注要支持附件上传：
- student_data：JSON 字符串，字段与 StudentUpdate 一致；空串表示只改附件
- remark_new_attachments：本次新增的备注附件（最多 3 个）
- remark_keep_attachments：要保留的原附件下标 JSON 数组（空=全部保留）

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |

### 请求体

媒体类型：`multipart/form-data`；请求体可省略。

模型：`Body_update_student_api_api_students__student_id__put`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `student_data` | string | 否 | 学生信息 JSON 字符串；默认：`""` |
| `remark_new_attachments` | string[] | 否 | 备注新增附件，单次最多 3 个；默认：`[]` |
| `remark_keep_attachments` | string | 否 | 保留的原备注附件下标（JSON 数组，如 [0,2]）；默认：`""` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`StudentResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `student_no` | string / null | 否 | 学号 |
| `name` | string / null | 否 | 姓名 |
| `gender` | string / null | 否 | 性别 |
| `major` | string / null | 否 | 专业 |
| `class_name` | string / null | 否 | 班级 |
| `birth_date` | string (date) / null | 否 | 出生日期 |
| `ethnicity` | string / null | 否 | 民族 |
| `political_status` | string / null | 否 | 政治面貌 |
| `hometown` | string / null | 否 | 生源地 |
| `id_card` | string / null | 否 | 身份证号 |
| `exam_no` | string / null | 否 | 考生号 |
| `exam_category` | string / null | 否 | 考生类别 |
| `subject_type` | string / null | 否 | 科类 |
| `exam_type` | string / null | 否 | 考试类型 |
| `admission_batch` | string / null | 否 | 录取批次 |
| `gaokao_score` | integer / null | 否 | 高考总分 |
| `high_school` | string / null | 否 | 毕业中学 |
| `registration_status` | string / null | 否 | 报到状态 |
| `registration_time` | string (date-time) / null | 否 | 报到时间 |
| `school_status` | string / null | 否 | 在校状态；默认：`"正常"` |
| `phone` | string / null | 否 | 本人电话 |
| `family_phone` | string / null | 否 | 家庭电话 |
| `qq` | string / null | 否 | QQ号码 |
| `email` | string / null | 否 | 本人电子邮箱 |
| `family_address` | string / null | 否 | 家庭通信地址 |
| `postal_code` | string / null | 否 | 邮政编码 |
| `dormitory` | string / null | 否 | 宿舍 |
| `bed` | string / null | 否 | 床位 |
| `class_position` | string / null | 否 | 班委职务 |
| `league_position` | string / null | 否 | 团学会职务 |
| `is_poor` | string / null | 否 | 是否贫困生；默认：`"否"` |
| `is_commuting` | string / null | 否 | 是否走读；默认：`"否"` |
| `remark` | string / null | 否 | 备注 |
| `gaokao_photo` | string / null | 否 | 高考照片URL |
| `on_site_photo` | string / null | 否 | 实地采集照片URL |
| `id_photo` | string / null | 否 | 自备证件照URL |
| `id` | integer | 是 | — |
| `remark_attachments` | RemarkAttachment[] | 否 | 默认：`[]` |
| `remark_attachments[].index` | integer | 否 | 默认：`0` |
| `remark_attachments[].file` | string | 否 | 默认：`""` |
| `remark_attachments[].name` | string | 否 | 默认：`""` |
| `remark_attachments[].size` | integer | 否 | 默认：`0` |
| `sensitive_hidden` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 删除学生（仅管理员）

```http
DELETE /api/students/{student_id}
```

**访问条件：** 管理员

删除学生，连同他的登录账号、办件记录和照片文件一起清掉

两道闸：
1. 不能删当前登录的账号 —— 管理员本人也是学生，删了就没人管这个系统了
2. 还有待处理的申请时拒绝（请假 / 信息修改 / 证明开具 / 电动车通行证）——
   否则班委点「通过」会撞上「学生不存在」，那些待办也没法收尾了

已审核过的请假、反馈、修改申请**原样保留**：它们存的是姓名学号的快照，
不依赖学生表，属于历史记录，不该因为删人而消失。

证明和通行证不一样：它们挂的是学生主键、没有姓名快照，留着既查不出是谁开的、
又要撞 NOT NULL 外键，所以跟着学生一起删（见 student_service.delete_student），
占用的附件和成品文件也一并清掉。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 下载备注附件

```http
GET /api/students/{student_id}/remark-attachments/{index}
```

**访问条件：** 需登录

按学生 id 和附件下标下载备注附件

权限：班委及以上能看所有人的；普通学生只能看自己的（与备注字段一致）。
是 PDF 就盖隐写水印（来源码 sra，file_id 指向 students.id），令牌记的是「谁取走的」；
图片等非 PDF 按原字节发，一个字节都不动。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |
| `index` | path | 是 | integer | — |
| `download` | query | 否 | boolean | 默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 备注附件哈希（仅非水印文件）

```http
GET /api/students/{student_id}/remark-attachments/{index}/hash
```

**访问条件：** 需登录

权限同下载；PDF 下载时会盖水印，不提供哈希

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `student_id` | path | 是 | integer | — |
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

## 解析 Excel 并预览（仅管理员，不写库）

```http
POST /api/students/import/preview
```

**访问条件：** 管理员

上传 Excel，解析后返回预览统计（不写库、不写照片文件）

返回里带一个 token，确认导入时再传回来。token 对应服务端临时文件，10 分钟过期。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `sheet_name` | query | 否 | string / null | 工作表名，留空自动选「全部信息」或第一张 |

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_import_preview_api_students_import_preview_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `file` | string | 是 | Excel 文件 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ImportPreviewResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `sheet_name` | string | 是 | 实际使用的工作表名 |
| `available_sheets` | string[] | 否 | Excel 中所有工作表名 |
| `total_rows` | integer | 否 | 有效数据行数；默认：`0` |
| `will_create` | integer | 否 | 将新增的人数；默认：`0` |
| `will_update` | integer | 否 | 将覆盖的人数；默认：`0` |
| `skip_count` | integer | 否 | 跳过的行数；默认：`0` |
| `sample_create` | ImportPreviewSample[] | 否 | 新增样例（前 5 条） |
| `sample_create[].student_no` | string | 是 | 学号 |
| `sample_create[].name` | string | 是 | 姓名 |
| `sample_create[].class_name` | string | 否 | 班级；默认：`""` |
| `sample_update` | ImportPreviewSample[] | 否 | 覆盖样例（前 5 条） |
| `sample_update[].student_no` | string | 是 | 学号 |
| `sample_update[].name` | string | 是 | 姓名 |
| `sample_update[].class_name` | string | 否 | 班级；默认：`""` |
| `photo_count` | integer | 否 | 提取到的照片数；默认：`0` |
| `warnings` | string[] | 否 | 警告信息 |
| `token` | string | 否 | 预览令牌，确认导入时传回服务端；默认：`""` |

[通用认证与错误处理](api)

---

## 确认导入（仅管理员）

```http
POST /api/students/import
```

**访问条件：** 管理员

根据预览令牌，真正把数据写入数据库

覆盖规则：学号已存在的学生，只更新 students 表字段，不动账号密码/角色/冻结状态/推送订阅。
学号被域外账号占用的行，在预览阶段就跳过了，不会到这里。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`ImportConfirmRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `token` | string | 是 | 预览接口返回的令牌 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`ImportResultResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `created` | integer | 否 | 新增人数；默认：`0` |
| `updated` | integer | 否 | 覆盖人数；默认：`0` |
| `skipped` | integer | 否 | 跳过行数；默认：`0` |
| `warnings` | string[] | 否 | 警告信息 |
| `message` | string | 否 | 总结信息；默认：`""` |

[通用认证与错误处理](api)

---

## 解析照片 zip 并预览（仅管理员，不写库）

```http
POST /api/students/photos/import/preview
```

**访问条件：** 管理员

上传 zip，逐张判断这张是谁的照片（不写库、不写文件）

返回里带一个 token，确认导入时连同 photo_type 一起传回来。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `photo_type` | query | 是 | string | gaokao=高考照片, on_site=实地采集, id=自备证件照, sign=签字图 |

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_photo_zip_preview_api_students_photos_import_preview_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `file` | string | 是 | zip 压缩包 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PhotoZipPreviewResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `token` | string | 是 | 预览令牌，确认导入时传回 |
| `photo_type` | string | 是 | gaokao / on_site / id / sign |
| `total` | integer | 否 | zip 里的成员总数；默认：`0` |
| `counts` | object | 否 | 各状态的张数 |
| `will_overwrite` | integer | 否 | 其中会覆盖已有照片的张数；默认：`0` |
| `items` | PhotoZipItem[] | 否 | 逐张的结论 |
| `items[].raw_name` | string | 是 | zip 里的完整成员名（含子目录），人工指认时按它回传 |
| `items[].filename` | string | 是 | 去掉目录后的文件名，只用来显示 |
| `items[].size` | integer | 否 | 解压后大小（字节），取自 zip 清单；默认：`0` |
| `items[].status` | string | 否 | ok=可导入 / unmatched=认不出是谁 / conflict=同一学生多张 / unsupported=格式不支持 / too_large=太大 / ignored=系统隐藏文件；默认：`""` |
| `items[].student_no` | string / null | 否 | 匹配到的学号 |
| `items[].student_name` | string / null | 否 | 匹配到的姓名 |
| `items[].has_photo` | boolean | 否 | 这个学生该类型已有照片，默认不覆盖；默认：`false` |
| `items[].reason` | string | 否 | 不能导入的原因（status 非 ok 时）；默认：`""` |

[通用认证与错误处理](api)

---

## 确认导入照片（仅管理员）

```http
POST /api/students/photos/import
```

**访问条件：** 管理员

按预览令牌真正落盘并写库

覆盖与否由这次请求的 overwrite 决定，不在预览阶段定 —— 预览时用户还没做选择。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`PhotoZipConfirmRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `token` | string | 是 | 预览接口返回的令牌 |
| `photo_type` | string | 是 | gaokao / on_site / id / sign，与预览时一致 |
| `overwrite` | boolean | 否 | 已有照片也覆盖；默认：`false` |
| `manual` | object | 否 | 人工指认：zip 成员名 → 学号，只对自动认不出的那些有意义 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PhotoZipResultResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `saved` | integer | 否 | 写入的照片数（含覆盖）；默认：`0` |
| `overwritten` | integer | 否 | 其中覆盖了原有照片的；默认：`0` |
| `skipped_exists` | integer | 否 | 因已有照片且未勾选覆盖而跳过；默认：`0` |
| `failed` | string[] | 否 | 失败清单（文件名 + 原因） |
| `message` | string | 否 | 总结信息；默认：`""` |

[通用认证与错误处理](api)

---

## 批量删除学生（仅管理员）

```http
POST /api/students/batch-delete
```

**访问条件：** 管理员

批量删除学生：能删就删，不能删的返回理由

逐条判断，互不影响：删自己、有待处理的申请、学生不存在都算失败。
返回 { success, failed: [{student_no, name, reason}], message }。

历史记录（已审核的请假/反馈/改信息申请）原样保留，跟单条删除一致；
证明/通行证的申请挂的是学生主键、没存姓名快照，留不住，跟着学生一起删
（占用的磁盘文件也一并清掉）。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`BatchDeleteRequest`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `ids` | integer[] | 是 | 要删除的学生 id 列表 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)
