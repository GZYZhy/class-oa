# API · 投票收集

[返回 API 总览](api) · 24 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 设置共同管理人

```http
PUT /api/collections/{collection_id}/managers
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`CollectionManagersUpdate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `manager_nos` | string[] | 否 | 最多项数：`50` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CollectionDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 默认：`false` |
| `allow_withdraw` | boolean | 否 | 默认：`false` |
| `status` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `question_count` | integer | 否 | 默认：`0` |
| `target_count` | integer | 否 | 默认：`0` |
| `submitted_count` | integer | 否 | 已收答卷份数；默认：`0` |
| `submitted_people` | integer | 否 | 已填过至少一份的人数；默认：`0` |
| `completed_count` | integer | 否 | 已达到每人配额的人数；默认：`0` |
| `scope_label` | string | 否 | 默认：`""` |
| `submit_quota` | integer | 否 | 默认：`1` |
| `max_responses` | integer / null | 否 | 全局竞争上限；空=不限 |
| `response_count` | integer | 否 | 已收份数（竞争计数器）；默认：`0` |
| `remaining_slots` | integer / null | 否 | 竞争模式剩余名额 |
| `cap_reached` | boolean | 否 | 默认：`false` |
| `my_submitted_count` | integer | 否 | 默认：`0` |
| `my_remaining` | integer | 否 | 默认：`0` |
| `quota_reached` | boolean | 否 | 默认：`false` |
| `is_target` | boolean | 否 | 默认：`false` |
| `can_manage` | boolean | 否 | 默认：`false` |
| `can_submit` | boolean | 否 | 默认：`false` |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `manager_nos` | string[] | 否 | — |
| `can_edit_managers` | boolean | 否 | 默认：`false` |
| `questions` | CollectionQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 否 | 默认：`0` |
| `questions[].title` | string | 是 | — |
| `questions[].description` | string | 否 | 默认：`""` |
| `questions[].qtype` | string | 是 | — |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].options` | string[] | 否 | — |
| `questions[].max_choices` | integer / null | 否 | — |
| `questions[].text_limit` | integer / null | 否 | — |
| `questions[].rating_min` | integer / null | 否 | — |
| `questions[].rating_max` | integer / null | 否 | — |
| `questions[].max_files` | integer / null | 否 | — |
| `questions[].whiten_mode` | string | 否 | 默认：`"off"` |
| `questions[].camera_only` | boolean | 否 | 默认：`false` |
| `questions[].visible_if` | CollectionVisibleIf / null | 否 | — |
| `questions[].visible_if.question_index` | integer | 是 | 条件题目下标（0 起，必须在本题之前）；最小值：`0.0` |
| `questions[].visible_if.op` | string | 是 | 条件：单选题 selected/not_selected；多选题 any/all/none；确认题 checked/unchecked；文本/图片/附件/评分题 filled/empty |
| `questions[].visible_if.values` | integer[] | 否 | 选择题的选项下标 |

[通用认证与错误处理](api)

---

## 收集列表

```http
GET /api/collections
```

**访问条件：** 需登录

只列我该看得见的；搜索和状态筛选都在 SQL 里，分页才对

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `keyword` | query | 否 | string / null | 按标题/描述搜索 |
| `status` | query | 否 | string / null | pending / open / closed |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`20`；最小值：`1`；最大值：`100` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CollectionListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `page` | integer | 是 | — |
| `page_size` | integer | 是 | — |
| `items` | CollectionListItem[] | 是 | — |
| `items[].id` | integer | 是 | — |
| `items[].share_token` | string | 否 | 默认：`""` |
| `items[].title` | string | 是 | — |
| `items[].description` | string | 否 | 默认：`""` |
| `items[].anonymous` | boolean | 否 | 默认：`false` |
| `items[].allow_withdraw` | boolean | 否 | 默认：`false` |
| `items[].status` | string | 是 | — |
| `items[].start_at` | string (date-time) | 是 | — |
| `items[].end_at` | string (date-time) | 是 | — |
| `items[].closed_at` | string (date-time) / null | 否 | — |
| `items[].creator_name` | string | 否 | 默认：`""` |
| `items[].created_at` | string (date-time) / null | 否 | — |
| `items[].question_count` | integer | 否 | 默认：`0` |
| `items[].target_count` | integer | 否 | 默认：`0` |
| `items[].submitted_count` | integer | 否 | 已收答卷份数；默认：`0` |
| `items[].submitted_people` | integer | 否 | 已填过至少一份的人数；默认：`0` |
| `items[].completed_count` | integer | 否 | 已达到每人配额的人数；默认：`0` |
| `items[].scope_label` | string | 否 | 默认：`""` |
| `items[].submit_quota` | integer | 否 | 默认：`1` |
| `items[].max_responses` | integer / null | 否 | 全局竞争上限；空=不限 |
| `items[].response_count` | integer | 否 | 已收份数（竞争计数器）；默认：`0` |
| `items[].remaining_slots` | integer / null | 否 | 竞争模式剩余名额 |
| `items[].cap_reached` | boolean | 否 | 默认：`false` |
| `items[].my_submitted_count` | integer | 否 | 默认：`0` |
| `items[].my_remaining` | integer | 否 | 默认：`0` |
| `items[].quota_reached` | boolean | 否 | 默认：`false` |
| `items[].is_target` | boolean | 否 | 默认：`false` |
| `items[].can_manage` | boolean | 否 | 默认：`false` |
| `items[].can_submit` | boolean | 否 | 默认：`false` |
| `items[].notify_on_start` | boolean | 否 | 默认：`true` |
| `items[].start_notified_at` | string (date-time) / null | 否 | — |
| `items[].manager_nos` | string[] | 否 | — |
| `items[].can_edit_managers` | boolean | 否 | 默认：`false` |

[通用认证与错误处理](api)

---

## 发起收集（班委及以上）

```http
POST /api/collections
```

**访问条件：** 班委及以上

创建时不发通知；notify_on_start 决定开始时间到点是否提醒

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`CollectionCreate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `title` | string | 是 | 标题；最长长度：`200` |
| `description` | string | 否 | 详细说明（支持 Markdown）；默认：`""`；最长长度：`2000` |
| `anonymous` | boolean | 否 | 不记名：接口层不返回答卷身份；默认：`false` |
| `allow_withdraw` | boolean | 否 | 是否允许答题人在进行中撤回自己的答卷（撤回释放竞争名额）；默认：`false` |
| `start_at` | string (date-time) | 是 | 开始时间 |
| `end_at` | string (date-time) | 是 | 截止时间 |
| `notify_on_start` | boolean | 否 | 到开始时间是否提醒范围内的人（创建时不发）；默认：`true` |
| `submit_quota` | integer | 否 | 每人最多可填几份；默认：`1`；最小值：`1.0`；最大值：`50.0` |
| `max_responses` | integer | 否 | 全局只收前几份；0=不限；默认：`0`；最小值：`0.0` |
| `targets` | string[] | 是 | 可填写人员的学号；最少项数：`1` |
| `questions` | CollectionQuestionIn[] | 是 | 题目；最少项数：`1`；最多项数：`200` |
| `questions[].title` | string | 是 | 题干；最长长度：`500` |
| `questions[].description` | string | 否 | 题目说明（多行文本，支持 Markdown）；默认：`""`；最长长度：`1000` |
| `questions[].qtype` | string | 是 | single/multiple/confirm/short_text/long_text/image/file/rating |
| `questions[].required` | boolean | 否 | 是否必答；默认：`true` |
| `questions[].options` | string[] | 否 | 选择题选项；最多项数：`26` |
| `questions[].max_choices` | integer / null | 否 | 多选题最多选几项 |
| `questions[].max_files` | integer / null | 否 | 图片/附件题最大上传数量，默认 3 |
| `questions[].whiten_mode` | string | 否 | 图片题扫描开关：off 关闭正常上传；prompt 开启，每次选一张后由提交人处理或用原图；旧 force 输入兼容为 prompt；默认：`"prompt"` |
| `questions[].camera_only` | boolean | 否 | 图片题是否只允许现场拍摄（禁用相册，电脑端走摄像头）；默认：`false` |
| `questions[].visible_if` | CollectionVisibleIf / null | 否 | 显示条件；不传=始终显示 |
| `questions[].visible_if.question_index` | integer | 是 | 条件题目下标（0 起，必须在本题之前）；最小值：`0.0` |
| `questions[].visible_if.op` | string | 是 | 条件：单选题 selected/not_selected；多选题 any/all/none；确认题 checked/unchecked；文本/图片/附件/评分题 filled/empty |
| `questions[].visible_if.values` | integer[] | 否 | 选择题的选项下标 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CollectionDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 默认：`false` |
| `allow_withdraw` | boolean | 否 | 默认：`false` |
| `status` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `question_count` | integer | 否 | 默认：`0` |
| `target_count` | integer | 否 | 默认：`0` |
| `submitted_count` | integer | 否 | 已收答卷份数；默认：`0` |
| `submitted_people` | integer | 否 | 已填过至少一份的人数；默认：`0` |
| `completed_count` | integer | 否 | 已达到每人配额的人数；默认：`0` |
| `scope_label` | string | 否 | 默认：`""` |
| `submit_quota` | integer | 否 | 默认：`1` |
| `max_responses` | integer / null | 否 | 全局竞争上限；空=不限 |
| `response_count` | integer | 否 | 已收份数（竞争计数器）；默认：`0` |
| `remaining_slots` | integer / null | 否 | 竞争模式剩余名额 |
| `cap_reached` | boolean | 否 | 默认：`false` |
| `my_submitted_count` | integer | 否 | 默认：`0` |
| `my_remaining` | integer | 否 | 默认：`0` |
| `quota_reached` | boolean | 否 | 默认：`false` |
| `is_target` | boolean | 否 | 默认：`false` |
| `can_manage` | boolean | 否 | 默认：`false` |
| `can_submit` | boolean | 否 | 默认：`false` |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `manager_nos` | string[] | 否 | — |
| `can_edit_managers` | boolean | 否 | 默认：`false` |
| `questions` | CollectionQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 否 | 默认：`0` |
| `questions[].title` | string | 是 | — |
| `questions[].description` | string | 否 | 默认：`""` |
| `questions[].qtype` | string | 是 | — |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].options` | string[] | 否 | — |
| `questions[].max_choices` | integer / null | 否 | — |
| `questions[].text_limit` | integer / null | 否 | — |
| `questions[].rating_min` | integer / null | 否 | — |
| `questions[].rating_max` | integer / null | 否 | — |
| `questions[].max_files` | integer / null | 否 | — |
| `questions[].whiten_mode` | string | 否 | 默认：`"off"` |
| `questions[].camera_only` | boolean | 否 | 默认：`false` |
| `questions[].visible_if` | CollectionVisibleIf / null | 否 | — |
| `questions[].visible_if.question_index` | integer | 是 | 条件题目下标（0 起，必须在本题之前）；最小值：`0.0` |
| `questions[].visible_if.op` | string | 是 | 条件：单选题 selected/not_selected；多选题 any/all/none；确认题 checked/unchecked；文本/图片/附件/评分题 filled/empty |
| `questions[].visible_if.values` | integer[] | 否 | 选择题的选项下标 |

[通用认证与错误处理](api)

---

## 收集分享页公开信息（无需登录）

```http
GET /api/collections/share/{token}/info
```

**访问条件：** 可匿名访问；登录后可附加本人状态

公开：标题、完整描述、范围、状态、起止、记名、份数、剩余名额

题目只在「登录且在范围内」时下发；游客和范围外的人看不到题目。
不返回 creator_no。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `token` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CollectionShareResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 默认：`false` |
| `allow_withdraw` | boolean | 否 | 默认：`false` |
| `status` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `scope_label` | string | 否 | 默认：`""` |
| `question_count` | integer | 否 | 默认：`0` |
| `target_count` | integer | 否 | 默认：`0` |
| `submitted_count` | integer | 否 | 默认：`0` |
| `submit_quota` | integer | 否 | 默认：`1` |
| `max_responses` | integer / null | 否 | — |
| `remaining_slots` | integer / null | 否 | — |
| `cap_reached` | boolean | 否 | 默认：`false` |
| `is_login` | boolean | 否 | 默认：`false` |
| `in_scope` | boolean | 否 | 默认：`false` |
| `my_submitted_count` | integer | 否 | 默认：`0` |
| `my_remaining` | integer | 否 | 默认：`0` |
| `quota_reached` | boolean | 否 | 默认：`false` |
| `can_submit` | boolean | 否 | 默认：`false` |
| `can_manage` | boolean | 否 | 默认：`false` |
| `questions` | CollectionQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 否 | 默认：`0` |
| `questions[].title` | string | 是 | — |
| `questions[].description` | string | 否 | 默认：`""` |
| `questions[].qtype` | string | 是 | — |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].options` | string[] | 否 | — |
| `questions[].max_choices` | integer / null | 否 | — |
| `questions[].text_limit` | integer / null | 否 | — |
| `questions[].rating_min` | integer / null | 否 | — |
| `questions[].rating_max` | integer / null | 否 | — |
| `questions[].max_files` | integer / null | 否 | — |
| `questions[].whiten_mode` | string | 否 | 默认：`"off"` |
| `questions[].camera_only` | boolean | 否 | 默认：`false` |
| `questions[].visible_if` | CollectionVisibleIf / null | 否 | — |
| `questions[].visible_if.question_index` | integer | 是 | 条件题目下标（0 起，必须在本题之前）；最小值：`0.0` |
| `questions[].visible_if.op` | string | 是 | 条件：单选题 selected/not_selected；多选题 any/all/none；确认题 checked/unchecked；文本/图片/附件/评分题 filled/empty |
| `questions[].visible_if.values` | integer[] | 否 | 选择题的选项下标 |
| `my_responses` | CollectionResponseItem[] | 否 | — |
| `my_responses[].id` | integer | 是 | — |
| `my_responses[].seq_no` | integer | 是 | — |
| `my_responses[].submitted_at` | string (date-time) | 是 | — |
| `my_responses[].duration_seconds` | integer / null | 否 | — |
| `my_responses[].student_no` | string / null | 否 | — |
| `my_responses[].student_name` | string / null | 否 | — |
| `my_responses[].answers` | CollectionAnswerResponse[] | 否 | — |
| `my_responses[].answers[].question_id` | integer | 是 | — |
| `my_responses[].answers[].qtype` | string | 是 | — |
| `my_responses[].answers[].choices` | integer[] | 否 | — |
| `my_responses[].answers[].text` | string | 否 | 默认：`""` |
| `my_responses[].answers[].rating` | integer / null | 否 | — |
| `my_responses[].answers[].files` | CollectionFileMeta[] | 否 | — |
| `my_responses[].answers[].files[].name` | string | 是 | — |
| `my_responses[].answers[].files[].original` | string | 否 | 默认：`""` |
| `my_responses[].answers[].files[].size` | integer | 否 | 默认：`0` |

