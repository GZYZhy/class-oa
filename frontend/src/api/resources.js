/**
 * 资料下载：清单与分享外链
 *
 * 清单接口一直是 Downloads.vue 里直接用 request 调的（返回格式从 v1 起没变），
 * 这里放分享外链相关调用：登录后创建/查看/撤回自己的外链，以及公开的落地页读取。
 */
import request from '@/utils/request'

/**
 * 给一份资料创建外链
 *
 * @param {number} resourceId 资料 ID
 * @param {number} days 有效期天数：1 / 7 / 30，0 表示永久
 */
export function createResourceShare(resourceId, days) {
  return request({
    url: `/resources/${resourceId}/share`,
    method: 'post',
    data: { days }
  })
}

/**
 * 当前账号创建的资料外链（需登录）
 *
 * @param {number|null} resourceId 传了只看这份资料的外链，不传看全部
 */
export function listMyResourceShares(resourceId = null) {
  return request({
    url: '/resources/shares/mine',
    method: 'get',
    params: resourceId ? { resource_id: resourceId } : {}
  })
}

/** 撤回自己创建的外链（需登录，只能撤自己的） */
export function revokeMyResourceShare(linkId) {
  return request({
    url: `/resources/shares/${linkId}/revoke`,
    method: 'post'
  })
}

/**
 * 外链落地页的数据（免登录）
 *
 * token 不存在时后端回 404；过期 / 已吊销时回 200 且 valid=false，
 * reason 说明是 expired 还是 revoked。
 */
export function getResourceShareInfo(token) {
  return request({
    url: `/resources/share/${encodeURIComponent(token)}/info`,
    method: 'get'
  })
}
