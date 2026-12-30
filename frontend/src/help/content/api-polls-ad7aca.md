# API · 投票

[返回 API 总览](api) · 24 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 投票列表

```http
GET /api/polls
```

**访问条件：** 需登录

只列我该看得见的：管理员和发起人看全部，其他人在表决名单里才看得见

status 传了别的值就当没传（前端只会传这三个或空）。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `status` | query | 否 | string / null | 按状态筛选：pending / open / closed |
| `keyword` | query | 否 | string / null | 按标题模糊搜索 |
| `page` | query | 否 | integer | 默认：`1`；最小值：`1` |
| `page_size` | query | 否 | integer | 默认：`20`；最小值：`1`；最大值：`100` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollListResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `page` | integer | 是 | — |
| `page_size` | integer | 是 | — |
| `items` | PollListItem[] | 是 | — |
| `items[].id` | integer | 是 | — |
| `items[].share_token` | string | 否 | 分享页地址里的签名串（微信卡片用），前端拼 /share/vote/{token}；默认：`""` |
| `items[].title` | string | 是 | — |
| `items[].description` | string | 否 | 默认：`""` |
| `items[].anonymous` | boolean | 否 | 不记名：界面上要标出来，记名反而不标；默认：`false` |
| `items[].mode` | string | 否 | questionnaire / ballot；默认：`"questionnaire"` |
| `items[].candidate_count` | integer | 否 | 默认：`0` |
| `items[].status` | string | 是 | pending 未开始 / open 进行中 / locked 已暂停（临时停收票，解锁后还能投） / closed 已结束 |
| `items[].start_at` | string (date-time) | 是 | — |
| `items[].end_at` | string (date-time) | 是 | — |
| `items[].closed_at` | string (date-time) / null | 否 | — |
| `items[].creator_no` | string | 否 | 默认：`""` |
| `items[].creator_name` | string | 否 | 默认：`""` |
| `items[].created_at` | string (date-time) / null | 否 | — |
| `items[].notify_on_start` | boolean | 否 | 默认：`true` |
| `items[].start_notified_at` | string (date-time) / null | 否 | — |
| `items[].manager_nos` | string[] | 否 | — |
| `items[].can_edit_managers` | boolean | 否 | 默认：`false` |
| `items[].results_published_at` | string (date-time) / null | 否 | — |
| `items[].results_pending` | boolean | 否 | 默认：`false` |
| `items[].question_count` | integer | 否 | 默认：`0` |
| `items[].scope_label` | string | 否 | 全班 / 班委 / 团员 / 定向 N 人；默认：`""` |
| `items[].target_count` | integer | 否 | 应投人数，投票率的分母；默认：`0` |
| `items[].voted_count` | integer | 否 | 已投人数；默认：`0` |
| `items[].is_target` | boolean | 否 | 我在不在表决范围内；默认：`false` |
| `items[].has_voted` | boolean | 否 | 我投没投；默认：`false` |
| `items[].results_visible` | boolean | 否 | 我能不能看结果；默认：`false` |
| `items[].can_manage` | boolean | 否 | 我是不是发起人或管理员，能不能结束/催票/删除；默认：`false` |
| `items[].can_vote` | boolean | 否 | 我现在能不能投（进行中 + 我在范围内 + 我还没投过）；默认：`false` |

[通用认证与错误处理](api)

---

## 发起投票（班委及以上）

```http
POST /api/polls
```

**访问条件：** 班委及以上

出卷：题目、参与范围、起止时间、记名不记名，一次定完

发出去之后标题和描述随时能改（下面的 update_poll），**题目只有还没开始时能改**
—— 作答存的是选项**下标**，已经开始之后再动题目会让历史作答整体错位。

**不在创建时通知**：出卷人用 notify_on_start 指定要不要在开始时间提醒；
真正的发送在 services/start_notify_service.py，开始时间改了提醒自然跟着走。

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`PollCreate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `title` | string | 是 | 标题；最长长度：`200` |
| `description` | string | 否 | 描述（支持 Markdown）；默认：`""`；最长长度：`2000` |
| `anonymous` | boolean | 否 | 不记名投票：接口层不再返回谁投了什么；默认：`false` |
| `mode` | string | 否 | questionnaire / ballot；默认：`"questionnaire"` |
| `start_at` | string (date-time) | 是 | 开始时间 |
| `end_at` | string (date-time) | 是 | 截止时间 |
| `notify_on_start` | boolean | 否 | 到开始时间是否提醒范围内的人；创建时立即发的是旧行为，已取消；默认：`true` |
| `targets` | string[] | 是 | 有权表决的学号（接口会核对是否真存在）；最少项数：`1` |
| `questions` | PollQuestionIn[] | 否 | 问卷模式的一道道题；最多项数：`200` |
| `questions[].title` | string | 是 | 题干；最长长度：`500` |
| `questions[].qtype` | string / null | 否 | single/multiple/confirm；不传按 multiple 兼容旧客户端 |
| `questions[].required` | boolean | 否 | 确认题是否必答；其他题型恒为必答；默认：`true` |
| `questions[].multiple` | boolean | 否 | 兼容旧字段：是否多选；默认：`false` |
| `questions[].max_choices` | integer | 否 | 多选时最多选几项；单选/确认恒为 1；默认：`1`；最小值：`1.0` |
| `questions[].options` | string[] | 否 | 选项文案；最多项数：`26` |
| `ballot` | PollBallotIn / null | 否 | 选票模式的配置 |
| `ballot.org_name` | string | 否 | 单位 / 组织名称；默认：`""`；最长长度：`200` |
| `ballot.ballot_title` | string | 否 | 选票抬头；默认：`""`；最长长度：`200` |
| `ballot.subtitle` | string | 否 | 排序说明等副标题；默认：`""`；最长长度：`200` |
| `ballot.instructions` | string | 否 | 填票说明；默认：`""`；最长长度：`5000` |
| `ballot.max_winners` | integer | 否 | 应选人数；默认：`1`；最小值：`1.0` |
| `ballot.writein_slots` | integer | 否 | 另选他人栏数；默认：`0`；最小值：`0.0`；最大值：`20.0` |
| `ballot.columns_per_row` | integer | 否 | 每行候选人数量；默认：`12`；最小值：`1.0`；最大值：`20.0` |
| `ballot.candidates` | PollBallotCandidateIn[] | 否 | 候选人，按展示顺序；最多项数：`100` |
| `ballot.candidates[].name` | string | 是 | 候选人姓名；最长长度：`50` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 分享页地址里的签名串（微信卡片用），前端拼 /share/vote/{token}；默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 不记名：界面上要标出来，记名反而不标；默认：`false` |
| `mode` | string | 否 | questionnaire / ballot；默认：`"questionnaire"` |
| `candidate_count` | integer | 否 | 默认：`0` |
| `status` | string | 是 | pending 未开始 / open 进行中 / locked 已暂停（临时停收票，解锁后还能投） / closed 已结束 |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `creator_no` | string | 否 | 默认：`""` |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `manager_nos` | string[] | 否 | — |
| `can_edit_managers` | boolean | 否 | 默认：`false` |
| `results_published_at` | string (date-time) / null | 否 | — |
| `results_pending` | boolean | 否 | 默认：`false` |
| `question_count` | integer | 否 | 默认：`0` |
| `scope_label` | string | 否 | 全班 / 班委 / 团员 / 定向 N 人；默认：`""` |
| `target_count` | integer | 否 | 应投人数，投票率的分母；默认：`0` |
| `voted_count` | integer | 否 | 已投人数；默认：`0` |
| `is_target` | boolean | 否 | 我在不在表决范围内；默认：`false` |
| `has_voted` | boolean | 否 | 我投没投；默认：`false` |
| `results_visible` | boolean | 否 | 我能不能看结果；默认：`false` |
| `can_manage` | boolean | 否 | 我是不是发起人或管理员，能不能结束/催票/删除；默认：`false` |
| `can_vote` | boolean | 否 | 我现在能不能投（进行中 + 我在范围内 + 我还没投过）；默认：`false` |
| `questions` | PollQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 是 | — |
| `questions[].title` | string | 是 | — |
| `questions[].qtype` | string | 否 | 默认：`"single"` |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].multiple` | boolean | 是 | — |
| `questions[].max_choices` | integer | 是 | — |
| `questions[].options` | string[] | 否 | 选项文案；确认题为空 |
| `questions[].my_choices` | integer[] | 否 | 我选中的下标；没投过是空数组 |
| `questions[].tallies` | integer[] / null | 否 | 每个选项的票数，下标与 options 对齐；结果不可见时为 None |
| `questions[].confirmed_count` | integer / null | 否 | 确认题：已确认人数，结果不可见时为 None |
| `ballot` | PollBallotResponse / null | 否 | — |
| `ballot.org_name` | string | 否 | 默认：`""` |
| `ballot.ballot_title` | string | 否 | 默认：`""` |
| `ballot.subtitle` | string | 否 | 默认：`""` |
| `ballot.instructions` | string | 否 | 默认：`""` |
| `ballot.max_winners` | integer | 否 | 默认：`1` |
| `ballot.writein_slots` | integer | 否 | 默认：`0` |
| `ballot.columns_per_row` | integer | 否 | 默认：`12` |
| `ballot.candidates` | PollBallotCandidateResponse[] | 否 | — |
| `ballot.candidates[].id` | integer | 是 | — |
| `ballot.candidates[].sort` | integer | 否 | 默认：`0` |
| `ballot.candidates[].name` | string | 是 | — |
| `my_ballot` | PollBallotSubmissionResponse / null | 否 | — |
| `my_ballot.id` | integer | 是 | — |
| `my_ballot.student_no` | string | 否 | 默认：`""` |
| `my_ballot.student_name` | string | 否 | 默认：`""` |
| `my_ballot.ballot_date` | string | 否 | 默认：`""` |
| `my_ballot.submitted_at` | string (date-time) / null | 否 | — |
| `my_ballot.is_valid` | boolean | 否 | 默认：`true` |
| `my_ballot.invalid_reason` | string | 否 | 默认：`""` |
| `my_ballot.agree_count` | integer | 否 | 默认：`0` |
| `my_ballot.marks` | PollBallotMarkResponse[] | 否 | — |
| `my_ballot.marks[].candidate_id` | integer / null | 否 | — |
| `my_ballot.marks[].candidate_name` | string | 否 | 默认：`""` |
| `my_ballot.marks[].mark` | string | 否 | 默认：`"abstain"` |
| `my_ballot.marks[].writein_order` | integer / null | 否 | — |

