import { appendCertificateMaterials } from '@/utils/scanOriginal'
import request, { progressHandler } from '@/utils/request'

/** 两类文书共用请求逻辑，接口前缀决定独立办件。 */
export function createDocumentApi(prefix = '/certificates') {
  const send = (options) => request({ ...options, url: options.url.replace(/^\/certificates/, prefix) })
  /**
   * 我的证明申请列表
   */
  function getMyCertificates() {
    return send({
      url: '/certificates/my',
      method: 'get'
    })
  }

  /**
   * 提交证明开具申请（multipart form）
   * @param {Object} data - { title, recipient, content, extra_request, files: File[] }
   * @param {Function} [onProgress] - 上传进度回调
   */
  function submitCertificate(data, onProgress) {
    const formData = new FormData()
    formData.append('title', data.title)
    formData.append('recipient', data.recipient || '')
    formData.append('content', data.content || '')
    formData.append('extra_request', data.extra_request || '')
    formData.append('confirmed', 'true')
    if (data.files) {
      appendCertificateMaterials(formData, data.files)
    }
    return send({
      url: '/certificates',
      method: 'post',
      data: formData,
      headers: { 'Content-Type': 'multipart/form-data' },
      onUploadProgress: progressHandler(onProgress)
    })
  }

  /**
   * 修改自己的证明申请（待受理、待补正时）
   * @param {number} id
   * @param {Object} data - { title, recipient, content, extra_request, files }
   *   files 不传 = 原来那批附件不动；传了就整批换掉
   * @param {Function} [onProgress] - 上传进度回调（重传附件时看得到进度）
   */
  function updateCertificate(id, data, onProgress) {
    const formData = new FormData()
    formData.append('title', data.title)
    formData.append('recipient', data.recipient || '')
    formData.append('content', data.content || '')
    formData.append('extra_request', data.extra_request || '')
    if (data.files && data.files.length) {
      appendCertificateMaterials(formData, data.files)
    }
    return send({
      url: `/certificates/${id}`,
      method: 'put',
      data: formData,
      headers: { 'Content-Type': 'multipart/form-data' },
      onUploadProgress: progressHandler(onProgress)
    })
  }

  /** 撤销自己的证明申请（只有待受理时能撤，记录和附件一起删掉） */
  function deleteCertificate(id) {
    return send({ url: `/certificates/${id}`, method: 'delete' })
  }

  /**
   * 证明申请列表（班委及以上）
   * @param {{status?: string, keyword?: string, start?: string, end?: string}} [params]
   *   keyword 匹配提交人姓名/学号；start/end 是提交日期（YYYY-MM-DD，含首尾）
   */
  function getCertificateList(params) {
    return send({ url: '/certificates', method: 'get', params: params || {} })
  }

  /**
   * 受理（管理员）：看过材料了，可以进入审批。已受理的重复调用无副作用
   */
  function acceptCertificate(id) {
    return send({ url: `/certificates/${id}/accept`, method: 'post' })
  }

  /**
   * 撤回受理（管理员）：受理点错了的回头路
   */
  function unacceptCertificate(id) {
    return send({ url: `/certificates/${id}/unaccept`, method: 'post' })
  }

  /**
   * 退回补正（管理员）：材料不对，打回让申请人补齐（理由必填，会通知申请人）
   */
  function correctCertificate(id, reason) {
    return send({ url: `/certificates/${id}/correcting`, method: 'post', data: { reason } })
  }

  /**
   * 通过申请（管理员）
   */
  function approveCertificate(id) {
    return send({
      url: `/certificates/${id}/approve`,
      method: 'post'
    })
  }

  /**
   * 驳回申请（管理员）
   */
  function rejectCertificate(id, reason) {
    return send({
      url: `/certificates/${id}/reject`,
      method: 'post',
      data: { reason }
    })
  }

  /**
   * 撤销已通过（管理员）：状态变已撤销，不能再编辑、不再提供成品；撤销不可恢复
   */
  function revokeCertificate(id) {
    return send({ url: `/certificates/${id}/revoke`, method: 'post' })
  }

  /**
   * 上传成品证明（管理员，追加到已有成品里，最多 5 份）
   * @param {number} id
   * @param {File[]} files PDF / 压缩包
   * @param {Function} [onProgress]
   */
  function uploadCertificateResults(id, files, onProgress) {
    const formData = new FormData()
    ;(files || []).forEach((f) => formData.append('files', f))
    return send({
      url: `/certificates/${id}/results`,
      method: 'post',
      data: formData,
      headers: { 'Content-Type': 'multipart/form-data' },
      onUploadProgress: progressHandler(onProgress)
    })
  }

  /** 删掉一份成品（管理员）：传错了能撤 */
  function deleteCertificateResult(id, index) {
    return send({ url: `/certificates/${id}/result/${index}`, method: 'delete' })
  }

  /**
   * 补录依据/范本附件（管理员）
   * @param {number} id
   * @param {File[]} files
   * @param {Function} [onProgress]
   */
  function uploadCertificateAttachment(id, files, onProgress) {
    const formData = new FormData()
    ;(files || []).forEach((f) => formData.append('files', f))
    return send({
      url: `/certificates/${id}/attachments`,
      method: 'post',
      data: formData,
      headers: { 'Content-Type': 'multipart/form-data' },
      onUploadProgress: progressHandler(onProgress)
    })
  }

  /**
   * 下载附件
   * @param {number} id - 申请 ID
   * @param {number} index - 附件下标
   * @param {boolean} [admin=false] - 是否走班委及以上路径
   */
  function downloadCertificateAttachment(id, index, admin = false) {
    const url = admin
      ? `/certificates/${id}/attachment/${index}/admin`
      : `/certificates/${id}/attachment/${index}`
    return send({
      url,
      method: 'get',
      // download=1 让后端把这条访问记成「下载」；不带就是「查看」
      params: { download: 1 },
      responseType: 'blob'
    })
  }

  /**
   * 打包下载申请的全部依据/范本（管理员）
   * @param {number} id
   * @param {Function} [onProgress] - 下载进度回调
   */
  function downloadCertificateAttachmentsZip(id, onProgress) {
    return send({
      url: `/certificates/${id}/attachments/zip`,
      method: 'get',
      responseType: 'blob',
      onDownloadProgress: progressHandler(onProgress)
    })
  }

  /**
   * 下载一份成品证明（本人或管理员）
   *
   * 裸 PDF 由后端盖隐写水印；成品是压缩包的原样下发。
   *
   * @param {number} id
   * @param {number} [index=0] 第几份，从 0 起
   * @param {Function} [onProgress] - 下载进度回调
   */
  function downloadCertificateResult(id, index = 0, onProgress) {
    return send({
      url: `/certificates/${id}/result/${index}`,
      method: 'get',
      // download=1：访问日志记成「下载」而不是「查看」
      params: { download: 1 },
      responseType: 'blob',
      onDownloadProgress: progressHandler(onProgress)
    })
  }

  /**
   * 打包下载全部成品（本人或管理员）
   *
   * 包里的 PDF 逐份盖水印，所以拿到的 zip 和逐份下的内容口径一致。
   */
  function downloadCertificateResultsZip(id, onProgress) {
    return send({
      url: `/certificates/${id}/results/zip`,
      method: 'get',
      responseType: 'blob',
      onDownloadProgress: progressHandler(onProgress)
    })
  }

  return { getMyCertificates, submitCertificate, updateCertificate, deleteCertificate, getCertificateList, acceptCertificate, unacceptCertificate, correctCertificate, approveCertificate, rejectCertificate, revokeCertificate, uploadCertificateResults, deleteCertificateResult, uploadCertificateAttachment, downloadCertificateAttachment, downloadCertificateAttachmentsZip, downloadCertificateResult, downloadCertificateResultsZip }
}

export const {
  getMyCertificates,
  submitCertificate,
  updateCertificate,
  deleteCertificate,
  getCertificateList,
  acceptCertificate,
  unacceptCertificate,
  correctCertificate,
  approveCertificate,
  rejectCertificate,
  revokeCertificate,
  uploadCertificateResults,
  deleteCertificateResult,
  uploadCertificateAttachment,
  downloadCertificateAttachment,
  downloadCertificateAttachmentsZip,
  downloadCertificateResult,
  downloadCertificateResultsZip
} = createDocumentApi()
