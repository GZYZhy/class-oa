import request from '@/utils/request'

// 「账户设置」里通知渠道的接口：自定义 webhook、电子邮件、PushPlus、Server酱。
// Bark 和浏览器推送在 api/bark.js、api/webpush.js 里，各渠道各管各的开关。

/** 读取我的自定义 webhook 设置（开关、地址、body 模板，以及默认模板供占位提示用） */
export function getWebhookSetting() {
  return request({ url: '/auth/webhook', method: 'get' })
}

/**
 * 保存 webhook 设置；enabled 决定发不发，url 决定发到哪（url 为空时后端会归一成关闭）。
 * headers 是 JSON 对象字符串（自定义请求头），留空表示不带额外头
 */
export function saveWebhookSetting(url, template, enabled, headers = '', autoRead = false) {
  return request({ url: '/auth/webhook', method: 'put', data: { url, template, enabled, headers, auto_read: autoRead } })
}

/**
 * 往我配置的地址发一条测试通知
 *
 * 放宽到 30 秒：后端要先解析域名、再等对方的 HTTP 响应，慢的时候几秒到十几秒
 * （总预算 20 秒），照默认的 15 秒算用户会看到「网络错误」而不是真实结果。
 * 理由和 api/webpush.js 的测试端点一样。
 */
export function testWebhook() {
  return request({ url: '/auth/webhook/test', method: 'post', timeout: 30000 })
}

/** 读取我的邮件通知设置（含学生档案里可用的邮箱，供占位提示用） */
export function getEmailNotifySetting() {
  return request({ url: '/auth/email-notify', method: 'get' })
}

/** 保存邮件通知设置；email 传空串表示用学生档案里的邮箱 */
export function saveEmailNotifySetting(email, enabled) {
  return request({ url: '/auth/email-notify', method: 'put', data: { email, enabled } })
}

/** 给我自己发一封测试邮件（后端只发当前账号自己的地址，不接受传入地址） */
export function testEmailNotify() {
  return request({ url: '/auth/email-notify/test', method: 'post', timeout: 30000 })
}

/** 读取我的 PushPlus 设置 */
export function getPushPlusSetting() {
  return request({ url: '/auth/pushplus', method: 'get' })
}

/** 保存 PushPlus Token 与推送成功即已读开关；传空串表示解除绑定 */
export function savePushPlusSetting(token, autoRead = false) {
  return request({ url: '/auth/pushplus', method: 'put', data: { token, auto_read: autoRead } })
}

/** 发一条 PushPlus 测试推送 */
export function testPushPlus() {
  return request({ url: '/auth/pushplus/test', method: 'post', timeout: 30000 })
}

/** 读取我的 Server酱（Turbo）设置 */
export function getServerChanSetting() {
  return request({ url: '/auth/serverchan', method: 'get' })
}

/** 保存 Server酱 SendKey 与推送成功即已读开关；传空串表示解除绑定 */
export function saveServerChanSetting(token, autoRead = false) {
  return request({ url: '/auth/serverchan', method: 'put', data: { token, auto_read: autoRead } })
}

/** 发一条 Server酱（Turbo）测试推送 */
export function testServerChan() {
  return request({ url: '/auth/serverchan/test', method: 'post', timeout: 30000 })
}