[通用认证与错误处理](api)

---

## 收集详情（范围内或发起人/管理员）

```http
GET /api/collections/{collection_id}
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CollectionDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 默认：`false` |
| `allow_withdraw` | boolean | 否 | 默认：`false` |
| `status` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `question_count` | integer | 否 | 默认：`0` |
| `target_count` | integer | 否 | 默认：`0` |
| `submitted_count` | integer | 否 | 已收答卷份数；默认：`0` |
| `submitted_people` | integer | 否 | 已填过至少一份的人数；默认：`0` |
| `completed_count` | integer | 否 | 已达到每人配额的人数；默认：`0` |
| `scope_label` | string | 否 | 默认：`""` |
| `submit_quota` | integer | 否 | 默认：`1` |
| `max_responses` | integer / null | 否 | 全局竞争上限；空=不限 |
| `response_count` | integer | 否 | 已收份数（竞争计数器）；默认：`0` |
| `remaining_slots` | integer / null | 否 | 竞争模式剩余名额 |
| `cap_reached` | boolean | 否 | 默认：`false` |
| `my_submitted_count` | integer | 否 | 默认：`0` |
| `my_remaining` | integer | 否 | 默认：`0` |
| `quota_reached` | boolean | 否 | 默认：`false` |
| `is_target` | boolean | 否 | 默认：`false` |
| `can_manage` | boolean | 否 | 默认：`false` |
| `can_submit` | boolean | 否 | 默认：`false` |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `manager_nos` | string[] | 否 | — |
| `can_edit_managers` | boolean | 否 | 默认：`false` |
| `questions` | CollectionQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 否 | 默认：`0` |
| `questions[].title` | string | 是 | — |
| `questions[].description` | string | 否 | 默认：`""` |
| `questions[].qtype` | string | 是 | — |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].options` | string[] | 否 | — |
| `questions[].max_choices` | integer / null | 否 | — |
| `questions[].text_limit` | integer / null | 否 | — |
| `questions[].rating_min` | integer / null | 否 | — |
| `questions[].rating_max` | integer / null | 否 | — |
| `questions[].max_files` | integer / null | 否 | — |
| `questions[].whiten_mode` | string | 否 | 默认：`"off"` |
| `questions[].camera_only` | boolean | 否 | 默认：`false` |
| `questions[].visible_if` | CollectionVisibleIf / null | 否 | — |
| `questions[].visible_if.question_index` | integer | 是 | 条件题目下标（0 起，必须在本题之前）；最小值：`0.0` |
| `questions[].visible_if.op` | string | 是 | 条件：单选题 selected/not_selected；多选题 any/all/none；确认题 checked/unchecked；文本/图片/附件/评分题 filled/empty |
| `questions[].visible_if.values` | integer[] | 否 | 选择题的选项下标 |