[通用认证与错误处理](api)

---

## 出卷可选的学生名单（班委及以上）

```http
GET /api/polls/roster
```

**访问条件：** 班委及以上

出卷时勾人用：在校状态正常的学生，带「是不是班委」和「政治面貌」给快捷键

**「是不是班委」必须 join users.role，绝不能读 students.class_position** ——
那个字段学生自己在「我的信息 → 申请修改」里就能提交改，拿它当权限等于允许自我
提权（models/user.py 里 role 那一列写得很清楚）。这是最容易踩进去的一个坑。

政治面貌则是**学生档案里的普通字段**，读它没有问题 —— 「仅团员」筛的是身份、
不是权限。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollRosterResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `items` | PollRosterItem[] | 是 | — |
| `items[].student_no` | string | 是 | — |
| `items[].name` | string | 否 | 默认：`""` |
| `items[].committee` | boolean | 否 | 班委及以上，供「仅班委」快捷键用；默认：`false` |
| `items[].political_status` | string | 否 | 政治面貌，供「仅团员」快捷键用；默认：`""` |

[通用认证与错误处理](api)

---

## 投票分享页公开信息（无需登录）

```http
GET /api/polls/share/{token}/info
```

**访问条件：** 可匿名访问；登录后可附加本人状态

外链分享页的数据源

公开：标题、完整描述、范围、状态、起止时间、应投人数、题数；
登录且在范围内（或发起人 / 管理员）：额外返回题目、我的作答和票数。
游客与范围外的人拿不到题目、选项、票数、名单，也不含发起人学号
（schema 没有继承 PollListItem，就是为了不把 creator_no 带出去）。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `token` | path | 是 | string | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollShareResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 默认：`false` |
| `mode` | string | 否 | 默认：`"questionnaire"` |
| `candidate_count` | integer | 否 | 默认：`0` |
| `status` | string | 是 | — |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `scope_label` | string | 否 | 全班 / 班委 / 团员 / 定向 N 人；默认：`""` |
| `question_count` | integer | 否 | 默认：`0` |
| `target_count` | integer | 否 | 应投人数；不可见结果时也返回真实人数；默认：`0` |
| `voted_count` | integer | 否 | 已投人数；结果不可见时为 0；默认：`0` |
| `is_login` | boolean | 否 | 默认：`false` |
| `in_scope` | boolean | 否 | 默认：`false` |
| `is_target` | boolean | 否 | 默认：`false` |
| `has_voted` | boolean | 否 | 默认：`false` |
| `results_visible` | boolean | 否 | 默认：`false` |
| `results_published` | boolean | 否 | 默认：`false` |
| `can_manage` | boolean | 否 | 默认：`false` |
| `can_vote` | boolean | 否 | 默认：`false` |
| `questions` | PollQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 是 | — |
| `questions[].title` | string | 是 | — |
| `questions[].qtype` | string | 否 | 默认：`"single"` |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].multiple` | boolean | 是 | — |
| `questions[].max_choices` | integer | 是 | — |
| `questions[].options` | string[] | 否 | 选项文案；确认题为空 |
| `questions[].my_choices` | integer[] | 否 | 我选中的下标；没投过是空数组 |
| `questions[].tallies` | integer[] / null | 否 | 每个选项的票数，下标与 options 对齐；结果不可见时为 None |
| `questions[].confirmed_count` | integer / null | 否 | 确认题：已确认人数，结果不可见时为 None |
| `ballot` | PollBallotResponse / null | 否 | — |
| `ballot.org_name` | string | 否 | 默认：`""` |
| `ballot.ballot_title` | string | 否 | 默认：`""` |
| `ballot.subtitle` | string | 否 | 默认：`""` |
| `ballot.instructions` | string | 否 | 默认：`""` |
| `ballot.max_winners` | integer | 否 | 默认：`1` |
| `ballot.writein_slots` | integer | 否 | 默认：`0` |
| `ballot.columns_per_row` | integer | 否 | 默认：`12` |
| `ballot.candidates` | PollBallotCandidateResponse[] | 否 | — |
| `ballot.candidates[].id` | integer | 是 | — |
| `ballot.candidates[].sort` | integer | 否 | 默认：`0` |
| `ballot.candidates[].name` | string | 是 | — |
| `my_ballot` | PollBallotSubmissionResponse / null | 否 | — |
| `my_ballot.id` | integer | 是 | — |
| `my_ballot.student_no` | string | 否 | 默认：`""` |
| `my_ballot.student_name` | string | 否 | 默认：`""` |
| `my_ballot.ballot_date` | string | 否 | 默认：`""` |
| `my_ballot.submitted_at` | string (date-time) / null | 否 | — |
| `my_ballot.is_valid` | boolean | 否 | 默认：`true` |
| `my_ballot.invalid_reason` | string | 否 | 默认：`""` |
| `my_ballot.agree_count` | integer | 否 | 默认：`0` |
| `my_ballot.marks` | PollBallotMarkResponse[] | 否 | — |
| `my_ballot.marks[].candidate_id` | integer / null | 否 | — |
| `my_ballot.marks[].candidate_name` | string | 否 | 默认：`""` |
| `my_ballot.marks[].mark` | string | 否 | 默认：`"abstain"` |
| `my_ballot.marks[].writein_order` | integer / null | 否 | — |

[通用认证与错误处理](api)

---

## 投票详情

```http
GET /api/polls/{poll_id}
```

**访问条件：** 需登录

题目 + 我的作答 + 结果（看不到结果时 tallies 是 None）+ can_vote

记名投票**不额外标注**，不记名才标出来（用户口径）：anonymous 字段就够了。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 分享页地址里的签名串（微信卡片用），前端拼 /share/vote/{token}；默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 不记名：界面上要标出来，记名反而不标；默认：`false` |
| `mode` | string | 否 | questionnaire / ballot；默认：`"questionnaire"` |
| `candidate_count` | integer | 否 | 默认：`0` |
| `status` | string | 是 | pending 未开始 / open 进行中 / locked 已暂停（临时停收票，解锁后还能投） / closed 已结束 |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `creator_no` | string | 否 | 默认：`""` |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `manager_nos` | string[] | 否 | — |
| `can_edit_managers` | boolean | 否 | 默认：`false` |
| `results_published_at` | string (date-time) / null | 否 | — |
| `results_pending` | boolean | 否 | 默认：`false` |
| `question_count` | integer | 否 | 默认：`0` |
| `scope_label` | string | 否 | 全班 / 班委 / 团员 / 定向 N 人；默认：`""` |
| `target_count` | integer | 否 | 应投人数，投票率的分母；默认：`0` |
| `voted_count` | integer | 否 | 已投人数；默认：`0` |
| `is_target` | boolean | 否 | 我在不在表决范围内；默认：`false` |
| `has_voted` | boolean | 否 | 我投没投；默认：`false` |
| `results_visible` | boolean | 否 | 我能不能看结果；默认：`false` |
| `can_manage` | boolean | 否 | 我是不是发起人或管理员，能不能结束/催票/删除；默认：`false` |
| `can_vote` | boolean | 否 | 我现在能不能投（进行中 + 我在范围内 + 我还没投过）；默认：`false` |
| `questions` | PollQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 是 | — |
| `questions[].title` | string | 是 | — |
| `questions[].qtype` | string | 否 | 默认：`"single"` |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].multiple` | boolean | 是 | — |
| `questions[].max_choices` | integer | 是 | — |
| `questions[].options` | string[] | 否 | 选项文案；确认题为空 |
| `questions[].my_choices` | integer[] | 否 | 我选中的下标；没投过是空数组 |
| `questions[].tallies` | integer[] / null | 否 | 每个选项的票数，下标与 options 对齐；结果不可见时为 None |
| `questions[].confirmed_count` | integer / null | 否 | 确认题：已确认人数，结果不可见时为 None |
| `ballot` | PollBallotResponse / null | 否 | — |
| `ballot.org_name` | string | 否 | 默认：`""` |
| `ballot.ballot_title` | string | 否 | 默认：`""` |
| `ballot.subtitle` | string | 否 | 默认：`""` |
| `ballot.instructions` | string | 否 | 默认：`""` |
| `ballot.max_winners` | integer | 否 | 默认：`1` |
| `ballot.writein_slots` | integer | 否 | 默认：`0` |
| `ballot.columns_per_row` | integer | 否 | 默认：`12` |
| `ballot.candidates` | PollBallotCandidateResponse[] | 否 | — |
| `ballot.candidates[].id` | integer | 是 | — |
| `ballot.candidates[].sort` | integer | 否 | 默认：`0` |
| `ballot.candidates[].name` | string | 是 | — |
| `my_ballot` | PollBallotSubmissionResponse / null | 否 | — |
| `my_ballot.id` | integer | 是 | — |
| `my_ballot.student_no` | string | 否 | 默认：`""` |
| `my_ballot.student_name` | string | 否 | 默认：`""` |
| `my_ballot.ballot_date` | string | 否 | 默认：`""` |
| `my_ballot.submitted_at` | string (date-time) / null | 否 | — |
| `my_ballot.is_valid` | boolean | 否 | 默认：`true` |
| `my_ballot.invalid_reason` | string | 否 | 默认：`""` |
| `my_ballot.agree_count` | integer | 否 | 默认：`0` |
| `my_ballot.marks` | PollBallotMarkResponse[] | 否 | — |
| `my_ballot.marks[].candidate_id` | integer / null | 否 | — |
| `my_ballot.marks[].candidate_name` | string | 否 | 默认：`""` |
| `my_ballot.marks[].mark` | string | 否 | 默认：`"abstain"` |
| `my_ballot.marks[].writein_order` | integer / null | 否 | — |

