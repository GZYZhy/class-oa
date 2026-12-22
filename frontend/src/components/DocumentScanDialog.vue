<template>
  <el-dialog
    :model-value="true" title="扫描处理" width="min(94vw, 880px)" append-to-body
    :close-on-click-modal="false" @close="cancelScan"
  >
    <p class="scan-note">{{ job.file.name }} · 本机处理，可使用原图</p>
    <div class="scan-layout">
      <div class="scan-preview">
        <div v-if="originalUrl" ref="paper" class="scan-paper" :style="{ aspectRatio: `${width} / ${height}` }">
          <img :src="resultUrl || originalUrl" :alt="resultUrl ? '扫描预览' : '原图，可调整纸张四角'" />
          <svg v-if="!resultUrl && job.options.crop" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            <polygon :points="points.map(p => `${p.x},${p.y}`).join(' ')" />
          </svg>
          <template v-if="!resultUrl && job.options.crop">
            <button
              v-for="(point, index) in points" :key="index" type="button" class="scan-corner"
              :style="{ left: `${point.x}%`, top: `${point.y}%` }" :aria-label="`调整${cornerNames[index]}，可用方向键`"
              :disabled="busy" @pointerdown="startDrag($event, index)" @pointermove="moveDrag"
              @pointerup="dragging = -1" @pointercancel="dragging = -1" @keydown="moveKey($event, index)"
            />
          </template>
        </div>
        <div v-else class="scan-loading">正在读取图片…</div>
      </div>
      <div class="scan-controls">
        <label class="scan-label">处理效果</label>
        <el-radio-group v-model="mode" :disabled="busy" @change="changeMode">
          <el-radio-button value="color">彩色</el-radio-button>
          <el-radio-button value="gray">灰度</el-radio-button>
          <el-radio-button value="bw">黑白</el-radio-button>
          <el-radio-button value="rectify">仅矫正</el-radio-button>
        </el-radio-group>
        <p class="scan-note">证件等建议保留彩色；仅矫正只按四角裁边。</p>
        <div class="scan-rotate">
          <el-button :disabled="busy" @click="rotate(false)">左转90°</el-button>
          <el-button :disabled="busy" @click="rotate(true)">右转90°</el-button>
        </div>
        <p v-if="job.options.crop && !resultUrl" class="scan-note">可拖动四角调整；选择全页可保留整张照片，不裁边、不矫正。</p>
        <el-button v-if="job.options.crop && !resultUrl" :disabled="busy" @click="selectFullPage">全页</el-button>
        <el-button v-if="resultUrl && job.options.crop" :disabled="busy" @click="clearResult">调整选区</el-button>
        <div v-if="busy" class="scan-progress" role="status" aria-live="polite">
          <span>{{ progressText }}</span>
          <el-progress :percentage="percent" :indeterminate="stage === 'processing'" :show-text="stage !== 'processing'" />
        </div>
        <el-alert v-if="error" :title="error" type="warning" :closable="false" show-icon />
      </div>
    </div>
    <template #footer>
      <div class="scan-footer">
        <el-button @click="useOriginal">使用原图</el-button>
        <el-button v-if="rotation && !result" :disabled="busy" @click="useRotated">使用旋转图</el-button>
        <el-button v-if="!result" type="primary" :disabled="busy || !originalUrl" @click="process">{{ busy ? '处理中…' : '预览效果' }}</el-button>
        <el-button v-else type="primary" :disabled="busy" @click="confirm">使用扫描件</el-button>
      </div>
    </template>
  </el-dialog>
</template>

<script setup>
import { ref, onBeforeUnmount } from 'vue'
import { finishDocumentScan, processDocument, uploadOriginal, cancelDocumentScan, rotateDocument, exportRotatedDocument } from '@/utils/documentScan'

const props = defineProps({ job: { type: Object, required: true } })
const mode = ref('color')
const busy = ref(false)
const error = ref('')
const originalUrl = ref(props.job.previewUrl)
const resultUrl = ref('')
const result = ref(null)
const fullPage = ref(false)
const rotation = ref(0)
const paper = ref(null)
const width = ref(props.job.width)
const height = ref(props.job.height)
const points = ref(props.job.corners.map(p => ({ x: p.x * 100, y: p.y * 100 })))
const cornerNames = ['左上角', '右上角', '右下角', '左下角']
const stage = ref('')
const percent = ref(0)
const progressText = ref('准备处理')
let dragging = -1
let disposed = false
let generation = 0