[通用认证与错误处理](api)

---

## 编辑收集（发起人/管理员）

```http
PATCH /api/collections/{collection_id}
```

**访问条件：** 需登录

标题/描述随时改；时间按状态分档；题目、必答、份数、记名、开始提醒有答卷后锁定

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`CollectionUpdate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `title` | string | 是 | 标题；最长长度：`200` |
| `description` | string | 否 | 详细说明（支持 Markdown）；默认：`""`；最长长度：`2000` |
| `start_at` | string (date-time) / null | 否 | 新的开始时间，不传=不改 |
| `end_at` | string (date-time) / null | 否 | 新的截止时间，不传=不改 |
| `anonymous` | boolean / null | 否 | 记名/不记名，不传=不改 |
| `allow_withdraw` | boolean / null | 否 | 是否允许答题人撤回，不传=不改；结束后不再生效 |
| `notify_on_start` | boolean / null | 否 | 开始提醒开关，不传=不改；只在未开始且没发过时能改 |
| `submit_quota` | integer / null | 否 | 每人份数，不传=不改；有答卷后锁定 |
| `max_responses` | integer / null | 否 | 全局上限，0=不限；不传=不改；有答卷后锁定 |
| `questions` | CollectionQuestionIn[] / null | 否 | 传了=整卷替换；有答卷后锁定 |
| `questions[].title` | string | 是 | 题干；最长长度：`500` |
| `questions[].description` | string | 否 | 题目说明（多行文本，支持 Markdown）；默认：`""`；最长长度：`1000` |
| `questions[].qtype` | string | 是 | single/multiple/confirm/short_text/long_text/image/file/rating |
| `questions[].required` | boolean | 否 | 是否必答；默认：`true` |
| `questions[].options` | string[] | 否 | 选择题选项；最多项数：`26` |
| `questions[].max_choices` | integer / null | 否 | 多选题最多选几项 |
| `questions[].max_files` | integer / null | 否 | 图片/附件题最大上传数量，默认 3 |
| `questions[].whiten_mode` | string | 否 | 图片题扫描开关：off 关闭正常上传；prompt 开启，每次选一张后由提交人处理或用原图；旧 force 输入兼容为 prompt；默认：`"prompt"` |
| `questions[].camera_only` | boolean | 否 | 图片题是否只允许现场拍摄（禁用相册，电脑端走摄像头）；默认：`false` |
| `questions[].visible_if` | CollectionVisibleIf / null | 否 | 显示条件；不传=始终显示 |
| `questions[].visible_if.question_index` | integer | 是 | 条件题目下标（0 起，必须在本题之前）；最小值：`0.0` |
| `questions[].visible_if.op` | string | 是 | 条件：单选题 selected/not_selected；多选题 any/all/none；确认题 checked/unchecked；文本/图片/附件/评分题 filled/empty |
| `questions[].visible_if.values` | integer[] | 否 | 选择题的选项下标 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CollectionDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 默认：`false` |
| `allow_withdraw` | boolean | 否 | 默认：`false` |
| `status` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `question_count` | integer | 否 | 默认：`0` |
| `target_count` | integer | 否 | 默认：`0` |
| `submitted_count` | integer | 否 | 已收答卷份数；默认：`0` |
| `submitted_people` | integer | 否 | 已填过至少一份的人数；默认：`0` |
| `completed_count` | integer | 否 | 已达到每人配额的人数；默认：`0` |
| `scope_label` | string | 否 | 默认：`""` |
| `submit_quota` | integer | 否 | 默认：`1` |
| `max_responses` | integer / null | 否 | 全局竞争上限；空=不限 |
| `response_count` | integer | 否 | 已收份数（竞争计数器）；默认：`0` |
| `remaining_slots` | integer / null | 否 | 竞争模式剩余名额 |
| `cap_reached` | boolean | 否 | 默认：`false` |
| `my_submitted_count` | integer | 否 | 默认：`0` |
| `my_remaining` | integer | 否 | 默认：`0` |
| `quota_reached` | boolean | 否 | 默认：`false` |
| `is_target` | boolean | 否 | 默认：`false` |
| `can_manage` | boolean | 否 | 默认：`false` |
| `can_submit` | boolean | 否 | 默认：`false` |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `manager_nos` | string[] | 否 | — |
| `can_edit_managers` | boolean | 否 | 默认：`false` |
| `questions` | CollectionQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 否 | 默认：`0` |
| `questions[].title` | string | 是 | — |
| `questions[].description` | string | 否 | 默认：`""` |
| `questions[].qtype` | string | 是 | — |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].options` | string[] | 否 | — |
| `questions[].max_choices` | integer / null | 否 | — |
| `questions[].text_limit` | integer / null | 否 | — |
| `questions[].rating_min` | integer / null | 否 | — |
| `questions[].rating_max` | integer / null | 否 | — |
| `questions[].max_files` | integer / null | 否 | — |
| `questions[].whiten_mode` | string | 否 | 默认：`"off"` |
| `questions[].camera_only` | boolean | 否 | 默认：`false` |
| `questions[].visible_if` | CollectionVisibleIf / null | 否 | — |
| `questions[].visible_if.question_index` | integer | 是 | 条件题目下标（0 起，必须在本题之前）；最小值：`0.0` |
| `questions[].visible_if.op` | string | 是 | 条件：单选题 selected/not_selected；多选题 any/all/none；确认题 checked/unchecked；文本/图片/附件/评分题 filled/empty |
| `questions[].visible_if.values` | integer[] | 否 | 选择题的选项下标 |