[通用认证与错误处理](api)

---

## 编辑投票（发起人/管理员）

```http
PATCH /api/polls/{poll_id}
```

**访问条件：** 需登录

改标题、描述、时间和记名方式；还没开始的还能整卷换题目

**时间按状态分档**，不是「编辑时一概不能改」：还没开始的两个都能改（把开场时间
往后推 = 推迟开始，总比删了重发强）；**已经开始的只能改截止时间**（start_at 已经
过去了，改它没有任何意义，还会把「开始时锁题」那条规则的依据弄乱）；**已结束的
一个都不给改** —— closed_at 优先于时间判断，改了也不会生效，允许就是骗人。

**题目和记名与否都只在这张卷子还没开始时能改** —— 两样都会「换一张票」：题目换了
下标就错位（作答存的是选项**下标**，models/poll.py 的 PollQuestion 写着这件事），
记名方式换了等于把已经投出去的票重新定义一遍（不记名的票突然有了主）。没开始时
库里不可能有这场投票的作答 —— can_vote 要求状态是 open，而 open 是按 start_at
现算的，没到点谁也提交不上来。所以那时把旧题删掉重建最省事：不用按题号去 diff
（题干改了、选项多一个少一个都要小心对齐），也不会留下废题。

表决范围才是真的一个字都不能动 —— 见 schemas/poll.py 的 PollUpdate。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`PollUpdate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `title` | string | 是 | 标题；最长长度：`200` |
| `description` | string | 否 | 描述；默认：`""`；最长长度：`2000` |
| `start_at` | string (date-time) / null | 否 | 新的开始时间，不传=不改。只有还没开始的投票能改 |
| `end_at` | string (date-time) / null | 否 | 新的截止时间，不传=不改。已经开始的（含已暂停）也能调整 |
| `anonymous` | boolean / null | 否 | 记名还是匿名，不传=不改。只有还没开始的投票能改 |
| `notify_on_start` | boolean / null | 否 | 开始时间是否提醒，不传=不改。只有还没开始、还没发过提醒时能改 |
| `questions` | PollQuestionIn[] / null | 否 | 传了就把题目整卷换掉，只对还没开始的投票有效 |
| `questions[].title` | string | 是 | 题干；最长长度：`500` |
| `questions[].qtype` | string / null | 否 | single/multiple/confirm；不传按 multiple 兼容旧客户端 |
| `questions[].required` | boolean | 否 | 确认题是否必答；其他题型恒为必答；默认：`true` |
| `questions[].multiple` | boolean | 否 | 兼容旧字段：是否多选；默认：`false` |
| `questions[].max_choices` | integer | 否 | 多选时最多选几项；单选/确认恒为 1；默认：`1`；最小值：`1.0` |
| `questions[].options` | string[] | 否 | 选项文案；最多项数：`26` |
| `ballot` | PollBallotIn / null | 否 | 选票模式配置；不传=不改，只有还没开始的选票能改 |
| `ballot.org_name` | string | 否 | 单位 / 组织名称；默认：`""`；最长长度：`200` |
| `ballot.ballot_title` | string | 否 | 选票抬头；默认：`""`；最长长度：`200` |
| `ballot.subtitle` | string | 否 | 排序说明等副标题；默认：`""`；最长长度：`200` |
| `ballot.instructions` | string | 否 | 填票说明；默认：`""`；最长长度：`5000` |
| `ballot.max_winners` | integer | 否 | 应选人数；默认：`1`；最小值：`1.0` |
| `ballot.writein_slots` | integer | 否 | 另选他人栏数；默认：`0`；最小值：`0.0`；最大值：`20.0` |
| `ballot.columns_per_row` | integer | 否 | 每行候选人数量；默认：`12`；最小值：`1.0`；最大值：`20.0` |
| `ballot.candidates` | PollBallotCandidateIn[] | 否 | 候选人，按展示顺序；最多项数：`100` |
| `ballot.candidates[].name` | string | 是 | 候选人姓名；最长长度：`50` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 分享页地址里的签名串（微信卡片用），前端拼 /share/vote/{token}；默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 不记名：界面上要标出来，记名反而不标；默认：`false` |
| `mode` | string | 否 | questionnaire / ballot；默认：`"questionnaire"` |
| `candidate_count` | integer | 否 | 默认：`0` |
| `status` | string | 是 | pending 未开始 / open 进行中 / locked 已暂停（临时停收票，解锁后还能投） / closed 已结束 |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `creator_no` | string | 否 | 默认：`""` |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `manager_nos` | string[] | 否 | — |
| `can_edit_managers` | boolean | 否 | 默认：`false` |
| `results_published_at` | string (date-time) / null | 否 | — |
| `results_pending` | boolean | 否 | 默认：`false` |
| `question_count` | integer | 否 | 默认：`0` |
| `scope_label` | string | 否 | 全班 / 班委 / 团员 / 定向 N 人；默认：`""` |
| `target_count` | integer | 否 | 应投人数，投票率的分母；默认：`0` |
| `voted_count` | integer | 否 | 已投人数；默认：`0` |
| `is_target` | boolean | 否 | 我在不在表决范围内；默认：`false` |
| `has_voted` | boolean | 否 | 我投没投；默认：`false` |
| `results_visible` | boolean | 否 | 我能不能看结果；默认：`false` |
| `can_manage` | boolean | 否 | 我是不是发起人或管理员，能不能结束/催票/删除；默认：`false` |
| `can_vote` | boolean | 否 | 我现在能不能投（进行中 + 我在范围内 + 我还没投过）；默认：`false` |
| `questions` | PollQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 是 | — |
| `questions[].title` | string | 是 | — |
| `questions[].qtype` | string | 否 | 默认：`"single"` |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].multiple` | boolean | 是 | — |
| `questions[].max_choices` | integer | 是 | — |
| `questions[].options` | string[] | 否 | 选项文案；确认题为空 |
| `questions[].my_choices` | integer[] | 否 | 我选中的下标；没投过是空数组 |
| `questions[].tallies` | integer[] / null | 否 | 每个选项的票数，下标与 options 对齐；结果不可见时为 None |
| `questions[].confirmed_count` | integer / null | 否 | 确认题：已确认人数，结果不可见时为 None |
| `ballot` | PollBallotResponse / null | 否 | — |
| `ballot.org_name` | string | 否 | 默认：`""` |
| `ballot.ballot_title` | string | 否 | 默认：`""` |
| `ballot.subtitle` | string | 否 | 默认：`""` |
| `ballot.instructions` | string | 否 | 默认：`""` |
| `ballot.max_winners` | integer | 否 | 默认：`1` |
| `ballot.writein_slots` | integer | 否 | 默认：`0` |
| `ballot.columns_per_row` | integer | 否 | 默认：`12` |
| `ballot.candidates` | PollBallotCandidateResponse[] | 否 | — |
| `ballot.candidates[].id` | integer | 是 | — |
| `ballot.candidates[].sort` | integer | 否 | 默认：`0` |
| `ballot.candidates[].name` | string | 是 | — |
| `my_ballot` | PollBallotSubmissionResponse / null | 否 | — |
| `my_ballot.id` | integer | 是 | — |
| `my_ballot.student_no` | string | 否 | 默认：`""` |
| `my_ballot.student_name` | string | 否 | 默认：`""` |
| `my_ballot.ballot_date` | string | 否 | 默认：`""` |
| `my_ballot.submitted_at` | string (date-time) / null | 否 | — |
| `my_ballot.is_valid` | boolean | 否 | 默认：`true` |
| `my_ballot.invalid_reason` | string | 否 | 默认：`""` |
| `my_ballot.agree_count` | integer | 否 | 默认：`0` |
| `my_ballot.marks` | PollBallotMarkResponse[] | 否 | — |
| `my_ballot.marks[].candidate_id` | integer / null | 否 | — |
| `my_ballot.marks[].candidate_name` | string | 否 | 默认：`""` |
| `my_ballot.marks[].mark` | string | 否 | 默认：`"abstain"` |
| `my_ballot.marks[].writein_order` | integer / null | 否 | — |

