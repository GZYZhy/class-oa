import request, { progressHandler } from '@/utils/request'

/** 我的请假记录 */
export function getMyLeaves() {
  return request({ url: '/leaves/my', method: 'get' })
}

/** 提交请假申请（form-data，带文件）
 *
 * onProgress：(loaded, total) => void，上传进度（证明材料多是拍照，可能有几 MB）
 */
export function submitLeave(formData, onProgress) {
  return request({
    url: '/leaves',
    method: 'post',
    data: formData,
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: progressHandler(onProgress)
  })
}

/** 修改自己的请假申请（待受理、待补正时；表单整套覆盖，改完回到受理流程）
 *
 * 不传 proof 就是「证明材料不动」；onProgress 同 submitLeave（重传证明时看得到进度）
 */
export function updateLeave(id, formData, onProgress) {
  return request({
    url: `/leaves/${id}`,
    method: 'put',
    data: formData,
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: progressHandler(onProgress)
  })
}

/** 撤销自己的请假申请（只有待受理时能撤，记录和证明材料一起删掉） */
export function deleteLeave(id) {
  return request({ url: `/leaves/${id}`, method: 'delete' })
}

/** 下载我的请假证明 */
export function getMyLeaveProof(id) {
  return request({
    url: `/leaves/${id}/proof`,
    method: 'get',
    // download=1 让后端把这条访问记成「下载」；不带就是「查看」
    params: { download: 1 },
    responseType: 'blob'
  })
}

/**
 * 管理员：请假申请列表
 * @param {{status?: string, keyword?: string, start?: string, end?: string}} [params]
 *   keyword 匹配提交人姓名/学号；start/end 是提交日期（YYYY-MM-DD，含首尾）
 */
export function getLeaveList(params) {
  return request({ url: '/leaves', method: 'get', params: params || {} })
}

/** 下载请假审批表 PDF（申请人本人和管理员都能下，下到的是一样的）
 *
 * onProgress：(loaded, total) => void，下载进度（PDF 里嵌着签字图，可能不小）
 */
export function downloadLeavePdf(id, onProgress) {
  return request({
    url: `/leaves/${id}/pdf`,
    method: 'get',
    // download=1：访问日志记成「下载」而不是「查看」
    params: { download: 1 },
    responseType: 'blob',
    onDownloadProgress: progressHandler(onProgress)
  })
}

/** 管理员：能当班导师签字人的账号（管理员、且签字图在盘上） */
export function getAdvisorSigners() {
  return request({ url: '/leaves/advisor-signers', method: 'get' })
}

/** 管理员：补录请假证明（已批准的单子也能补，旧证明会被替换）
 *
 * onProgress：(loaded, total) => void
 */
export function uploadLeaveProof(id, file, onProgress) {
  const form = new FormData()
  form.append('proof', file)
  return request({
    url: `/leaves/${id}/proof`,
    method: 'post',
    data: form,
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: progressHandler(onProgress)
  })
}

/** 管理员：下载请假证明文件 */
export function downloadLeaveProof(id) {
  return request({
    url: `/leaves/${id}/proof/admin`,
    method: 'get',
    params: { download: 1 },
    responseType: 'blob'
  })
}

/** 管理员：受理（看过材料了，可以进入审批）。已受理的重复调用无副作用 */
export function acceptLeave(id) {
  return request({ url: `/leaves/${id}/accept`, method: 'post' })
}

/** 管理员：撤回受理（受理点错了的回头路） */
export function unacceptLeave(id) {
  return request({ url: `/leaves/${id}/unaccept`, method: 'post' })
}

/** 管理员：退回补正（材料不对，打回让申请人补齐；理由必填，会通知申请人） */
export function correctLeave(id, reason) {
  return request({ url: `/leaves/${id}/correcting`, method: 'post', data: { reason } })
}

/** 管理员：通过（可顺带填班导师意见、选谁的签字；两者都选填） */
export function approveLeave(id, payload) {
  return request({ url: `/leaves/${id}/approve`, method: 'post', data: payload })
}

/** 管理员：撤销已通过（状态变已撤销，不能再编辑、不再提供审批表；撤销不可恢复） */
export function revokeLeave(id) {
  return request({ url: `/leaves/${id}/revoke`, method: 'post' })
}

/** 管理员：整批撤销已通过的代理请假（审核页一行就是一批） */
export function revokeLeaveBatch(batchNo) {
  return request({ url: `/leaves/batches/${batchNo}/revoke`, method: 'post' })
}

/** 管理员：补签字（批准时选了「暂不签字」之后） */
export function advisorSign(id, payload) {
  return request({ url: `/leaves/${id}/advisor-sign`, method: 'post', data: payload })
}

/** 管理员：驳回 */
export function rejectLeave(id, reason) {
  return request({ url: `/leaves/${id}/reject`, method: 'post', data: { reason } })
}

/** 管理员：补学院意见 / 辅导员签字（批准时没填之后） */
export function collegeSign(id, payload) {
  return request({ url: `/leaves/${id}/college-sign`, method: 'post', data: payload })
}

/**
 * 审核页的请假批次（一批一行）
 *
 * 单人申请也各占一行（count=1）。参数与 /leaves 同口径。
 */
export function getLeaveBatches(params) {
  return request({ url: '/leaves/batches', method: 'get', params })
}

/**
 * 代理请假：班委一次替多名同学提，共享时间/事由/证明材料
 *
 * @param {FormData} formData student_nos 是学号 JSON 数组字符串
 */
export function submitProxyBatch(formData, onProgress) {
  return request({
    url: '/leaves/proxy-batch',
    method: 'post',
    data: formData,
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: progressHandler(onProgress)
  })
}

/** 整批受理 */
export function acceptLeaveBatch(batchNo) {
  return request({ url: `/leaves/batches/${batchNo}/accept`, method: 'post' })
}

/** 整批通过（班导师意见/签字对每个人生效） */
export function approveLeaveBatch(batchNo, payload) {
  return request({ url: `/leaves/batches/${batchNo}/approve`, method: 'post', data: payload || {} })
}

/** 整批驳回 */
export function rejectLeaveBatch(batchNo, reason) {
  return request({ url: `/leaves/batches/${batchNo}/reject`, method: 'post', data: { reason } })
}

/** 整批审批表打成一个 zip */
export function downloadLeaveBatchZip(batchNo, onProgress) {
  return request({
    url: `/leaves/batches/${batchNo}/pdf/zip`,
    method: 'get',
    responseType: 'blob',
    onDownloadProgress: progressHandler(onProgress)
  })
}