[通用认证与错误处理](api)

---

## 删除收集（发起人/管理员）

```http
DELETE /api/collections/{collection_id}
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 立即结束收集（发起人/管理员）

```http
POST /api/collections/{collection_id}/close
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CollectionCloseResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `status` | string | 是 | — |
| `response_count` | integer | 是 | — |

[通用认证与错误处理](api)

---

## 暂停收集（发起人/管理员）

```http
POST /api/collections/{collection_id}/pause
```

**访问条件：** 需登录

暂停不是结束：恢复后还能继续填，到点仍照常自动结束；重复调用幂等

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CollectionDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 默认：`false` |
| `allow_withdraw` | boolean | 否 | 默认：`false` |
| `status` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `question_count` | integer | 否 | 默认：`0` |
| `target_count` | integer | 否 | 默认：`0` |
| `submitted_count` | integer | 否 | 已收答卷份数；默认：`0` |
| `submitted_people` | integer | 否 | 已填过至少一份的人数；默认：`0` |
| `completed_count` | integer | 否 | 已达到每人配额的人数；默认：`0` |
| `scope_label` | string | 否 | 默认：`""` |
| `submit_quota` | integer | 否 | 默认：`1` |
| `max_responses` | integer / null | 否 | 全局竞争上限；空=不限 |
| `response_count` | integer | 否 | 已收份数（竞争计数器）；默认：`0` |
| `remaining_slots` | integer / null | 否 | 竞争模式剩余名额 |
| `cap_reached` | boolean | 否 | 默认：`false` |
| `my_submitted_count` | integer | 否 | 默认：`0` |
| `my_remaining` | integer | 否 | 默认：`0` |
| `quota_reached` | boolean | 否 | 默认：`false` |
| `is_target` | boolean | 否 | 默认：`false` |
| `can_manage` | boolean | 否 | 默认：`false` |
| `can_submit` | boolean | 否 | 默认：`false` |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `manager_nos` | string[] | 否 | — |
| `can_edit_managers` | boolean | 否 | 默认：`false` |
| `questions` | CollectionQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 否 | 默认：`0` |
| `questions[].title` | string | 是 | — |
| `questions[].description` | string | 否 | 默认：`""` |
| `questions[].qtype` | string | 是 | — |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].options` | string[] | 否 | — |
| `questions[].max_choices` | integer / null | 否 | — |
| `questions[].text_limit` | integer / null | 否 | — |
| `questions[].rating_min` | integer / null | 否 | — |
| `questions[].rating_max` | integer / null | 否 | — |
| `questions[].max_files` | integer / null | 否 | — |
| `questions[].whiten_mode` | string | 否 | 默认：`"off"` |
| `questions[].camera_only` | boolean | 否 | 默认：`false` |
| `questions[].visible_if` | CollectionVisibleIf / null | 否 | — |
| `questions[].visible_if.question_index` | integer | 是 | 条件题目下标（0 起，必须在本题之前）；最小值：`0.0` |
| `questions[].visible_if.op` | string | 是 | 条件：单选题 selected/not_selected；多选题 any/all/none；确认题 checked/unchecked；文本/图片/附件/评分题 filled/empty |
| `questions[].visible_if.values` | integer[] | 否 | 选择题的选项下标 |

[通用认证与错误处理](api)

---

## 恢复收集（发起人/管理员）

```http
POST /api/collections/{collection_id}/resume
```

**访问条件：** 需登录

清掉暂停时刻；已经结束的收集清不清都仍是已结束，重复调用幂等

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CollectionDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 默认：`false` |
| `allow_withdraw` | boolean | 否 | 默认：`false` |
| `status` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `question_count` | integer | 否 | 默认：`0` |
| `target_count` | integer | 否 | 默认：`0` |
| `submitted_count` | integer | 否 | 已收答卷份数；默认：`0` |
| `submitted_people` | integer | 否 | 已填过至少一份的人数；默认：`0` |
| `completed_count` | integer | 否 | 已达到每人配额的人数；默认：`0` |
| `scope_label` | string | 否 | 默认：`""` |
| `submit_quota` | integer | 否 | 默认：`1` |
| `max_responses` | integer / null | 否 | 全局竞争上限；空=不限 |
| `response_count` | integer | 否 | 已收份数（竞争计数器）；默认：`0` |
| `remaining_slots` | integer / null | 否 | 竞争模式剩余名额 |
| `cap_reached` | boolean | 否 | 默认：`false` |
| `my_submitted_count` | integer | 否 | 默认：`0` |
| `my_remaining` | integer | 否 | 默认：`0` |
| `quota_reached` | boolean | 否 | 默认：`false` |
| `is_target` | boolean | 否 | 默认：`false` |
| `can_manage` | boolean | 否 | 默认：`false` |
| `can_submit` | boolean | 否 | 默认：`false` |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `manager_nos` | string[] | 否 | — |
| `can_edit_managers` | boolean | 否 | 默认：`false` |
| `questions` | CollectionQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 否 | 默认：`0` |
| `questions[].title` | string | 是 | — |
| `questions[].description` | string | 否 | 默认：`""` |
| `questions[].qtype` | string | 是 | — |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].options` | string[] | 否 | — |
| `questions[].max_choices` | integer / null | 否 | — |
| `questions[].text_limit` | integer / null | 否 | — |
| `questions[].rating_min` | integer / null | 否 | — |
| `questions[].rating_max` | integer / null | 否 | — |
| `questions[].max_files` | integer / null | 否 | — |
| `questions[].whiten_mode` | string | 否 | 默认：`"off"` |
| `questions[].camera_only` | boolean | 否 | 默认：`false` |
| `questions[].visible_if` | CollectionVisibleIf / null | 否 | — |
| `questions[].visible_if.question_index` | integer | 是 | 条件题目下标（0 起，必须在本题之前）；最小值：`0.0` |
| `questions[].visible_if.op` | string | 是 | 条件：单选题 selected/not_selected；多选题 any/all/none；确认题 checked/unchecked；文本/图片/附件/评分题 filled/empty |
| `questions[].visible_if.values` | integer[] | 否 | 选择题的选项下标 |