[通用认证与错误处理](api)

---

## 删除投票（发起人/管理员）

```http
DELETE /api/polls/{poll_id}
```

**访问条件：** 需登录

删掉一场投票和它的全部痕迹

**允许删已经有人投过的**（前端确认框会写明「已有 N 人投票」）：不然一张发错的
卷子只要有人投过就永远纠正不了，只能一直挂在那里。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 设置共同管理人

```http
PUT /api/polls/{poll_id}/managers
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`PollManagersUpdate`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `manager_nos` | string[] | 否 | 最多项数：`50` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 分享页地址里的签名串（微信卡片用），前端拼 /share/vote/{token}；默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 不记名：界面上要标出来，记名反而不标；默认：`false` |
| `mode` | string | 否 | questionnaire / ballot；默认：`"questionnaire"` |
| `candidate_count` | integer | 否 | 默认：`0` |
| `status` | string | 是 | pending 未开始 / open 进行中 / locked 已暂停（临时停收票，解锁后还能投） / closed 已结束 |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `creator_no` | string | 否 | 默认：`""` |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `manager_nos` | string[] | 否 | — |
| `can_edit_managers` | boolean | 否 | 默认：`false` |
| `results_published_at` | string (date-time) / null | 否 | — |
| `results_pending` | boolean | 否 | 默认：`false` |
| `question_count` | integer | 否 | 默认：`0` |
| `scope_label` | string | 否 | 全班 / 班委 / 团员 / 定向 N 人；默认：`""` |
| `target_count` | integer | 否 | 应投人数，投票率的分母；默认：`0` |
| `voted_count` | integer | 否 | 已投人数；默认：`0` |
| `is_target` | boolean | 否 | 我在不在表决范围内；默认：`false` |
| `has_voted` | boolean | 否 | 我投没投；默认：`false` |
| `results_visible` | boolean | 否 | 我能不能看结果；默认：`false` |
| `can_manage` | boolean | 否 | 我是不是发起人或管理员，能不能结束/催票/删除；默认：`false` |
| `can_vote` | boolean | 否 | 我现在能不能投（进行中 + 我在范围内 + 我还没投过）；默认：`false` |
| `questions` | PollQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 是 | — |
| `questions[].title` | string | 是 | — |
| `questions[].qtype` | string | 否 | 默认：`"single"` |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].multiple` | boolean | 是 | — |
| `questions[].max_choices` | integer | 是 | — |
| `questions[].options` | string[] | 否 | 选项文案；确认题为空 |
| `questions[].my_choices` | integer[] | 否 | 我选中的下标；没投过是空数组 |
| `questions[].tallies` | integer[] / null | 否 | 每个选项的票数，下标与 options 对齐；结果不可见时为 None |
| `questions[].confirmed_count` | integer / null | 否 | 确认题：已确认人数，结果不可见时为 None |
| `ballot` | PollBallotResponse / null | 否 | — |
| `ballot.org_name` | string | 否 | 默认：`""` |
| `ballot.ballot_title` | string | 否 | 默认：`""` |
| `ballot.subtitle` | string | 否 | 默认：`""` |
| `ballot.instructions` | string | 否 | 默认：`""` |
| `ballot.max_winners` | integer | 否 | 默认：`1` |
| `ballot.writein_slots` | integer | 否 | 默认：`0` |
| `ballot.columns_per_row` | integer | 否 | 默认：`12` |
| `ballot.candidates` | PollBallotCandidateResponse[] | 否 | — |
| `ballot.candidates[].id` | integer | 是 | — |
| `ballot.candidates[].sort` | integer | 否 | 默认：`0` |
| `ballot.candidates[].name` | string | 是 | — |
| `my_ballot` | PollBallotSubmissionResponse / null | 否 | — |
| `my_ballot.id` | integer | 是 | — |
| `my_ballot.student_no` | string | 否 | 默认：`""` |
| `my_ballot.student_name` | string | 否 | 默认：`""` |
| `my_ballot.ballot_date` | string | 否 | 默认：`""` |
| `my_ballot.submitted_at` | string (date-time) / null | 否 | — |
| `my_ballot.is_valid` | boolean | 否 | 默认：`true` |
| `my_ballot.invalid_reason` | string | 否 | 默认：`""` |
| `my_ballot.agree_count` | integer | 否 | 默认：`0` |
| `my_ballot.marks` | PollBallotMarkResponse[] | 否 | — |
| `my_ballot.marks[].candidate_id` | integer / null | 否 | — |
| `my_ballot.marks[].candidate_name` | string | 否 | 默认：`""` |
| `my_ballot.marks[].mark` | string | 否 | 默认：`"abstain"` |
| `my_ballot.marks[].writein_order` | integer / null | 否 | — |

[通用认证与错误处理](api)

---

## 发布投票结果

```http
POST /api/polls/{poll_id}/publish-results
```

