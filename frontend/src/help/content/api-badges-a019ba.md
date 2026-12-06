# API · 未读红点

[返回 API 总览](api) · 1 个接口。访问条件来自依赖声明，额外数据范围和状态限制见接口说明。

## 菜单红点计数

```http
GET /api/badges
```

**访问条件：** 需登录

返回 {"notice_unread": 通知未读数, "inbox_unread": 站内信未读数,
"review_tabs": 各分类待办数, "review_pending": 待办合计}

notice_unread 和 inbox_unread 是两回事，不合并：前者数的是「通知公告里有几篇
没看」，点进去是文章列表；后者数的是「收件箱里几条没看」，点进去是消息流水。
同一条通知在这两处各算一次是有意的 —— 一个页面一个口径。

review_tabs 的键就是审核页的 tab 名，审核页每个 tab 上各显示自己那个数字。

leave / evpass / export / certificate / signphoto **只给管理员算**：这几类只有管理员能批
（leaves.py、ev_passes.py、exports.py、certificates.py、sign_photos.py 的
approve/reject 都是 admin_required），给班委也算上的话，
红点数字虚高、点进去却批不了。

三个办件（leave / evpass / certificate）数的是 **ADMIN_TODO**（待受理 + 已受理），
不是单单一档 pending：办件多了「受理」这一步，受理后状态就变成 accepted 了，
只数 pending 的话管理员一受理，红点当场减一、而这件事其实还等着他批。
这个口径和审核页「待处理」那一档（列表接口的 status=open）、
以及「删学生时的未办结拦截」同源，见 services/review_flow.py。

review_pending 是 review_tabs 的和，不再单独算一遍 —— 菜单上的数字和
点进去各 tab 的数字同源，不会出现「菜单显示 3、每个 tab 都是 0」这种对不上的情况。

这些计数直接 COUNT 出数，不走各家的列表接口 —— 那些列表都没有分页、
一次返回全部行，为了拿一个数字拉全表不划算。

### 响应

**200 · 成功**

媒体类型：`application/json`；模型：`未声明`。

此响应未声明字段模型，请结合接口说明与实际响应使用；不能据此认定为空响应。

[通用认证与错误处理](api)

---