[通用认证与错误处理](api)

---

## 延长收集截止时间 5 分钟（发起人/管理员）

```http
POST /api/collections/{collection_id}/extend
```

**访问条件：** 需登录

和签到的「延长5分钟」同一交互：截止前可反复点；到点/结束后不能再延

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CollectionDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 默认：`false` |
| `allow_withdraw` | boolean | 否 | 默认：`false` |
| `status` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `question_count` | integer | 否 | 默认：`0` |
| `target_count` | integer | 否 | 默认：`0` |
| `submitted_count` | integer | 否 | 已收答卷份数；默认：`0` |
| `submitted_people` | integer | 否 | 已填过至少一份的人数；默认：`0` |
| `completed_count` | integer | 否 | 已达到每人配额的人数；默认：`0` |
| `scope_label` | string | 否 | 默认：`""` |
| `submit_quota` | integer | 否 | 默认：`1` |
| `max_responses` | integer / null | 否 | 全局竞争上限；空=不限 |
| `response_count` | integer | 否 | 已收份数（竞争计数器）；默认：`0` |
| `remaining_slots` | integer / null | 否 | 竞争模式剩余名额 |
| `cap_reached` | boolean | 否 | 默认：`false` |
| `my_submitted_count` | integer | 否 | 默认：`0` |
| `my_remaining` | integer | 否 | 默认：`0` |
| `quota_reached` | boolean | 否 | 默认：`false` |
| `is_target` | boolean | 否 | 默认：`false` |
| `can_manage` | boolean | 否 | 默认：`false` |
| `can_submit` | boolean | 否 | 默认：`false` |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `manager_nos` | string[] | 否 | — |
| `can_edit_managers` | boolean | 否 | 默认：`false` |
| `questions` | CollectionQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 否 | 默认：`0` |
| `questions[].title` | string | 是 | — |
| `questions[].description` | string | 否 | 默认：`""` |
| `questions[].qtype` | string | 是 | — |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].options` | string[] | 否 | — |
| `questions[].max_choices` | integer / null | 否 | — |
| `questions[].text_limit` | integer / null | 否 | — |
| `questions[].rating_min` | integer / null | 否 | — |
| `questions[].rating_max` | integer / null | 否 | — |
| `questions[].max_files` | integer / null | 否 | — |
| `questions[].whiten_mode` | string | 否 | 默认：`"off"` |
| `questions[].camera_only` | boolean | 否 | 默认：`false` |
| `questions[].visible_if` | CollectionVisibleIf / null | 否 | — |
| `questions[].visible_if.question_index` | integer | 是 | 条件题目下标（0 起，必须在本题之前）；最小值：`0.0` |
| `questions[].visible_if.op` | string | 是 | 条件：单选题 selected/not_selected；多选题 any/all/none；确认题 checked/unchecked；文本/图片/附件/评分题 filled/empty |
| `questions[].visible_if.values` | integer[] | 否 | 选择题的选项下标 |

[通用认证与错误处理](api)

---

## 答卷列表（发起人/管理员，按提交时间排序）

```http
GET /api/collections/{collection_id}/responses
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`20`；最小值：`1`；最大值：`100` |
| `order` | query | 否 | string | 默认：`"asc"`；格式：`^(asc&#124;desc)$` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CollectionResponseList`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `page` | integer | 是 | — |
| `page_size` | integer | 是 | — |
| `order` | string | 否 | 默认：`"asc"` |
| `items` | CollectionResponseItem[] | 是 | — |
| `items[].id` | integer | 是 | — |
| `items[].seq_no` | integer | 是 | — |
| `items[].submitted_at` | string (date-time) | 是 | — |
| `items[].duration_seconds` | integer / null | 否 | — |
| `items[].student_no` | string / null | 否 | — |
| `items[].student_name` | string / null | 否 | — |
| `items[].answers` | CollectionAnswerResponse[] | 否 | — |
| `items[].answers[].question_id` | integer | 是 | — |
| `items[].answers[].qtype` | string | 是 | — |
| `items[].answers[].choices` | integer[] | 否 | — |
| `items[].answers[].text` | string | 否 | 默认：`""` |
| `items[].answers[].rating` | integer / null | 否 | — |
| `items[].answers[].files` | CollectionFileMeta[] | 否 | — |
| `items[].answers[].files[].name` | string | 是 | — |
| `items[].answers[].files[].original` | string | 否 | 默认：`""` |
| `items[].answers[].files[].size` | integer | 否 | 默认：`0` |

[通用认证与错误处理](api)

---

## 提交一份答卷

```http
POST /api/collections/{collection_id}/responses
```

**访问条件：** 需登录

一次提交 = 一份答卷；每人最多 submit_quota 份，全局最多 max_responses 份

管理员可以带 on_behalf_of 为某位范围内同学补录（已结束的收集也可补录）；
其余账号传这个字段直接 403。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`CollectionSubmitIn`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `answers` | CollectionAnswerIn[] | 是 | 最少项数：`1` |
| `answers[].question_id` | integer | 是 | — |
| `answers[].choices` | integer[] | 否 | 选择题下标 |
| `answers[].text` | string | 否 | 文本题原文（长度按题型再校验）；默认：`""`；最长长度：`2000` |
| `answers[].rating` | integer / null | 否 | 评分 1–5 |
| `answers[].files` | string[] | 否 | 图片上传凭证列表 |
| `duration_seconds` | integer / null | 否 | — |
| `on_behalf_of` | string / null | 否 | 管理员补录的目标学号；空=本人提交 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CollectionSubmitResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `seq_no` | integer | 是 | — |
| `submitted_at` | string (date-time) | 是 | — |
| `duration_seconds` | integer / null | 否 | — |
| `my_submitted_count` | integer | 是 | — |
| `my_remaining` | integer | 是 | — |
| `can_submit` | boolean | 是 | — |

[通用认证与错误处理](api)

---

## 上传答卷图片/附件（返回提交凭证）

```http
POST /api/collections/{collection_id}/files
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |

### 请求体

媒体类型：`multipart/form-data`；请求体必填。

模型：`Body_upload_file_api_collections__collection_id__files_post`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `file` | string | 是 | — |
| `student_no` | string / null | 否 | — |
| `kind` | string | 否 | 默认：`"image"` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CollectionFileResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `token` | string | 是 | — |
| `name` | string | 是 | — |
| `size` | integer | 是 | — |

[通用认证与错误处理](api)

---

## 读取答卷图片（发起人/管理员）

```http
GET /api/collections/{collection_id}/responses/{response_id}/files/{index}
```

**访问条件：** 需登录

发起人/管理员可看；答题人也能看**自己**答卷里的图片（回显用）

附件是 PDF 时盖隐写水印（来源码 col，file_id 指向 collections.id）：
指向的是「哪场收集」而不是某一份答卷 —— 匿名口径下也不该从水印里反查是谁交的。
图片按原字节发。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |
| `response_id` | path | 是 | integer | — |
| `index` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 答卷附件哈希（md5 / sha1 / sha256，仅非水印文件）

```http
GET /api/collections/{collection_id}/responses/{response_id}/files/{index}/hash
```

**访问条件：** 需登录

权限与下标同下载接口；PDF 下载时会加水印、字节会变，不提供哈希

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |
| `response_id` | path | 是 | integer | — |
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