**访问条件：** 班委及以上

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 分享页地址里的签名串（微信卡片用），前端拼 /share/vote/{token}；默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 不记名：界面上要标出来，记名反而不标；默认：`false` |
| `mode` | string | 否 | questionnaire / ballot；默认：`"questionnaire"` |
| `candidate_count` | integer | 否 | 默认：`0` |
| `status` | string | 是 | pending 未开始 / open 进行中 / locked 已暂停（临时停收票，解锁后还能投） / closed 已结束 |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `creator_no` | string | 否 | 默认：`""` |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `manager_nos` | string[] | 否 | — |
| `can_edit_managers` | boolean | 否 | 默认：`false` |
| `results_published_at` | string (date-time) / null | 否 | — |
| `results_pending` | boolean | 否 | 默认：`false` |
| `question_count` | integer | 否 | 默认：`0` |
| `scope_label` | string | 否 | 全班 / 班委 / 团员 / 定向 N 人；默认：`""` |
| `target_count` | integer | 否 | 应投人数，投票率的分母；默认：`0` |
| `voted_count` | integer | 否 | 已投人数；默认：`0` |
| `is_target` | boolean | 否 | 我在不在表决范围内；默认：`false` |
| `has_voted` | boolean | 否 | 我投没投；默认：`false` |
| `results_visible` | boolean | 否 | 我能不能看结果；默认：`false` |
| `can_manage` | boolean | 否 | 我是不是发起人或管理员，能不能结束/催票/删除；默认：`false` |
| `can_vote` | boolean | 否 | 我现在能不能投（进行中 + 我在范围内 + 我还没投过）；默认：`false` |
| `questions` | PollQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 是 | — |
| `questions[].title` | string | 是 | — |
| `questions[].qtype` | string | 否 | 默认：`"single"` |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].multiple` | boolean | 是 | — |
| `questions[].max_choices` | integer | 是 | — |
| `questions[].options` | string[] | 否 | 选项文案；确认题为空 |
| `questions[].my_choices` | integer[] | 否 | 我选中的下标；没投过是空数组 |
| `questions[].tallies` | integer[] / null | 否 | 每个选项的票数，下标与 options 对齐；结果不可见时为 None |
| `questions[].confirmed_count` | integer / null | 否 | 确认题：已确认人数，结果不可见时为 None |
| `ballot` | PollBallotResponse / null | 否 | — |
| `ballot.org_name` | string | 否 | 默认：`""` |
| `ballot.ballot_title` | string | 否 | 默认：`""` |
| `ballot.subtitle` | string | 否 | 默认：`""` |
| `ballot.instructions` | string | 否 | 默认：`""` |
| `ballot.max_winners` | integer | 否 | 默认：`1` |
| `ballot.writein_slots` | integer | 否 | 默认：`0` |
| `ballot.columns_per_row` | integer | 否 | 默认：`12` |
| `ballot.candidates` | PollBallotCandidateResponse[] | 否 | — |
| `ballot.candidates[].id` | integer | 是 | — |
| `ballot.candidates[].sort` | integer | 否 | 默认：`0` |
| `ballot.candidates[].name` | string | 是 | — |
| `my_ballot` | PollBallotSubmissionResponse / null | 否 | — |
| `my_ballot.id` | integer | 是 | — |
| `my_ballot.student_no` | string | 否 | 默认：`""` |
| `my_ballot.student_name` | string | 否 | 默认：`""` |
| `my_ballot.ballot_date` | string | 否 | 默认：`""` |
| `my_ballot.submitted_at` | string (date-time) / null | 否 | — |
| `my_ballot.is_valid` | boolean | 否 | 默认：`true` |
| `my_ballot.invalid_reason` | string | 否 | 默认：`""` |
| `my_ballot.agree_count` | integer | 否 | 默认：`0` |
| `my_ballot.marks` | PollBallotMarkResponse[] | 否 | — |
| `my_ballot.marks[].candidate_id` | integer / null | 否 | — |
| `my_ballot.marks[].candidate_name` | string | 否 | 默认：`""` |
| `my_ballot.marks[].mark` | string | 否 | 默认：`"abstain"` |
| `my_ballot.marks[].writein_order` | integer / null | 否 | — |

[通用认证与错误处理](api)

---

## 投票（整卷一次提交）

```http
POST /api/polls/{poll_id}/vote
```

**访问条件：** 需登录

一人一卷、整卷一次提交，**投过就不能再投**（不许改票）

下面三个判断合起来就是 poll_service.can_vote，拆开写只是为了让每种情况都回一句
说得清楚的话（can_vote 那边是个布尔，够 detail 用）。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`PollVoteIn`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `answers` | PollAnswerIn[] | 是 | 最少项数：`1` |
| `answers[].question_id` | integer | 是 | — |
| `answers[].choices` | integer[] | 是 | 选中选项的**下标** |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 分享页地址里的签名串（微信卡片用），前端拼 /share/vote/{token}；默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 不记名：界面上要标出来，记名反而不标；默认：`false` |
| `mode` | string | 否 | questionnaire / ballot；默认：`"questionnaire"` |
| `candidate_count` | integer | 否 | 默认：`0` |
| `status` | string | 是 | pending 未开始 / open 进行中 / locked 已暂停（临时停收票，解锁后还能投） / closed 已结束 |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `creator_no` | string | 否 | 默认：`""` |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `manager_nos` | string[] | 否 | — |
| `can_edit_managers` | boolean | 否 | 默认：`false` |
| `results_published_at` | string (date-time) / null | 否 | — |
| `results_pending` | boolean | 否 | 默认：`false` |
| `question_count` | integer | 否 | 默认：`0` |
| `scope_label` | string | 否 | 全班 / 班委 / 团员 / 定向 N 人；默认：`""` |
| `target_count` | integer | 否 | 应投人数，投票率的分母；默认：`0` |
| `voted_count` | integer | 否 | 已投人数；默认：`0` |
| `is_target` | boolean | 否 | 我在不在表决范围内；默认：`false` |
| `has_voted` | boolean | 否 | 我投没投；默认：`false` |
| `results_visible` | boolean | 否 | 我能不能看结果；默认：`false` |
| `can_manage` | boolean | 否 | 我是不是发起人或管理员，能不能结束/催票/删除；默认：`false` |
| `can_vote` | boolean | 否 | 我现在能不能投（进行中 + 我在范围内 + 我还没投过）；默认：`false` |
| `questions` | PollQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 是 | — |
| `questions[].title` | string | 是 | — |
| `questions[].qtype` | string | 否 | 默认：`"single"` |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].multiple` | boolean | 是 | — |
| `questions[].max_choices` | integer | 是 | — |
| `questions[].options` | string[] | 否 | 选项文案；确认题为空 |
| `questions[].my_choices` | integer[] | 否 | 我选中的下标；没投过是空数组 |
| `questions[].tallies` | integer[] / null | 否 | 每个选项的票数，下标与 options 对齐；结果不可见时为 None |
| `questions[].confirmed_count` | integer / null | 否 | 确认题：已确认人数，结果不可见时为 None |
| `ballot` | PollBallotResponse / null | 否 | — |
| `ballot.org_name` | string | 否 | 默认：`""` |
| `ballot.ballot_title` | string | 否 | 默认：`""` |
| `ballot.subtitle` | string | 否 | 默认：`""` |
| `ballot.instructions` | string | 否 | 默认：`""` |
| `ballot.max_winners` | integer | 否 | 默认：`1` |
| `ballot.writein_slots` | integer | 否 | 默认：`0` |
| `ballot.columns_per_row` | integer | 否 | 默认：`12` |
| `ballot.candidates` | PollBallotCandidateResponse[] | 否 | — |
| `ballot.candidates[].id` | integer | 是 | — |
| `ballot.candidates[].sort` | integer | 否 | 默认：`0` |
| `ballot.candidates[].name` | string | 是 | — |
| `my_ballot` | PollBallotSubmissionResponse / null | 否 | — |
| `my_ballot.id` | integer | 是 | — |
| `my_ballot.student_no` | string | 否 | 默认：`""` |
| `my_ballot.student_name` | string | 否 | 默认：`""` |
| `my_ballot.ballot_date` | string | 否 | 默认：`""` |
| `my_ballot.submitted_at` | string (date-time) / null | 否 | — |
| `my_ballot.is_valid` | boolean | 否 | 默认：`true` |
| `my_ballot.invalid_reason` | string | 否 | 默认：`""` |
| `my_ballot.agree_count` | integer | 否 | 默认：`0` |
| `my_ballot.marks` | PollBallotMarkResponse[] | 否 | — |
| `my_ballot.marks[].candidate_id` | integer / null | 否 | — |
| `my_ballot.marks[].candidate_name` | string | 否 | 默认：`""` |
| `my_ballot.marks[].mark` | string | 否 | 默认：`"abstain"` |
| `my_ballot.marks[].writein_order` | integer / null | 否 | — |

[通用认证与错误处理](api)

---

## 提交电子选票（选票模式）

```http
POST /api/polls/{poll_id}/ballot
```

**访问条件：** 需登录