function clearResult() {
  if (resultUrl.value) URL.revokeObjectURL(resultUrl.value)
  resultUrl.value = ''
  result.value = null
}
function selectFullPage() {
  clearResult()
  error.value = ''
  fullPage.value = true
  points.value = [{ x: 0, y: 0 }, { x: 100, y: 0 }, { x: 100, y: 100 }, { x: 0, y: 100 }]
}
function startDrag(event, index) {
  if (busy.value) return
  dragging = index
  event.currentTarget.setPointerCapture(event.pointerId)
}
function moveDrag(event) {
  if (dragging < 0 || busy.value) return
  fullPage.value = false
  const rect = paper.value.getBoundingClientRect()
  points.value[dragging] = {
    x: Math.max(0, Math.min(100, (event.clientX - rect.left) / rect.width * 100)),
    y: Math.max(0, Math.min(100, (event.clientY - rect.top) / rect.height * 100))
  }
}
function moveKey(event, index) {
  const direction = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key]
  if (!direction) return
  event.preventDefault()
  fullPage.value = false
  const p = points.value[index]
  p.x = Math.max(0, Math.min(100, p.x + direction[0]))
  p.y = Math.max(0, Math.min(100, p.y + direction[1]))
}
function changeMode() { if (result.value) process() }
function resultFile(blob) {
  const file = new File([blob], props.job.file.name.replace(/\.[^./\\]+$/, '') + '.jpg', { type: 'image/jpeg' })
  file.__compressed = true
  file.__scanOriginal = props.job.file.__scanOriginal || props.job.file
  return file
}
async function rotate(clockwise) {
  const current = ++generation
  busy.value = true
  error.value = ''
  progressText.value = '正在旋转图片'
  stage.value = 'processing'
  try {
    const out = await rotateDocument(props.job.id, clockwise, points.value.map(p => ({ x: p.x / 100, y: p.y / 100 })))
    if (disposed || current !== generation) return
    clearResult()
    if (originalUrl.value !== props.job.previewUrl) URL.revokeObjectURL(originalUrl.value)
    originalUrl.value = URL.createObjectURL(out.preview)
    width.value = out.width
    height.value = out.height
    points.value = out.corners.map(p => ({ x: p.x * 100, y: p.y * 100 }))
    rotation.value = (rotation.value + (clockwise ? 90 : 270)) % 360
  } catch {
    if (!disposed && current === generation) uploadOriginal(props.job.id)
  } finally { if (current === generation) busy.value = false }
}
async function useRotated() {
  const current = ++generation
  busy.value = true
  try {
    const out = await exportRotatedDocument(props.job.id)
    if (!disposed && current === generation) finishDocumentScan(resultFile(out.blob), props.job.id)
  } catch {
    if (!disposed && current === generation) uploadOriginal(props.job.id)
  } finally { if (current === generation) busy.value = false }
}
async function process() {
  const current = ++generation
  busy.value = true
  error.value = ''
  try {
    const corners = points.value.map(p => ({ x: p.x / 100, y: p.y / 100 }))
    const out = await processDocument(props.job.file, { jobId: props.job.id, mode: mode.value, corners, fullPage: fullPage.value, trim: props.job.options.crop }, (event) => {
      if (disposed || current !== generation) return
      stage.value = event.stage
      percent.value = event.total ? Math.min(100, Math.round(event.loaded / event.total * 100)) : 0
      progressText.value = { opencv: '加载图像处理引擎', wasm: '加载识别运行库', model: '加载纸张识别模型', processing: '正在处理图片' }[event.stage]
      props.job.options.onProgress?.(event.loaded || 0, event.total || 0)
    })
    if (disposed || current !== generation) return
    result.value = resultFile(out.blob)
    if (resultUrl.value) URL.revokeObjectURL(resultUrl.value)
    resultUrl.value = URL.createObjectURL(result.value)
    if (out.corners) points.value = out.corners.map(p => ({ x: p.x * 100, y: p.y * 100 }))
  } catch (e) {
    if (!disposed && current === generation) {
      if (e.code === 'INVALID_CORNERS') error.value = e.message
      else uploadOriginal(props.job.id)
    }
  } finally {
    if (current === generation) busy.value = false
  }
}
function useOriginal() {
  generation++
  uploadOriginal(props.job.id)
}
/** 按叉或 Esc 关掉：取消这次选图，原图不留（也别把「取消」做成「使用原图」） */
function cancelScan() {
  generation++
  cancelDocumentScan(props.job.id)
}
function confirm() { finishDocumentScan(result.value, props.job.id) }
onBeforeUnmount(() => {
  disposed = true
  if (originalUrl.value) URL.revokeObjectURL(originalUrl.value)
  clearResult()
})
</script>

<style scoped>
.scan-note { color: var(--el-text-color-secondary); font-size: 13px; line-height: 1.7; overflow-wrap: anywhere; }
.scan-layout { display: grid; grid-template-columns: minmax(0, 1fr) 260px; gap: 24px; }
.scan-preview { display: flex; align-items: center; justify-content: center; min-width: 0; min-height: 200px; padding: 12px; background: var(--el-fill-color-light); border-radius: 12px; }
.scan-paper { position: relative; width: min(100%, calc(50vh * v-bind('width / height'))); max-height: 50vh; }
.scan-paper img { display: block; width: 100%; height: 100%; object-fit: contain; }
.scan-paper svg { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
.scan-paper polygon { fill: color-mix(in srgb, var(--el-color-primary) 12%, transparent); stroke: var(--el-color-primary); stroke-width: .5; vector-effect: non-scaling-stroke; }
.scan-corner { position: absolute; width: 24px; height: 24px; border: 3px solid white; border-radius: 50%; background: var(--el-color-primary); box-shadow: 0 0 0 1px var(--el-color-primary); transform: translate(-50%, -50%); touch-action: none; cursor: move; }
.scan-corner:focus-visible { outline: 3px solid var(--el-text-color-primary); outline-offset: 3px; }
.scan-controls { display: flex; flex-direction: column; align-items: flex-start; gap: 12px; }
.scan-controls p { margin: 0; }
.scan-rotate { display: flex; flex-wrap: wrap; gap: 8px; }
.scan-rotate .el-button + .el-button { margin-left: 0; }
.scan-label { font-weight: 600; }
.scan-progress { width: 100%; display: grid; gap: 10px; font-size: 14px; }
.scan-footer { display: flex; justify-content: flex-end; gap: 12px; flex-wrap: wrap; }
.scan-footer .el-button + .el-button { margin-left: 0; }
@media (max-width: 640px) { .scan-layout { grid-template-columns: 1fr; gap: 16px; } .scan-paper { max-height: 38vh; width: min(100%, calc(38vh * v-bind('width / height'))); } .scan-controls { gap: 8px; } }
</style>