## 未填名单（发起人/管理员）

```http
GET /api/collections/{collection_id}/pending
```

**访问条件：** 需登录

按「提交份数 < 每人配额」算人；匿名时只返回是否未完成，不返回份数

**本人也列出来**：发起人常常把自己放进范围里，只排除他的话，他明明没填，
未填名单却是 0，看上去像「所有人都填满了」。提醒接口仍会跳过本人。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CollectionPendingResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `items` | CollectionPendingItem[] | 是 | — |
| `items[].student_no` | string | 是 | — |
| `items[].name` | string | 是 | — |
| `items[].submitted_count` | integer / null | 否 | 匿名收集不返回，避免暴露每个人交了几份 |
| `items[].remaining` | integer / null | 否 | — |
| `items[].frozen` | boolean | 否 | 默认：`false` |
| `items[].is_self` | boolean | 否 | 是不是当前操作人；提醒时会跳过本人；默认：`false` |
| `items[].unfilled` | boolean | 否 | 是不是一份都没交（未填）；交过但没填满为 False，匿名收集也返回；默认：`false` |
| `unfilled_count` | integer | 否 | 一份都没交、且可催的人数（不含本人和冻结账号）；默认：`0` |
| `partial_count` | integer | 否 | 交过但没填满、且可催的人数（不含本人和冻结账号）；默认：`0` |