一人一张，提交后不能改；超过应选人数仍保存，但标记为无效票

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`PollBallotSubmitIn`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `ballot_date` | string | 否 | 填票日期；默认：`""`；最长长度：`50` |
| `marks` | PollBallotMarkIn[] | 否 | 最多项数：`200` |
| `marks[].candidate_id` | integer / null | 否 | 候选人 ID；另选他人为空 |
| `marks[].candidate_name` | string | 否 | 另选他人姓名；默认：`""`；最长长度：`50` |
| `marks[].mark` | string / null | 否 | agree / disagree / abstain；另选他人不需要 |
| `marks[].writein_order` | integer / null | 否 | 另选他人顺序 |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 分享页地址里的签名串（微信卡片用），前端拼 /share/vote/{token}；默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 不记名：界面上要标出来，记名反而不标；默认：`false` |
| `mode` | string | 否 | questionnaire / ballot；默认：`"questionnaire"` |
| `candidate_count` | integer | 否 | 默认：`0` |
| `status` | string | 是 | pending 未开始 / open 进行中 / locked 已暂停（临时停收票，解锁后还能投） / closed 已结束 |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `creator_no` | string | 否 | 默认：`""` |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `manager_nos` | string[] | 否 | — |
| `can_edit_managers` | boolean | 否 | 默认：`false` |
| `results_published_at` | string (date-time) / null | 否 | — |
| `results_pending` | boolean | 否 | 默认：`false` |
| `question_count` | integer | 否 | 默认：`0` |
| `scope_label` | string | 否 | 全班 / 班委 / 团员 / 定向 N 人；默认：`""` |
| `target_count` | integer | 否 | 应投人数，投票率的分母；默认：`0` |
| `voted_count` | integer | 否 | 已投人数；默认：`0` |
| `is_target` | boolean | 否 | 我在不在表决范围内；默认：`false` |
| `has_voted` | boolean | 否 | 我投没投；默认：`false` |
| `results_visible` | boolean | 否 | 我能不能看结果；默认：`false` |
| `can_manage` | boolean | 否 | 我是不是发起人或管理员，能不能结束/催票/删除；默认：`false` |
| `can_vote` | boolean | 否 | 我现在能不能投（进行中 + 我在范围内 + 我还没投过）；默认：`false` |
| `questions` | PollQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 是 | — |
| `questions[].title` | string | 是 | — |
| `questions[].qtype` | string | 否 | 默认：`"single"` |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].multiple` | boolean | 是 | — |
| `questions[].max_choices` | integer | 是 | — |
| `questions[].options` | string[] | 否 | 选项文案；确认题为空 |
| `questions[].my_choices` | integer[] | 否 | 我选中的下标；没投过是空数组 |
| `questions[].tallies` | integer[] / null | 否 | 每个选项的票数，下标与 options 对齐；结果不可见时为 None |
| `questions[].confirmed_count` | integer / null | 否 | 确认题：已确认人数，结果不可见时为 None |
| `ballot` | PollBallotResponse / null | 否 | — |
| `ballot.org_name` | string | 否 | 默认：`""` |
| `ballot.ballot_title` | string | 否 | 默认：`""` |
| `ballot.subtitle` | string | 否 | 默认：`""` |
| `ballot.instructions` | string | 否 | 默认：`""` |
| `ballot.max_winners` | integer | 否 | 默认：`1` |
| `ballot.writein_slots` | integer | 否 | 默认：`0` |
| `ballot.columns_per_row` | integer | 否 | 默认：`12` |
| `ballot.candidates` | PollBallotCandidateResponse[] | 否 | — |
| `ballot.candidates[].id` | integer | 是 | — |
| `ballot.candidates[].sort` | integer | 否 | 默认：`0` |
| `ballot.candidates[].name` | string | 是 | — |
| `my_ballot` | PollBallotSubmissionResponse / null | 否 | — |
| `my_ballot.id` | integer | 是 | — |
| `my_ballot.student_no` | string | 否 | 默认：`""` |
| `my_ballot.student_name` | string | 否 | 默认：`""` |
| `my_ballot.ballot_date` | string | 否 | 默认：`""` |
| `my_ballot.submitted_at` | string (date-time) / null | 否 | — |
| `my_ballot.is_valid` | boolean | 否 | 默认：`true` |
| `my_ballot.invalid_reason` | string | 否 | 默认：`""` |
| `my_ballot.agree_count` | integer | 否 | 默认：`0` |
| `my_ballot.marks` | PollBallotMarkResponse[] | 否 | — |
| `my_ballot.marks[].candidate_id` | integer / null | 否 | — |
| `my_ballot.marks[].candidate_name` | string | 否 | 默认：`""` |
| `my_ballot.marks[].mark` | string | 否 | 默认：`"abstain"` |
| `my_ballot.marks[].writein_order` | integer / null | 否 | — |

[通用认证与错误处理](api)

---

## 选票统计（结果可见时）

```http
GET /api/polls/{poll_id}/ballot-result
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollBallotResultResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total_submissions` | integer | 否 | 默认：`0` |
| `valid_count` | integer | 否 | 默认：`0` |
| `invalid_count` | integer | 否 | 默认：`0` |
| `target_count` | integer | 否 | 默认：`0` |
| `candidates` | PollBallotCandidateResult[] | 否 | — |
| `candidates[].candidate_id` | integer / null | 否 | — |
| `candidates[].name` | string | 是 | — |
| `candidates[].agree` | integer | 否 | 默认：`0` |
| `candidates[].disagree` | integer | 否 | 默认：`0` |
| `candidates[].abstain` | integer | 否 | 默认：`0` |
| `candidates[].percent` | integer | 否 | 默认：`0` |
| `candidates[].is_writein` | boolean | 否 | 默认：`false` |
| `writeins` | PollBallotWriteinResult[] | 否 | — |
| `writeins[].name` | string | 是 | — |
| `writeins[].count` | integer | 否 | 默认：`0` |
| `results_visible` | boolean | 否 | 默认：`false` |
| `results_pending` | boolean | 否 | 默认：`false` |
| `report_generated_at` | string / null | 否 | 计票报告生成时刻（YYYY-MM-DD HH:MM），空=还没生成 |
| `report_generated_by` | string / null | 否 | 生成计票报告的人 |

[通用认证与错误处理](api)

---

## 导出全部选票 PDF（发起人/管理员）

```http
GET /api/polls/{poll_id}/ballots/pdf
```

**访问条件：** 需登录

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 下载一张空白选票 PDF（发起人/管理员）

```http
GET /api/polls/{poll_id}/ballots/blank.pdf
```

**访问条件：** 需登录

打印出来现场发的那张空白票

和「导出选票」只差两处：没有「导出自…导出时间…第x张/共y张」那行页脚 ——
空白票不是某一摞导出成品里的一张，印上张数反倒像已经投过；也没有投票人
和任何标记。候选人、填写说明、日期跟真票一模一样，印出来直接能填。

**不要求已经有人投票**：空白票就是会前印的，投票没开始、一张没投都能下。
水印、文件访问日志和导出选票同一套（source 也是 poll_ballot，靠
file_title 里的「空白选票」区分）。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |
| `download` | query | 否 | boolean | true=作为附件下载，false=浏览器内预览；默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 能当监票人/计票人的域外账号（发起人/管理员）

```http
GET /api/polls/{poll_id}/ballot-report/signers
```

**访问条件：** 需登录

可签这份报告的**域外账号**名单，本场表决人前端从投票名单里取

只列域外账号：在册学生已经在「投票名单」那个下拉里了，两边合起来才是完整的
可选范围（`_report_signer` 也只认这两类）。域外账号没有 Student 行，前端拿不到
他们，所以单开一个接口。

`has_sign_photo` 给前端标一句「没上传签字，落款会留手写横线」，不隐藏 ——
监票人本人是谁比有没有图更重要。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 计票报告可关联的签到 / 点名场次（发起人/管理员）

```http
GET /api/polls/{poll_id}/tally-attendances
```

**访问条件：** 需登录

投票开始前后 3 天内、已经结算完的考勤场次，连同「到」的人数

只用考勤记录做来源，不用签到表：签到结束时会结算出一份考勤记录，没结算的
签到在库里就没有明细，实到多少人根本说不出来 —— 用它当来源，等于把「只能
选已结算的场次」这条规则落实在查询里，而不是靠前端过滤。

实到少于已收回选票的场次照样返回，但标成不可选：报告上「实到会」同时就是
「发出选票」，收回的票比到场的人多，纸面立刻自相矛盾。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollTallyAttendanceResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total_submissions` | integer | 否 | 默认：`0` |
| `items` | PollTallyAttendanceOption[] | 否 | — |
| `items[].record_id` | integer | 是 | — |
| `items[].kind` | string | 是 | checkin=签到结算 / rollcall=点名 / import=导入 |
| `items[].title` | string | 否 | 默认：`""` |
| `items[].at` | string | 否 | 场次时刻，显示用；默认：`""` |
| `items[].expected` | integer | 否 | 应到（该签到的目标人数）；默认：`0`；最小值：`0.0` |
| `items[].present` | integer | 否 | 实到（状态为「到」的人数，含迟到）；默认：`0`；最小值：`0.0` |
| `items[].usable` | boolean | 否 | 能不能选：实到必须不少于已收回选票；默认：`true` |
| `items[].reason` | string | 否 | 不能选的原因，直接显示给操作人；默认：`""` |

[通用认证与错误处理](api)

---

## 下载已生成的计票报告 PDF（发起人/管理员）

```http
GET /api/polls/{poll_id}/ballot-report
```

**访问条件：** 需登录

下载当年生成的那一份计票报告

只读文件、不重新排版：重新排版意味着报告内容会跟着库里的数据变，而纸面上
那份已经签了字，两边必须对得上。管理权判定与生成一致（发起人/共同管理人/管理员）。

文件丢了就直说，**不自动重生成** —— 「每场只能生成一次」这条不能被一个
文件丢失悄悄绕过去；真需要的话由管理员人工补。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |
| `download` | query | 否 | boolean | true=作为附件下载，false=浏览器内预览；默认：`false` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 生成计票报告 PDF（发起人/管理员，投票结束后，每场一次）

```http
POST /api/polls/{poll_id}/ballot-report
```

**访问条件：** 需登录

把投票结果排成一份可打印、可签字的「计票报告」

**只在投票结束后能出**：报告里有「收回 / 有效 / 无效」这些终态数字，
进行中生成的话，过一会儿数据就变了，签了字的纸和系统对不上。

**每场只许生成一次**：生成时手填的应到/实到、选的监票人/计票人签字都写进纸面，
允许重生成就能拿同一场投票出两份数字一样的「不同报告」。所以生成后文件固化在
data/tally_reports/{poll_id}.pdf，记录写进 polls.tally_report_at/by，之后只走
下面的下载接口。

票数全部由 ballot_result 现算，前端传什么都不认；手填的只有标题、应到会、
实到会、监票人/计票人。

应到会 ≥ 实到会 ≥ 收回票数，两条都校验 —— 报告上的数字必须自洽，
否则打印出来是一份自相矛盾的凭证。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |
| `deliver` | query | 否 | boolean | false=只生成并落盘，不返回 PDF 文件；默认：`true` |

### 请求体

媒体类型：`application/json`；请求体必填。

模型：`PollTallyReportIn`。表中嵌套字段的必需性以所属对象存在为前提。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `title` | string | 否 | 报告标题，可改成「××选举计票报告」；默认：`"计票报告"`；最长长度：`60` |
| `attendees_expected` | integer | 是 | 应到会人数（手填）；最小值：`0.0` |
| `attendees_present` | integer | 是 | 实到会人数（手填）；最小值：`0.0` |
| `supervisor_no` | string | 否 | 监票人学号，可为空（不印签字）；默认：`""`；最长长度：`20` |
| `counter_no` | string | 否 | 计票人学号，可为空（不印签字）；默认：`""`；最长长度：`20` |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---

## 投票名单与记名明细（发起人/管理员）

```http
GET /api/polls/{poll_id}/ballots
```

**访问条件：** 需登录

谁投了、谁没投（催票按它算未投人数）；记名投票再带上谁投了什么

