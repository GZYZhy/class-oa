import { createScanner, toImageData, imageDataToBlob, warpAndTrim, enhance } from '@aiif/docscan'
import * as ort from 'onnxruntime-web/wasm'
import { fetchCdnAsset } from '../utils/cdn'
import { SCAN_ASSETS } from '../generated/scanAssets'

let scanner
let cv
let modelData
let preparedImage
let preparedId

function rotateImage(image, clockwise) {
  const output = new Uint8ClampedArray(image.data.length)
  for (let y = 0; y < image.height; y++) for (let x = 0; x < image.width; x++) {
    const nx = clockwise ? image.height - 1 - y : y
    const ny = clockwise ? x : image.width - 1 - x
    const from = (y * image.width + x) * 4, to = (ny * image.height + nx) * 4
    output[to] = image.data[from]; output[to + 1] = image.data[from + 1]
    output[to + 2] = image.data[from + 2]; output[to + 3] = image.data[from + 3]
  }
  return new ImageData(output, image.height, image.width)
}

function validateCorners(corners, image) {
  if (!corners || corners.length !== 4 || corners.some(p => !Number.isFinite(p.x) || !Number.isFinite(p.y))) {
    throw new Error('无法定位纸张')
  }
  const points = corners.map(p => ({ x: Math.max(0, Math.min(image.width, p.x)), y: Math.max(0, Math.min(image.height, p.y)) }))
  if (points.some((p, i) => {
    const q = points[(i + 1) % 4], r = points[(i + 2) % 4]
    return (q.x - p.x) * (r.y - q.y) - (q.y - p.y) * (r.x - q.x) <= 0
  })) throw new Error('四角不能交叉或重合')
  return points
}