[通用认证与错误处理](api)

---

## 可填写名单（发起人/管理员，复用范围用）

```http
GET /api/collections/{collection_id}/targets
```

**访问条件：** 需登录

复用旧收集时把范围一并带过来

只给发起人/管理员：范围标签是公开的，但具体名单不是。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CollectionTargetList`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `items` | CollectionTargetItem[] | 是 | — |
| `items[].student_no` | string | 是 | — |
| `items[].student_name` | string | 否 | 默认：`""` |

[通用认证与错误处理](api)

---

## 删除一份答卷（仅管理员）

```http
DELETE /api/collections/{collection_id}/responses/{response_id}
```

**访问条件：** 管理员

销毁数据：只有系统管理员能删；删除后竞争名额释放

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |
| `response_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 答题人撤回自己的答卷

```http
POST /api/collections/{collection_id}/responses/{response_id}/withdraw
```

**访问条件：** 需登录

出卷人允许时，本人可撤回；竞争名额同事务释放，撤回后还能再填

只有进行中/暂停中能撤：结束后答卷定稿，撤回答卷等于改最终数据。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |
| `response_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CollectionWithdrawResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `deleted` | integer | 否 | 默认：`1` |
| `response_count` | integer | 是 | — |
| `my_submitted_count` | integer | 是 | — |
| `can_submit` | boolean | 是 | — |

[通用认证与错误处理](api)

---

## 批量删除答卷（仅管理员）

```http
POST /api/collections/{collection_id}/responses/batch-delete
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`CollectionBatchDeleteIn`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `response_ids` | integer[] | 是 | 最少项数：`1`；最多项数：`200` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 收集统计（发起人/管理员）

```http
GET /api/collections/{collection_id}/statistics
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`CollectionStatisticsResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `items` | object[] | 否 | — |
| `duration` | CollectionDurationStats | 否 | — |
| `duration.count` | integer | 否 | 默认：`0` |
| `duration.average_seconds` | integer | 否 | 默认：`0` |
| `duration.median_seconds` | integer | 否 | 默认：`0` |
| `duration.min_seconds` | integer | 否 | 默认：`0` |
| `duration.max_seconds` | integer | 否 | 默认：`0` |

[通用认证与错误处理](api)

---

## 提醒还没填满的人（发起人/管理员）

```http
POST /api/collections/{collection_id}/remind
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |
| `scope` | query | 否 | string | unfilled=一份都没交；partial=交过但没填满；all=两者；默认：`"all"`；格式：`^(all&#124;unfilled&#124;partial)$` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 导出答卷 Excel（发起人/管理员）

```http
GET /api/collections/{collection_id}/responses/export
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `collection_id` | path | 是 | integer | — |
| `order` | query | 否 | string | 默认：`"asc"`；格式：`^(asc&#124;desc)$` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)