**不记名投票一样给这份名单**，只是每行的 choices 恒为 None ——
「谁投了什么」在接口层就不返回（用户口径：不做数据库级不记名，接口级够了）。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollBallotsResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `total` | integer | 是 | — |
| `voted_count` | integer | 是 | — |
| `rows` | PollBallotRow[] | 是 | — |
| `rows[].student_no` | string | 是 | — |
| `rows[].name` | string | 否 | 默认：`""` |
| `rows[].voted` | boolean | 否 | 默认：`false` |
| `rows[].voted_at` | string (date-time) / null | 否 | — |
| `rows[].frozen` | boolean | 否 | 账号被冻结：投不了票，催票时也会跳过；默认：`false` |
| `rows[].choices` | object / null | 否 | 记名投票才有：{题目 ID: 选中的下标}（JSON 的键是字符串，前端用 String(q.id) 取）。不记名恒为 None；记名但此人没投是空对象 |
| `rows[].ballot` | PollBallotSubmissionResponse / null | 否 | 选票模式记名时才返回这张选票；不记名恒为 None |
| `rows[].ballot.id` | integer | 是 | — |
| `rows[].ballot.student_no` | string | 否 | 默认：`""` |
| `rows[].ballot.student_name` | string | 否 | 默认：`""` |
| `rows[].ballot.ballot_date` | string | 否 | 默认：`""` |
| `rows[].ballot.submitted_at` | string (date-time) / null | 否 | — |
| `rows[].ballot.is_valid` | boolean | 否 | 默认：`true` |
| `rows[].ballot.invalid_reason` | string | 否 | 默认：`""` |
| `rows[].ballot.agree_count` | integer | 否 | 默认：`0` |
| `rows[].ballot.marks` | PollBallotMarkResponse[] | 否 | — |
| `rows[].ballot.marks[].candidate_id` | integer / null | 否 | — |
| `rows[].ballot.marks[].candidate_name` | string | 否 | 默认：`""` |
| `rows[].ballot.marks[].mark` | string | 否 | 默认：`"abstain"` |
| `rows[].ballot.marks[].writein_order` | integer / null | 否 | — |

[通用认证与错误处理](api)

---

## 催还没投的人（发起人/管理员）

```http
POST /api/polls/{poll_id}/remind
```

**访问条件：** 需登录

给「还没投」的人各推一条提醒。四条口径：

- 分母是**表决名单**（不是全班），只在名单里的人才有票可投
- **已投的跳过**：催了也没用，人家已经投了
- **冻结账号跳过**：投票接口会拒他们，推了也白推
- **操作人自己跳过**：他正对着页面点催票，再给自己推一条纯属噪音

前三条前端算按钮上的「未投 N 人」时要同样排除，否则按钮说 3 人、
提示说「已提醒 1 人」，发起人会以为漏推了（api/notices.py 专门写过这条教训）。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollRemindResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `reminded` | integer | 是 | — |

[通用认证与错误处理](api)

---

## 立即结束（发起人/管理员）

```http
POST /api/polls/{poll_id}/close
```

**访问条件：** 需登录

手动结束：把 closed_at 记成此刻。**重复调用幂等**

幂等不只是「不报错」：已经结束就不再改写 closed_at（否则「什么时候结束的」会
被每次点击往后推），也不再记日志（否则操作日志里会出现一串假记录）。
写 closed_at 而不是改 end_at —— 改了就再也看不出这场原本打算什么时候截止。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollCloseResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `status` | string | 是 | — |
| `voted_count` | integer | 是 | — |

[通用认证与错误处理](api)

---

## 延长投票截止时间 5 分钟（发起人/管理员）

```http
POST /api/polls/{poll_id}/extend
```

**访问条件：** 需登录

截止前可反复延长，每次 5 分钟（和签到的「延长5分钟」同一交互）

只改 end_at，不动 start_at。已经手动结束（closed_at 有值）或已经过了 end_at
就不能再延长 —— 否则等于把一场已经结束的投票重新拉回进行中。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 分享页地址里的签名串（微信卡片用），前端拼 /share/vote/{token}；默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 不记名：界面上要标出来，记名反而不标；默认：`false` |
| `mode` | string | 否 | questionnaire / ballot；默认：`"questionnaire"` |
| `candidate_count` | integer | 否 | 默认：`0` |
| `status` | string | 是 | pending 未开始 / open 进行中 / locked 已暂停（临时停收票，解锁后还能投） / closed 已结束 |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `creator_no` | string | 否 | 默认：`""` |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `manager_nos` | string[] | 否 | — |
| `can_edit_managers` | boolean | 否 | 默认：`false` |
| `results_published_at` | string (date-time) / null | 否 | — |
| `results_pending` | boolean | 否 | 默认：`false` |
| `question_count` | integer | 否 | 默认：`0` |
| `scope_label` | string | 否 | 全班 / 班委 / 团员 / 定向 N 人；默认：`""` |
| `target_count` | integer | 否 | 应投人数，投票率的分母；默认：`0` |
| `voted_count` | integer | 否 | 已投人数；默认：`0` |
| `is_target` | boolean | 否 | 我在不在表决范围内；默认：`false` |
| `has_voted` | boolean | 否 | 我投没投；默认：`false` |
| `results_visible` | boolean | 否 | 我能不能看结果；默认：`false` |
| `can_manage` | boolean | 否 | 我是不是发起人或管理员，能不能结束/催票/删除；默认：`false` |
| `can_vote` | boolean | 否 | 我现在能不能投（进行中 + 我在范围内 + 我还没投过）；默认：`false` |
| `questions` | PollQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 是 | — |
| `questions[].title` | string | 是 | — |
| `questions[].qtype` | string | 否 | 默认：`"single"` |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].multiple` | boolean | 是 | — |
| `questions[].max_choices` | integer | 是 | — |
| `questions[].options` | string[] | 否 | 选项文案；确认题为空 |
| `questions[].my_choices` | integer[] | 否 | 我选中的下标；没投过是空数组 |
| `questions[].tallies` | integer[] / null | 否 | 每个选项的票数，下标与 options 对齐；结果不可见时为 None |
| `questions[].confirmed_count` | integer / null | 否 | 确认题：已确认人数，结果不可见时为 None |
| `ballot` | PollBallotResponse / null | 否 | — |
| `ballot.org_name` | string | 否 | 默认：`""` |
| `ballot.ballot_title` | string | 否 | 默认：`""` |
| `ballot.subtitle` | string | 否 | 默认：`""` |
| `ballot.instructions` | string | 否 | 默认：`""` |
| `ballot.max_winners` | integer | 否 | 默认：`1` |
| `ballot.writein_slots` | integer | 否 | 默认：`0` |
| `ballot.columns_per_row` | integer | 否 | 默认：`12` |
| `ballot.candidates` | PollBallotCandidateResponse[] | 否 | — |
| `ballot.candidates[].id` | integer | 是 | — |
| `ballot.candidates[].sort` | integer | 否 | 默认：`0` |
| `ballot.candidates[].name` | string | 是 | — |
| `my_ballot` | PollBallotSubmissionResponse / null | 否 | — |
| `my_ballot.id` | integer | 是 | — |
| `my_ballot.student_no` | string | 否 | 默认：`""` |
| `my_ballot.student_name` | string | 否 | 默认：`""` |
| `my_ballot.ballot_date` | string | 否 | 默认：`""` |
| `my_ballot.submitted_at` | string (date-time) / null | 否 | — |
| `my_ballot.is_valid` | boolean | 否 | 默认：`true` |
| `my_ballot.invalid_reason` | string | 否 | 默认：`""` |
| `my_ballot.agree_count` | integer | 否 | 默认：`0` |
| `my_ballot.marks` | PollBallotMarkResponse[] | 否 | — |
| `my_ballot.marks[].candidate_id` | integer / null | 否 | — |
| `my_ballot.marks[].candidate_name` | string | 否 | 默认：`""` |
| `my_ballot.marks[].mark` | string | 否 | 默认：`"abstain"` |
| `my_ballot.marks[].writein_order` | integer / null | 否 | — |

[通用认证与错误处理](api)

---

## 暂停投票（发起人/管理员）

```http
POST /api/polls/{poll_id}/lock
```

**访问条件：** 需登录

暂停收票。**暂停不是结束**：解锁后照样能投

到点还没解开就照常自动结束 —— 这条不用在这儿写任何代码，poll_service.poll_status
里判断截止时间那一条排在锁定之前，算出来的自然就是「已结束」（见那个函数的说明）。

只认「进行中」这一种状态：没开始的本来就没在收票，已结束的更谈不上暂停。
**重复调用幂等**（同 close_poll）：已经暂停就不再改写 locked_at、也不再记日志，
否则连点几次会把「什么时候暂停的」一直往后推。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 分享页地址里的签名串（微信卡片用），前端拼 /share/vote/{token}；默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 不记名：界面上要标出来，记名反而不标；默认：`false` |
| `mode` | string | 否 | questionnaire / ballot；默认：`"questionnaire"` |
| `candidate_count` | integer | 否 | 默认：`0` |
| `status` | string | 是 | pending 未开始 / open 进行中 / locked 已暂停（临时停收票，解锁后还能投） / closed 已结束 |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `creator_no` | string | 否 | 默认：`""` |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `manager_nos` | string[] | 否 | — |
| `can_edit_managers` | boolean | 否 | 默认：`false` |
| `results_published_at` | string (date-time) / null | 否 | — |
| `results_pending` | boolean | 否 | 默认：`false` |
| `question_count` | integer | 否 | 默认：`0` |
| `scope_label` | string | 否 | 全班 / 班委 / 团员 / 定向 N 人；默认：`""` |
| `target_count` | integer | 否 | 应投人数，投票率的分母；默认：`0` |
| `voted_count` | integer | 否 | 已投人数；默认：`0` |
| `is_target` | boolean | 否 | 我在不在表决范围内；默认：`false` |
| `has_voted` | boolean | 否 | 我投没投；默认：`false` |
| `results_visible` | boolean | 否 | 我能不能看结果；默认：`false` |
| `can_manage` | boolean | 否 | 我是不是发起人或管理员，能不能结束/催票/删除；默认：`false` |
| `can_vote` | boolean | 否 | 我现在能不能投（进行中 + 我在范围内 + 我还没投过）；默认：`false` |
| `questions` | PollQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 是 | — |
| `questions[].title` | string | 是 | — |
| `questions[].qtype` | string | 否 | 默认：`"single"` |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].multiple` | boolean | 是 | — |
| `questions[].max_choices` | integer | 是 | — |
| `questions[].options` | string[] | 否 | 选项文案；确认题为空 |
| `questions[].my_choices` | integer[] | 否 | 我选中的下标；没投过是空数组 |
| `questions[].tallies` | integer[] / null | 否 | 每个选项的票数，下标与 options 对齐；结果不可见时为 None |
| `questions[].confirmed_count` | integer / null | 否 | 确认题：已确认人数，结果不可见时为 None |
| `ballot` | PollBallotResponse / null | 否 | — |
| `ballot.org_name` | string | 否 | 默认：`""` |
| `ballot.ballot_title` | string | 否 | 默认：`""` |
| `ballot.subtitle` | string | 否 | 默认：`""` |
| `ballot.instructions` | string | 否 | 默认：`""` |
| `ballot.max_winners` | integer | 否 | 默认：`1` |
| `ballot.writein_slots` | integer | 否 | 默认：`0` |
| `ballot.columns_per_row` | integer | 否 | 默认：`12` |
| `ballot.candidates` | PollBallotCandidateResponse[] | 否 | — |
| `ballot.candidates[].id` | integer | 是 | — |
| `ballot.candidates[].sort` | integer | 否 | 默认：`0` |
| `ballot.candidates[].name` | string | 是 | — |
| `my_ballot` | PollBallotSubmissionResponse / null | 否 | — |
| `my_ballot.id` | integer | 是 | — |
| `my_ballot.student_no` | string | 否 | 默认：`""` |
| `my_ballot.student_name` | string | 否 | 默认：`""` |
| `my_ballot.ballot_date` | string | 否 | 默认：`""` |
| `my_ballot.submitted_at` | string (date-time) / null | 否 | — |
| `my_ballot.is_valid` | boolean | 否 | 默认：`true` |
| `my_ballot.invalid_reason` | string | 否 | 默认：`""` |
| `my_ballot.agree_count` | integer | 否 | 默认：`0` |
| `my_ballot.marks` | PollBallotMarkResponse[] | 否 | — |
| `my_ballot.marks[].candidate_id` | integer / null | 否 | — |
| `my_ballot.marks[].candidate_name` | string | 否 | 默认：`""` |
| `my_ballot.marks[].mark` | string | 否 | 默认：`"abstain"` |
| `my_ballot.marks[].writein_order` | integer / null | 否 | — |