self.onmessage = async ({ data: { action = 'scan', requestId, file, options } }) => {
  const send = data => postMessage({ ...data, requestId })
  const progress = stage => send({ type: 'progress', stage })
  // explicit：用户真的在传图，算显式下载 —— 持有共享锁，后台预加载会让路；
  // 若预加载正在下同一个文件，这里会等同一把资源锁并复用它的进度，不重复下载
  const asset = name => fetchCdnAsset(SCAN_ASSETS[name], {
    explicit: true,
    onProgress: (loaded, total) => send({ type: 'progress', stage: name, loaded, total })
  })
  let phase = 'resources'
  try {
    if (action === 'rotate' || action === 'export') {
      phase = 'processing'
      if (!preparedImage || preparedId !== options.jobId) throw new Error('扫描已取消')
      if (action === 'export') {
        const image = await toImageData(preparedImage, { maxSide: 2000 })
        send({ type: 'result', blob: await imageDataToBlob(image, 'image/jpeg', 0.9) })
        return
      }
      preparedImage = rotateImage(preparedImage, options.clockwise)
      const transformed = options.corners.map(p => options.clockwise ? { x: 1 - p.y, y: p.x } : { x: p.y, y: 1 - p.x })
      const order = options.clockwise ? [3, 0, 1, 2] : [1, 2, 3, 0]
      send({ type: 'result', preview: await imageDataToBlob(preparedImage, 'image/jpeg', 0.92),
        width: preparedImage.width, height: preparedImage.height, corners: order.map(i => transformed[i]) })
      return
    }
    // 仅矫正：只按四角做透视裁边，不做白化/去阴影/二值化等色彩处理。
    // 走 warpAndTrim 的纯 JS 通道，连 OpenCV 和识别模型都不用加载，比增强模式快得多
    if (action === 'scan' && options.mode === 'rectify') {
      phase = 'image'
      progress('processing')
      const image = options.jobId && preparedId === options.jobId
        ? preparedImage : await toImageData(file, { maxSide: 2200 })
      phase = 'corners'
      const corners = validateCorners(
        options.corners.map(p => ({ x: p.x * image.width, y: p.y * image.height })), image
      )
      phase = 'processing'
      const flat = options.fullPage ? await toImageData(image, { maxSide: 2000 })
        : warpAndTrim(image, corners, { maxSide: 2000, trim: options.trim !== false }).image
      const blob = await imageDataToBlob(flat, 'image/jpeg', 0.9)
      send({ type: 'result', blob, corners: corners.map(p => ({ x: p.x / image.width, y: p.y / image.height })) })
      return
    }
    const needsDetector = action === 'prepare' ? options.crop : !options.corners
    if (!cv) {
      const source = new TextDecoder().decode(await asset('opencv'))
      progress('initializing')
      // 仅执行通过固定 SHA-384 校验的依赖；不执行用户输入。
      // OpenCV 是自指 thenable，不能直接 await，须等 Mat 就绪。
      const namespace = new Function(`${source}\n;return cv;`)()
      const deadline = Date.now() + 30000
      while (typeof namespace?.Mat !== 'function' && Date.now() < deadline) {
        await new Promise(resolve => setTimeout(resolve, 50))
      }
      if (typeof namespace?.Mat !== 'function') throw new Error('引擎初始化失败')
      cv = namespace
      const probe = new cv.Mat(1, 1, cv.CV_8UC4)
      probe.delete()
    }
    if (needsDetector && !ort.env.wasm.wasmBinary) ort.env.wasm.wasmBinary = await asset('wasm')
    ort.env.wasm.numThreads = 1
    ort.env.wasm.proxy = false
    if (needsDetector && !modelData) modelData = await asset('model')
    if (!scanner || (needsDetector && !scanner.options.modelData)) {
      await scanner?.dispose()
      scanner = createScanner({
        opencv: cv, ort, modelData, fallbackAssets: false, cache: false,
        // 模块随包构建，WASM 从已校验的字节初始化，不隐式动态导入 CDN 模块。
        wasmPaths: '', maxSourceSide: 2200, executionProviders: ['wasm']
      })
    }
    phase = 'image'
    progress(action === 'prepare' ? 'locating' : 'processing')
    const image = action === 'scan' && options.jobId && preparedId === options.jobId
      ? preparedImage : await toImageData(file, { maxSide: 2200 })
    if (action === 'prepare') {
      let corners = [{ x: 0, y: 0 }, { x: image.width, y: 0 }, { x: image.width, y: image.height }, { x: 0, y: image.height }]
      if (options.crop) {
        phase = 'runtime'
        const detection = await scanner.detect(image)
        phase = 'image'
        // 未识别出纸张仍打开编辑器，保留全照片供手动选区，不悄悄跳过扫描。
        if (detection.found) corners = validateCorners(detection.corners, image)
      }
      // 只定位，不裁边、不增强；弹窗打开时展示的仍是完整原始画面。
      const preview = await imageDataToBlob(image, 'image/jpeg', 0.92)
      preparedImage = image
      preparedId = options.jobId
      send({ type: 'result', preview, width: image.width, height: image.height,
        corners: corners.map(p => ({ x: p.x / image.width, y: p.y / image.height })) })
      return
    }
    phase = 'corners'
    const corners = options.corners ? validateCorners(options.corners.map(p => ({ x: p.x * image.width, y: p.y * image.height })), image) : undefined
    phase = 'processing'
    if (options.fullPage) {
      // 全页直接增强原画面，绕过透视变换与自动裁边。
      const full = await toImageData(image, { maxSide: 2000 })
      const blob = await imageDataToBlob(enhance(cv, full, options), 'image/jpeg', 0.9)
      send({ type: 'result', blob, corners: options.corners })
      return
    }
    const result = await scanner.scan(image, { ...options, corners, maxSide: 2000 })
    const blob = await result.toBlob('image/jpeg', 0.9)
    send({ type: 'result', blob, corners: result.corners.map(p => ({ x: p.x / image.width, y: p.y / image.height })) })
  } catch (error) {
    send({ type: 'error', code: phase === 'corners' ? 'INVALID_CORNERS' : ['resources', 'runtime'].includes(phase) ? 'UNAVAILABLE' : 'IMAGE_FAILED',
      message: phase === 'corners' ? '选区不能交叉或重合，请调整四角' : '扫描不可用' })
  }
}
