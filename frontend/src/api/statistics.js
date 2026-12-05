import request from '@/utils/request'

/**
 * 办件与考勤的汇总（班委及以上）
 *
 * 只回聚合数字，不列名单 —— 要看名单去各办件自己的列表页。
 *
 * @param {number} [months=6] 看最近几个月（含当月）
 * @returns {Promise<{months: string[], requests: object[], attendance: object[]}>}
 */
export function getWorkloadStatistics(months = 6) {
  return request({ url: '/statistics/workload', method: 'get', params: { months } })
}
