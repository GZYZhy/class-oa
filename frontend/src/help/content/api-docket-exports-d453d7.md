# API · 办件记录导出

[返回 API 总览](api) · 1 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 管理员导出办件记录 Excel，可打包申请材料与已上传成品

```http
GET /api/docket-exports/{kind}
```

**访问条件：** 管理员

### 路径与查询参数

| 名称 | 位置 | 必填 | 类型 | 说明 / 约束 |
| --- | --- | --- | --- | --- |
| `kind` | path | 是 | string | 可选：`change`、`leave`、`evpass`、`certificate`、`submission`、`signphoto`、`archive`、`export`、`feedback` |
| `scope` | query | 否 | string | all 全部；current 当前列表筛选的所有分页；range 指定提交时间；可选：`all`、`current`、`range`；默认：`"current"` |
| `attachments` | query | 否 | boolean | 是否连同申请材料和已上传成品打包；没有可用附件时返回 Excel；默认：`false` |
| `status` | query | 否 | string / null | current 范围使用的页面状态筛选 |
| `keyword` | query | 否 | string / null | current 范围使用的页面关键词 |
| `start` | query | 否 | string (date) / null | current 范围使用的提交起始日（含当天） |
| `end` | query | 否 | string (date) / null | current 范围使用的提交结束日（含当天） |
| `since` | query | 否 | string (date-time) / null | range 范围的提交起始时间，含边界，站点本地时间 |
| `until` | query | 否 | string (date-time) / null | range 范围的提交结束时间，含边界，站点本地时间 |

### 响应

**200 · Excel 文件；勾选附件且有可用文件时为 ZIP。Content-Length 提供真实下载大小。**

媒体类型：`application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`；模型：`string (binary)`。

媒体类型：`application/zip`；模型：`string (binary)`。

[通用认证与错误处理](api)