[通用认证与错误处理](api)

---

## 恢复投票（发起人/管理员）

```http
POST /api/polls/{poll_id}/unlock
```

**访问条件：** 需登录

恢复收票：把 locked_at 清回 NULL。**重复调用幂等**

**不判当前状态、无条件清空**：暂停期间到了截止时间的那种，状态早就自己变成
已结束了，locked_at 却还挂在一条已结束的投票上。这时要是按状态判，会回一句
「只有已暂停的投票才能恢复」—— 用户看到的却只是「票结束了，暂停的标记还留着」。
清掉没有任何副作用：已结束的投票本来就不再收票。

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `poll_id` | path | 是 | integer | — |

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`PollDetailResponse`。

| 字段路径 | 类型 | 必需 | 说明 / 约束 |
| --- | --- | --- | --- |
| `id` | integer | 是 | — |
| `share_token` | string | 否 | 分享页地址里的签名串（微信卡片用），前端拼 /share/vote/{token}；默认：`""` |
| `title` | string | 是 | — |
| `description` | string | 否 | 默认：`""` |
| `anonymous` | boolean | 否 | 不记名：界面上要标出来，记名反而不标；默认：`false` |
| `mode` | string | 否 | questionnaire / ballot；默认：`"questionnaire"` |
| `candidate_count` | integer | 否 | 默认：`0` |
| `status` | string | 是 | pending 未开始 / open 进行中 / locked 已暂停（临时停收票，解锁后还能投） / closed 已结束 |
| `start_at` | string (date-time) | 是 | — |
| `end_at` | string (date-time) | 是 | — |
| `closed_at` | string (date-time) / null | 否 | — |
| `creator_no` | string | 否 | 默认：`""` |
| `creator_name` | string | 否 | 默认：`""` |
| `created_at` | string (date-time) / null | 否 | — |
| `notify_on_start` | boolean | 否 | 默认：`true` |
| `start_notified_at` | string (date-time) / null | 否 | — |
| `manager_nos` | string[] | 否 | — |
| `can_edit_managers` | boolean | 否 | 默认：`false` |
| `results_published_at` | string (date-time) / null | 否 | — |
| `results_pending` | boolean | 否 | 默认：`false` |
| `question_count` | integer | 否 | 默认：`0` |
| `scope_label` | string | 否 | 全班 / 班委 / 团员 / 定向 N 人；默认：`""` |
| `target_count` | integer | 否 | 应投人数，投票率的分母；默认：`0` |
| `voted_count` | integer | 否 | 已投人数；默认：`0` |
| `is_target` | boolean | 否 | 我在不在表决范围内；默认：`false` |
| `has_voted` | boolean | 否 | 我投没投；默认：`false` |
| `results_visible` | boolean | 否 | 我能不能看结果；默认：`false` |
| `can_manage` | boolean | 否 | 我是不是发起人或管理员，能不能结束/催票/删除；默认：`false` |
| `can_vote` | boolean | 否 | 我现在能不能投（进行中 + 我在范围内 + 我还没投过）；默认：`false` |
| `questions` | PollQuestionResponse[] | 否 | — |
| `questions[].id` | integer | 是 | — |
| `questions[].sort` | integer | 是 | — |
| `questions[].title` | string | 是 | — |
| `questions[].qtype` | string | 否 | 默认：`"single"` |
| `questions[].required` | boolean | 否 | 默认：`true` |
| `questions[].multiple` | boolean | 是 | — |
| `questions[].max_choices` | integer | 是 | — |
| `questions[].options` | string[] | 否 | 选项文案；确认题为空 |
| `questions[].my_choices` | integer[] | 否 | 我选中的下标；没投过是空数组 |
| `questions[].tallies` | integer[] / null | 否 | 每个选项的票数，下标与 options 对齐；结果不可见时为 None |
| `questions[].confirmed_count` | integer / null | 否 | 确认题：已确认人数，结果不可见时为 None |
| `ballot` | PollBallotResponse / null | 否 | — |
| `ballot.org_name` | string | 否 | 默认：`""` |
| `ballot.ballot_title` | string | 否 | 默认：`""` |
| `ballot.subtitle` | string | 否 | 默认：`""` |
| `ballot.instructions` | string | 否 | 默认：`""` |
| `ballot.max_winners` | integer | 否 | 默认：`1` |
| `ballot.writein_slots` | integer | 否 | 默认：`0` |
| `ballot.columns_per_row` | integer | 否 | 默认：`12` |
| `ballot.candidates` | PollBallotCandidateResponse[] | 否 | — |
| `ballot.candidates[].id` | integer | 是 | — |
| `ballot.candidates[].sort` | integer | 否 | 默认：`0` |
| `ballot.candidates[].name` | string | 是 | — |
| `my_ballot` | PollBallotSubmissionResponse / null | 否 | — |
| `my_ballot.id` | integer | 是 | — |
| `my_ballot.student_no` | string | 否 | 默认：`""` |
| `my_ballot.student_name` | string | 否 | 默认：`""` |
| `my_ballot.ballot_date` | string | 否 | 默认：`""` |
| `my_ballot.submitted_at` | string (date-time) / null | 否 | — |
| `my_ballot.is_valid` | boolean | 否 | 默认：`true` |
| `my_ballot.invalid_reason` | string | 否 | 默认：`""` |
| `my_ballot.agree_count` | integer | 否 | 默认：`0` |
| `my_ballot.marks` | PollBallotMarkResponse[] | 否 | — |
| `my_ballot.marks[].candidate_id` | integer / null | 否 | — |
| `my_ballot.marks[].candidate_name` | string | 否 | 默认：`""` |
| `my_ballot.marks[].mark` | string | 否 | 默认：`"abstain"` |
| `my_ballot.marks[].writein_order` | integer / null | 否 | — |

[通用认证与错误处理](api)
