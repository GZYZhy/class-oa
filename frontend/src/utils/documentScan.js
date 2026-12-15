import { shallowRef } from 'vue'

export const scanRequest = shallowRef(null)
export const scanPreparation = shallowRef(null)
const queue = []
let preparing = null
let worker
let sequence = 0
let command = 0
let available = true
let pendingReject

export function requestDocumentScan(file, options) {
  if (!available || !globalThis.Worker || !globalThis.WebAssembly || !globalThis.crypto?.subtle ||
      !globalThis.OffscreenCanvas) return Promise.resolve(file)
  return new Promise(resolve => {
    queue.push({ id: ++sequence, file, options, resolve, settled: false })
    next()
  })
}

function releasePreview(job) {
  if (job?.previewUrl) URL.revokeObjectURL(job.previewUrl)
}

/**
 * 结束一个任务并交回结果：处理后的 File、原图 job.file，或 null 表示用户取消了选图。
 * 三者只会有一次；准备完成不是最终提交，仍可选择原图或取消。
 */
function finish(job, result) {
  if (!job || job.settled) return false
  job.settled = true
  if (preparing === job) preparing = null
  if (scanPreparation.value?.id === job.id) scanPreparation.value = null
  if (scanRequest.value === job) scanRequest.value = null
  releasePreview(job)
  job.resolve(result)
  queueMicrotask(next)
  return true
}

async function next() {
  if (preparing || scanRequest.value || !queue.length) return
  const job = queue.shift()
  if (!available) { finish(job, job.file); return }
  preparing = job
  scanPreparation.value = { id: job.id, stage: 'initializing', loaded: 0, total: 0 }
  try {
    const prepared = await callWorker('prepare', job.file, { crop: job.options.crop, jobId: job.id }, event => {
      if (job.settled || preparing !== job) return
      scanPreparation.value = { id: job.id, ...event }
      job.options.onProgress?.(event.loaded || 0, event.total || 0)
    })
    if (job.settled || preparing !== job) return
    job.previewUrl = URL.createObjectURL(prepared.preview)
    const image = new Image()
    image.src = job.previewUrl
    await image.decode()
    if (job.settled || preparing !== job) { releasePreview(job); return }
    Object.assign(job, { width: prepared.width, height: prepared.height, corners: prepared.corners })
    // 交接过程中不 await；用户选原图后，迟到的准备结果不能重新打开弹窗。
    preparing = null
    scanPreparation.value = null
    scanRequest.value = job
  } catch (error) {
    if (job.settled) return
    if (error.code === 'UNAVAILABLE') available = false
    stopScanWorker()
    finish(job, job.file) // 下载、初始化或定位失败，与普通上传完全相同，不要求用户再确认。
  }
}

export function finishDocumentScan(result = null, id) {
  const current = scanRequest.value
  if (current?.id === id) finish(current, result)
}

export function uploadOriginal(id) {
  // 准备到编辑的交接可能恰好发生在点击这一刻，两种状态都按同一个 job id 处理。
  const current = preparing?.id === id ? preparing : scanRequest.value?.id === id ? scanRequest.value : null
  if (finish(current, current?.file)) stopScanWorker()
}

/**
 * 关掉处理弹窗的叉（或 Esc）：取消这次选图，交回 null 而不是原图。
 * 原图传回上传列表会把「不想要了」变成「就用这张」，所以取消必须和「使用原图」分开。
 */
export function cancelDocumentScan(id) {
  const current = preparing?.id === id ? preparing : scanRequest.value?.id === id ? scanRequest.value : null
  if (finish(current, null)) stopScanWorker()
}

export function cancelDocumentScans() {
  stopScanWorker()
  for (const item of queue.splice(0)) finish(item, item.file)
  finish(preparing, preparing?.file)
  finish(scanRequest.value, scanRequest.value?.file)
}

export function disableDocumentScanning() {
  available = false
  cancelDocumentScans()
}

export function stopScanWorker(message = '已取消扫描处理') {
  worker?.terminate()
  worker = null
  pendingReject?.(new Error(message))
  pendingReject = null
}

export function processDocument(file, options, onProgress) {
  return callWorker('scan', file, options, onProgress)
}

export function rotateDocument(jobId, clockwise, corners) {
  return callWorker('rotate', null, { jobId, clockwise, corners })
}

export function exportRotatedDocument(jobId) {
  return callWorker('export', null, { jobId })
}

function callWorker(action, file, options, onProgress) {
  worker ||= new Worker(new URL('../workers/documentScan.js', import.meta.url), { type: 'module' })
  const instance = worker
  const requestId = ++command
  return new Promise((resolve, reject) => {
    let timeout
    pendingReject = error => { clearTimeout(timeout); reject(error) }
    const clear = () => {
      clearTimeout(timeout)
      pendingReject = null
      instance.onmessage = null
      instance.onerror = null
    }
    const keepAlive = () => {
      clearTimeout(timeout)
      timeout = setTimeout(() => stopScanWorker('扫描准备超时'), 90000)
    }
    keepAlive()
    instance.onmessage = ({ data }) => {
      if (worker !== instance || data.requestId !== requestId) return
      if (data.type === 'progress') { keepAlive(); onProgress?.(data) }
      else if (data.type === 'result') { clear(); resolve(data) }
      else if (data.type === 'error') {
        clear()
        const error = new Error(data.message)
        error.code = data.code
        reject(error)
      }
    }
    instance.onerror = () => {
      if (worker !== instance) return
      clear(); instance.terminate()
      if (worker === instance) worker = null
      const error = new Error('此浏览器无法运行扫描引擎')
      error.code = 'UNAVAILABLE'
      reject(error)
    }
    instance.postMessage({ action, requestId, file, options })
  })
}
