<template>
  <!--
    通用文件预览弹框。
    图片直接 <img> 显示，PDF 用 PDF.js 在 canvas 上渲染，doc/docx 和 txt/md 只
    抽内容示意（不还原排版）。可通过 showDownload 控制是否显示下载按钮；下载时可用
    downloadName 指定保存文件名。走 axios 取 blob（带登录态、被 401 拦截器接住），
    不用 window.open。
  -->
  <el-dialog
    :model-value="modelValue"
    :title="title || fileName || '文件预览'"
    class="file-dialog"
    width="90vw"
    top="5vh"
    :close-on-click-modal="false"
    append-to-body
    destroy-on-close
    @update:model-value="v => emit('update:modelValue', v)"
    @closed="handleClosed"
  >
    <div class="viewer-container" @contextmenu.prevent>
      <!-- 图片 -->
      <div v-if="fileType === 'image'" class="image-wrap">
        <!-- 缩放与 PDF 共用那一排按钮（zoomIn / zoomOut / fitWidth 本来就分了图片分支，
             原先只是没把控件渲染出来）。签字图要靠它放大看笔画，所以补上 -->
        <div class="viewer-toolbar">
          <el-button size="small" :disabled="scale <= 0.2" @click="zoomOut">
            <el-icon><ZoomOut /></el-icon>
          </el-button>
          <span class="scale-text">{{ Math.round(scale * 100) }}%</span>
          <el-button size="small" :disabled="scale >= 3" @click="zoomIn">
            <el-icon><ZoomIn /></el-icon>
          </el-button>
          <el-button size="small" @click="fitWidth">适应窗口</el-button>
          <!-- 手机拍的证明材料经常是躺着的，得能转正了再看。只影响图片，PDF 不参与 -->
          <span class="toolbar-divider" />
          <el-button size="small" title="向左旋转 90°" @click="rotateLeft">
            <el-icon><RefreshLeft /></el-icon>
          </el-button>
          <el-button size="small" title="向右旋转 90°" @click="rotateRight">
            <el-icon><RefreshRight /></el-icon>
          </el-button>
        </div>
        <!-- 慢网络下这几秒是空白一片，得让人看见在下东西 —— 材料和签字图
             常有几 MB 的扫描件，不显示进度会让人以为点坏了、反复重点 -->
        <div
          v-loading="loadingImage"
          :element-loading-text="loadingText"
          class="image-canvas-wrap"
        >
          <img
            v-if="imageUrl"
            :src="imageUrl"
            :style="{ transform: `scale(${scale}) rotate(${rotate}deg)` }"
            class="preview-image"
            draggable="false"
            alt="预览图片"
          />
        </div>
      </div>

      <!-- PDF -->
      <div v-else-if="fileType === 'pdf'" class="pdf-wrap">
        <div class="viewer-toolbar">
          <!-- 翻页移到左右热区与底部浮动栏；工具条只留页码 -->
          <span class="page-info">
            第 {{ currentPage }} / {{ totalPages }} 页
          </span>
          <span class="toolbar-divider" />
          <el-button size="small" :disabled="scale <= 0.5" @click="zoomOut">
            <el-icon><ZoomOut /></el-icon>
          </el-button>
          <span class="scale-text">{{ Math.round(scale * 100) }}%</span>
          <el-button size="small" :disabled="scale >= 3" @click="zoomIn">
            <el-icon><ZoomIn /></el-icon>
          </el-button>
          <el-button size="small" @click="fitWidth">适应宽度</el-button>
        </div>
        <div class="pdf-stage">
          <div
            ref="pdfContainerRef"
            v-loading="loadingPdf"
            :element-loading-text="loadingText"
            class="pdf-canvas-wrap"
          >
            <canvas ref="pdfCanvasRef" class="pdf-canvas" />
          </div>
          <!--
            翻页交给左右两侧的点击热区 + 底部浮动栏（与 PdfViewer 同一套交互）：
            工具条上那两个文字按钮在手机上不好点，也占地方。
            单页文件不画这些 —— 没有可翻的页，画出来只是碍眼。
          -->
          <div
            v-if="totalPages > 1"
            class="page-hit page-hit-left"
            :class="{ disabled: currentPage <= 1 }"
            aria-label="上一页"
            @click="prevPage"
          >
            <el-icon class="hit-icon"><ArrowLeft /></el-icon>
          </div>
          <div
            v-if="totalPages > 1"
            class="page-hit page-hit-right"
            :class="{ disabled: currentPage >= totalPages }"
            aria-label="下一页"
            @click="nextPage"
          >
            <el-icon class="hit-icon"><ArrowRight /></el-icon>
          </div>
          <div v-if="totalPages > 1" class="pdf-bottom-bar">
            <el-button size="small" :disabled="currentPage <= 1" @click="prevPage">
              <el-icon><ArrowLeft /></el-icon>
              上一页
            </el-button>
            <span class="pdf-bottom-text">{{ currentPage }} / {{ totalPages }}</span>
            <el-button size="small" :disabled="currentPage >= totalPages" @click="nextPage">
              下一页
              <el-icon><ArrowRight /></el-icon>
            </el-button>
          </div>
        </div>
      </div>

      <!-- Word：只抽文字示意，不还原排版 -->
      <div v-else-if="fileType === 'word'" class="word-wrap">
        <div class="word-tip">
          只抽取了文字内容示意，排版、字号、图片不在预览范围内；要看原样请点下载
        </div>
        <div
          v-loading="loadingWord"
          :element-loading-text="loadingText"
          class="word-body"
        >
          <template v-if="wordParagraphs.length">
            <p v-for="(line, i) in wordParagraphs" :key="i" class="word-line">{{ line }}</p>
            <p v-if="wordTruncated" class="word-more">…… 内容较长，后面还有，请下载后查看</p>
          </template>
          <p v-else-if="wordError" class="word-error">{{ wordError }}</p>
        </div>
      </div>

      <!-- 纯文本 / Markdown：md 按 Markdown 渲染，其余原样显示 -->
      <div v-else-if="fileType === 'text'" class="word-wrap">
        <div class="word-tip">
          {{ isMarkdown ? '按 Markdown 渲染显示，下载后可看原文' : '按原样显示文本内容' }}
        </div>
        <div
          v-loading="loadingPlain"
          :element-loading-text="loadingText"
          class="word-body"
        >
          <p v-if="plainError" class="word-error">{{ plainError }}</p>
          <template v-else-if="isMarkdown">
            <div class="markdown-body" v-html="markdownHtml" />
            <p v-if="plainTruncated" class="word-more">…… 内容较长，后面还有，请下载后查看</p>
          </template>
          <template v-else-if="plainText">
            <pre class="plain-text">{{ plainText }}</pre>
            <p v-if="plainTruncated" class="word-more">…… 内容较长，后面还有，请下载后查看</p>
          </template>
        </div>
      </div>

      <!-- 不支持的类型 -->
      <!-- 压缩包等：不假装能预览，直接把下载摆在中间 -->
      <div v-else class="unsupported-wrap">
        <el-icon class="unsupported-icon"><Warning /></el-icon>
        <p>此文件不能在线预览</p>
        <el-button
          v-if="showDownload"
          type="primary"
          :loading="downloading"
          class="unsupported-download"
          @click="handleDownload"
        >
          <el-icon v-if="!downloading"><Download /></el-icon>
          {{ downloading && downloadPercent !== null ? downloadPercent + '%' : '下载文件' }}
        </el-button>
        <p v-else class="unsupported-tip">请联系管理员获取</p>
      </div>
    </div>

    <template #footer>
      <span v-if="showDownload">
        <el-dropdown v-if="downloadItems.length > 1" trigger="click" @command="index => handleDownload(downloadItems[index])">
          <el-button type="primary" :loading="downloading">
            {{ downloading && downloadPercent !== null ? downloadPercent + '%' : '下载' }}
            <el-icon><ArrowDown /></el-icon>
          </el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item v-for="(item, index) in downloadItems" :key="item.url" :command="index">{{ item.name }}</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <el-button v-else type="primary" :loading="downloading" @click="handleDownload">
          <el-icon v-if="!downloading"><Download /></el-icon>
          <!-- 慢网络下大文件传得久，把百分比写出来免得让人以为卡死了 -->
          {{ downloading && downloadPercent !== null ? downloadPercent + '%' : '下载' }}
        </el-button>
        <el-button v-if="canShareFile" :loading="sharing" @click="handleShare">分享</el-button>
      </span>
      <el-button @click="emit('update:modelValue', false)">关闭</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { ref, watch, nextTick, computed, onMounted, onBeforeUnmount } from 'vue'
import { ElMessage } from 'element-plus'
import * as pdfjsLib from 'pdfjs-dist'
import PdfWorker from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import { fetchBlob, downloadFile, blobErrorDetail } from '@/utils/download'
import { extractWordText } from '@/utils/docText'
import { decodeText } from '@/utils/plainText'
import { renderMarkdown } from '@/utils/markdown'

pdfjsLib.GlobalWorkerOptions.workerSrc = PdfWorker

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  /** 文件后端路径，如 /api/leaves/1/proof */
  fileUrl: { type: String, default: '' },
  /** 下载用的地址，不传则用 fileUrl。预览要记「查看」、下载要记「下载」时，
   *  后端只能靠不同的 URL 区分（disposition / action 都绑在请求上） */
  downloadUrl: { type: String, default: '' },
  /** 文件名（用于标题和下载保存名） */
  fileName: { type: String, default: '' },
  /** 弹框标题，不传则用 fileName */
  title: { type: String, default: '' },
  /** 是否显示下载按钮 */
  showDownload: { type: Boolean, default: true },
  /** 下载时的保存文件名，不传则用 fileName */
  downloadName: { type: String, default: '' },
  downloadItems: { type: Array, default: () => [] },
})

const emit = defineEmits(['update:modelValue'])

// ---- 判断文件类型 ----
const fileType = computed(() => {
  const name = (props.fileName || '').toLowerCase()
  if (/\.(png|jpe?g|gif|bmp|webp|heic|heif)$/.test(name)) return 'image'
  if (/\.pdf$/.test(name)) return 'pdf'
  // Word 只认这两种：docx 是 zip+XML，doc 是老的 CFB 复合文档，两种抽法完全不同
  if (/\.docx?$/.test(name)) return 'word'
  // 纯文本：附件白名单里能传的只有 txt 和 md，md 顺带渲染一下格式
  if (/\.(txt|md|markdown)$/.test(name)) return 'text'
  return 'unknown'
})

// ---- 图片预览 ----
const imageUrl = ref('')
const scale = ref(1)
const rotate = ref(0)
const loadingImage = ref(false)

// 正在取文件的那次请求。关窗时要掐掉：慢网络下一张扫描件要传好几分钟，
// 不掐的话它会一直占着带宽，用户重开一次就是两份在下
let inFlight = null

function abortInFlight() {
  if (inFlight) {
    inFlight.abort()
    inFlight = null
  }
}

/** axios 主动取消时抛的不是「加载失败」，别当成错误弹提示（关窗时必然发生） */
function isCanceled(e) {
  return e?.code === 'ERR_CANCELED' || e?.name === 'CanceledError' || e?.name === 'AbortError'
}

// ---- Word 预览（只抽文字）----
const loadingWord = ref(false)
const wordParagraphs = ref([])
const wordError = ref('')
const wordTruncated = ref(false)

// ---- 纯文本预览（txt / md）----
const loadingPlain = ref(false)
const plainText = ref('')
const plainError = ref('')
const plainTruncated = ref(false)
const isMarkdown = computed(() => /\.(md|markdown)$/i.test(props.fileName || ''))
// md 交给公用渲染器（内部过 DOMPurify）；v-html 是它唯一的出口，别在别处拼 HTML
const markdownHtml = computed(() => (isMarkdown.value && plainText.value ? renderMarkdown(plainText.value) : ''))

// ---- PDF 预览 ----
const pdfContainerRef = ref(null)
const pdfCanvasRef = ref(null)
const loadingPdf = ref(false)
const currentPage = ref(1)
const totalPages = ref(0)
let pdfDoc = null
const pdfScale = ref(1.2)

const downloading = ref(false)
const sharing = ref(false)
// 预览时已经取回的 Blob，用于系统分享（避免点击后再 await 取文件丢失用户手势）
const shareBlob = ref(null)
// 当前这次取文件的进度 { loaded, total }（total 为 0 表示后端没给 Content-Length）
const progress = ref(null)

/** 记录可分享的 Blob；桌面端等不支持分享的环境不额外保留大文件 */
function rememberShareBlob(blob) {
  if (
    typeof navigator !== 'undefined' &&
    typeof navigator.share === 'function' &&
    typeof navigator.canShare === 'function'
  ) {
    shareBlob.value = blob
  }
}

function buildShareFile() {
  if (!shareBlob.value) return null
  const name = props.downloadName || props.fileName || '文件'
  return new File([shareBlob.value], name, {
    type: shareBlob.value.type || 'application/octet-stream'
  })
}

const canShareFile = computed(() => {
  if (!shareBlob.value || typeof navigator === 'undefined' || typeof File === 'undefined') return false
  if (typeof navigator.share !== 'function' || typeof navigator.canShare !== 'function') return false
  try {
    const file = buildShareFile()
    return Boolean(file && navigator.canShare({ files: [file] }))
  } catch {
    return false
  }
})

// 下载按钮上的百分比。progress 是 { loaded, total }，别直接拼进模板 ——
// 拼出来会是「[object Object]%」。拿不到总大小时返回 null，按钮只写「下载」
const downloadPercent = computed(() => {
  const p = progress.value
  if (!p || !p.total) return null
  return Math.min(100, Math.round((p.loaded / p.total) * 100))
})

// 遮罩上的文字：有 Content-Length 就写清楚下到哪了，没有就只说在加载
const loadingText = computed(() => {
  const p = progress.value
  if (!p || !p.total) return '正在加载…'
  const mb = (n) => (n / 1048576).toFixed(1)
  return `正在加载 ${mb(p.loaded)} / ${mb(p.total)} MB（${Math.round((p.loaded / p.total) * 100)}%）`
})

// 监听弹框打开
async function handleVisibilityChange(val) {
  if (!val) {
    // 关窗就把还在传的那份停掉，别让它占着带宽传完没人要的字节
    abortInFlight()
    return
  }
  // 重置状态
  scale.value = 1
  rotate.value = 0
  currentPage.value = 1
  totalPages.value = 0
  pdfDoc = null
  shareBlob.value = null
  imageUrl.value = ''
  wordParagraphs.value = []
  wordError.value = ''
  wordTruncated.value = false
  plainText.value = ''
  plainError.value = ''
  plainTruncated.value = false

  await nextTick()

  if (fileType.value === 'image') {
    loadImage()
  } else if (fileType.value === 'pdf') {
    loadPdf()
  } else if (fileType.value === 'word') {
    loadWord()
  } else if (fileType.value === 'text') {
    loadPlain()
  }
}
watch(() => props.modelValue, handleVisibilityChange)
onMounted(() => handleVisibilityChange(props.modelValue))

// ---- 加载图片 ----
async function loadImage() {
  abortInFlight()
  inFlight = new AbortController()
  loadingImage.value = true
  progress.value = null
  try {
    const blob = await fetchBlob(
      props.fileUrl,
      (loaded, total) => {
        progress.value = { loaded, total }
      },
      inFlight.signal
    )
    rememberShareBlob(blob)
    imageUrl.value = URL.createObjectURL(blob)
  } catch (e) {
    if (!isCanceled(e)) {
      ElMessage.error(await blobErrorDetail(e, '加载失败'))
      emit('update:modelValue', false)
    }
  } finally {
    loadingImage.value = false
    inFlight = null
  }
}

// ---- 加载 PDF ----
async function loadPdf() {
  abortInFlight()
  inFlight = new AbortController()
  loadingPdf.value = true
  progress.value = null
  try {
    const blob = await fetchBlob(
      props.fileUrl,
      (loaded, total) => {
        progress.value = { loaded, total }
      },
      inFlight.signal
    )
    rememberShareBlob(blob)
    const arrayBuffer = await blob.arrayBuffer()
    const loadingTask = pdfjsLib.getDocument({ data: arrayBuffer })
    pdfDoc = await loadingTask.promise
    totalPages.value = pdfDoc.numPages
    await nextTick()
    await fitWidth()
  } catch (e) {
    // 关窗掐掉的那次不算失败，同样不弹提示
    if (!isCanceled(e)) {
      ElMessage.error('PDF 加载失败：' + (e.message || '未知错误'))
      emit('update:modelValue', false)
    }
  } finally {
    loadingPdf.value = false
    inFlight = null
  }
}

// ---- 加载 Word ----
// 一份几十页的材料能有上万段落、上百万字，整份塞进 DOM 会让滚动和内存都难受，
// 所以只留前面一段，剩下提示下载
const WORD_MAX_PARAS = 4000
const WORD_MAX_CHARS = 200000

async function loadWord() {
  abortInFlight()
  inFlight = new AbortController()
  loadingWord.value = true
  progress.value = null
  wordParagraphs.value = []
  wordError.value = ''
  wordTruncated.value = false
  try {
    const blob = await fetchBlob(
      props.fileUrl,
      (loaded, total) => {
        progress.value = { loaded, total }
      },
      inFlight.signal
    )
    rememberShareBlob(blob)
    const paragraphs = await extractWordText(
      new Uint8Array(await blob.arrayBuffer()),
      props.fileName
    )
    const kept = []
    let chars = 0
    for (const line of paragraphs) {
      if (kept.length >= WORD_MAX_PARAS || chars >= WORD_MAX_CHARS) {
        wordTruncated.value = true
        break
      }
      kept.push(line)
      chars += line.length
    }
    wordParagraphs.value = kept
    if (!kept.length) wordError.value = '这个文档里没有文字内容'
  } catch (e) {
    // 关窗掐掉的那次不算失败
    if (!isCanceled(e)) wordError.value = e?.message || '文档解析失败，请下载后查看'
  } finally {
    loadingWord.value = false
    inFlight = null
  }
}

// ---- 加载纯文本 ----
// 和 Word 一个口径：只留前一段。一篇几十万字的笔记整份塞进 <pre>，
// 光是排版就能让滚动卡住，剩下提示下载
const PLAIN_MAX_CHARS = 200000

async function loadPlain() {
  abortInFlight()
  inFlight = new AbortController()
  loadingPlain.value = true
  progress.value = null
  plainText.value = ''
  plainError.value = ''
  plainTruncated.value = false
  try {
    const blob = await fetchBlob(
      props.fileUrl,
      (loaded, total) => {
        progress.value = { loaded, total }
      },
      inFlight.signal
    )
    rememberShareBlob(blob)
    const text = decodeText(new Uint8Array(await blob.arrayBuffer()))
    if (!text.trim()) {
      plainError.value = '这个文件里没有内容'
    } else if (text.length > PLAIN_MAX_CHARS) {
      plainText.value = text.slice(0, PLAIN_MAX_CHARS)
      plainTruncated.value = true
    } else {
      plainText.value = text
    }
  } catch (e) {
    // 关窗掐掉的那次不算失败
    if (!isCanceled(e)) plainError.value = e?.message || '这个文件读不出来，请下载后查看'
  } finally {
    loadingPlain.value = false
    inFlight = null
  }
}

async function renderPdfPage(pageNum) {
  if (!pdfDoc || !pdfCanvasRef.value) return
  try {
    const page = await pdfDoc.getPage(pageNum)
    const viewport = page.getViewport({ scale: pdfScale.value })
    const canvas = pdfCanvasRef.value
    const ctx = canvas.getContext('2d')
    const dpr = window.devicePixelRatio || 1
    canvas.width = viewport.width * dpr
    canvas.height = viewport.height * dpr
    canvas.style.width = viewport.width + 'px'
    canvas.style.height = viewport.height + 'px'
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    await page.render({ canvasContext: ctx, viewport }).promise
  } catch (e) {
    console.warn('渲染 PDF 页失败', e)
  }
}

function prevPage() {
  if (currentPage.value > 1) {
    currentPage.value--
    renderPdfPage(currentPage.value)
  }
}

function nextPage() {
  if (currentPage.value < totalPages.value) {
    currentPage.value++
    renderPdfPage(currentPage.value)
  }
}

function zoomIn() {
  if (fileType.value === 'image') {
    scale.value = Math.min(3, +(scale.value + 0.2).toFixed(1))
  } else if (fileType.value === 'pdf') {
    pdfScale.value = Math.min(3, +(pdfScale.value + 0.2).toFixed(1))
    renderPdfPage(currentPage.value)
  }
}

function zoomOut() {
  if (fileType.value === 'image') {
    scale.value = Math.max(0.2, +(scale.value - 0.2).toFixed(1))
  } else if (fileType.value === 'pdf') {
    pdfScale.value = Math.max(0.5, +(pdfScale.value - 0.2).toFixed(1))
    renderPdfPage(currentPage.value)
  }
}

/**
 * 转 90°。角度归一化到 0~359：正转几圈后数字越滚越大虽然不影响显示，
 * 但「转了一圈回到原样」时状态值就不是 0 了，判断和调试都别扭。
 */
function rotateLeft() {
  rotate.value = (rotate.value + 270) % 360
}

function rotateRight() {
  rotate.value = (rotate.value + 90) % 360
}

async function fitWidth() {
  if (fileType.value === 'image') {
    scale.value = 1
  } else if (fileType.value === 'pdf' && pdfDoc && pdfContainerRef.value) {
    const page = await pdfDoc.getPage(1)
    const containerWidth = pdfContainerRef.value.clientWidth - 40
    const viewport = page.getViewport({ scale: 1 })
    pdfScale.value = +(containerWidth / viewport.width).toFixed(2)
    renderPdfPage(currentPage.value)
  }
}

// ---- 下载 ----
async function handleDownload(item) {
  if (downloading.value) return
  const saveName = item?.url ? item.name : props.downloadName || props.fileName || 'download'
  downloading.value = true
  progress.value = null
  try {
    await downloadFile(item?.url || props.downloadUrl || props.fileUrl, saveName, (loaded, total) => {
      progress.value = { loaded, total }
    })
  } catch (e) {
    ElMessage.error(await blobErrorDetail(e))
  } finally {
    downloading.value = false
  }
}

// ---- 分享 ----
async function handleShare() {
  if (sharing.value || !canShareFile.value) return
  const file = buildShareFile()
  if (!file) return
  sharing.value = true
  try {
    // 必须在用户点击的同一轮同步调用，先不要在这里 await 网络请求
    await navigator.share({
      files: [file],
      title: props.title || props.fileName || '文件'
    })
  } catch (e) {
    if (e?.name !== 'AbortError') ElMessage.error('分享失败，请使用下载')
  } finally {
    sharing.value = false
  }
}

// ---- 清理 ----
function handleClosed() {
  abortInFlight()
  shareBlob.value = null
  loadingImage.value = false
  if (imageUrl.value) {
    URL.revokeObjectURL(imageUrl.value)
    imageUrl.value = ''
  }
  if (pdfDoc) {
    pdfDoc = null
  }
  scale.value = 1
  pdfScale.value = 1.2
  currentPage.value = 1
  totalPages.value = 0
  loadingWord.value = false
  wordParagraphs.value = []
  wordError.value = ''
  wordTruncated.value = false
  loadingPlain.value = false
  plainText.value = ''
  plainError.value = ''
  plainTruncated.value = false
}

onBeforeUnmount(() => {
  abortInFlight()
  shareBlob.value = null
  if (imageUrl.value) URL.revokeObjectURL(imageUrl.value)
  if (pdfDoc) pdfDoc = null
})
</script>

<style scoped>
.viewer-container {
  width: 100%;
  /* 高度交给弹窗那条 flex 链条决定（见文件末尾的非 scoped 段）：
     早先这里配 min-height: 300px，四个分支又各写死 90vh-200px，
     两者叠起来必定比视口高，外层 el-overlay 就跟着滚出第二条滚动条 */
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: var(--el-fill-color-light);
  border-radius: 4px;
}

/* 图片预览 */
.image-wrap {
  display: flex;
  flex-direction: column;
  width: 100%;
  flex: 1 1 auto;
  min-height: 0;
}

.image-canvas-wrap {
  flex: 1;
  overflow: auto;
  padding: 20px;
  box-sizing: border-box;
  display: flex;
}

.preview-image {
  /* margin: auto 而不是 justify-content: center —— 放大到溢出时，
     居中会把左上角推到滚动区外面，滚不回去 */
  margin: auto;
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  transition: transform 0.2s;
  user-select: none;
  -webkit-user-drag: none;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.1);
}

/* PDF 预览 */
.pdf-wrap {
  display: flex;
  flex-direction: column;
  flex: 1 1 auto;
  min-height: 0;
}

/* 图片与 PDF 共用的一排工具按钮 */
.viewer-toolbar {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  background: var(--el-bg-color);
  border-bottom: 1px solid var(--el-border-color-lighter);
  flex-wrap: wrap;
}

.page-info {
  font-size: 13px;
  color: var(--el-text-color-regular);
  min-width: 90px;
  text-align: center;
}

.toolbar-divider {
  width: 1px;
  height: 20px;
  background: var(--el-border-color-light);
  margin: 0 6px;
}

.scale-text {
  font-size: 13px;
  color: var(--el-text-color-regular);
  min-width: 48px;
  text-align: center;
}

/* 画布外层：给左右热区当定位基准，并撑满工具条以下的剩余高度 */
.pdf-stage {
  position: relative;
  flex: 1;
  min-height: 0;
  display: flex;
}

.pdf-canvas-wrap {
  position: relative;
  flex: 1;
  overflow: auto;
  padding: 20px;
  box-sizing: border-box;
  display: flex;
  justify-content: center;
}

/* 左右点击翻页热区：与 PdfViewer 共用同一套观感 */
.page-hit {
  position: absolute;
  top: 0;
  bottom: 0;
  width: 25%;
  z-index: 10;
  cursor: pointer;
  display: flex;
  align-items: center;
  opacity: 0.3;
  transition: opacity 0.2s;
}

.page-hit:hover {
  opacity: 1;
}

/* 到头时整个热区让位（单页根本不渲染这两个，见模板里的 v-if） */
.page-hit.disabled {
  cursor: default;
  opacity: 0;
  pointer-events: none;
}

.page-hit-left {
  left: 0;
  justify-content: flex-start;
  padding-left: 12px;
}

.page-hit-right {
  right: 0;
  justify-content: flex-end;
  padding-right: 12px;
}

.hit-icon {
  font-size: 32px;
  color: rgba(0, 0, 0, 0.25);
  background: rgba(255, 255, 255, 0.6);
  border-radius: 50%;
  padding: 8px;
}

/* 底部浮动翻页栏：固定在画布下沿，不随内容滚动 */
.pdf-bottom-bar {
  position: absolute;
  left: 50%;
  bottom: 14px;
  transform: translateX(-50%);
  z-index: 11;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 6px 12px;
  background: rgba(255, 255, 255, 0.92);
  backdrop-filter: blur(8px);
  border-radius: 24px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.12);
}

.pdf-bottom-text {
  font-size: 13px;
  color: var(--el-text-color-regular);
  min-width: 60px;
  text-align: center;
}

/* 手机上把热区调小一点、翻页栏收紧，别把小屏挤满 */
@media (max-width: 640px) {
  .hit-icon {
    font-size: 24px;
    padding: 6px;
  }
  .pdf-bottom-bar {
    bottom: 10px;
    gap: 8px;
    padding: 4px 8px;
  }
}

.pdf-canvas {
  display: block;
  /* 这里固定白色，不跟深色模式：PDF 渲染出来就是一页白纸，
     画布跟着变深反而会在纸的边缘露出一圈灰底 */
  background: #fff;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.15);
  -webkit-user-drag: none;
  user-select: none;
}

/* Word 预览：只抽文字，白纸黑字跟着主题走 */
.word-wrap {
  display: flex;
  flex-direction: column;
  flex: 1 1 auto;
  min-height: 0;
}

.word-tip {
  padding: 8px 16px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  background: var(--el-bg-color);
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.word-body {
  flex: 1;
  overflow: auto;
  padding: 24px 32px;
  background: var(--el-bg-color);
  box-sizing: border-box;
}

.word-line {
  margin: 0 0 8px;
  font-size: 14px;
  line-height: 1.8;
  color: var(--el-text-color-primary);
  white-space: pre-wrap;
  word-break: break-word;
}

.word-more,
.word-error {
  margin: 16px 0 0;
  font-size: 13px;
  color: var(--el-text-color-secondary);
  text-align: center;
}

.word-error {
  margin-top: 48px;
  color: var(--el-text-color-regular);
}

/* 纯文本：等宽显示，长行折行而不是横向滚 —— 笔记和日志常有一行几百字 */
.plain-text {
  margin: 0;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 13px;
  line-height: 1.7;
  color: var(--el-text-color-primary);
  white-space: pre-wrap;
  word-break: break-word;
}

/* 不支持预览 */
.unsupported-wrap {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  flex: 1 1 auto;
  min-height: 0;
  color: var(--el-text-color-secondary);
}

.unsupported-icon {
  font-size: 48px;
  margin-bottom: 12px;
  color: #e6a23c;
}

.unsupported-wrap p {
  margin: 4px 0;
}

.unsupported-tip {
  font-size: 12px;
  color: var(--el-text-color-disabled);
}

/* 不能预览时主按钮就摆在正中间，比让人去页脚找更好找 */
.unsupported-download {
  margin-top: 14px;
}
</style>

<style>
/*
  弹窗外壳**不能**写成 scoped：el-dialog 是 append-to-body 的，节点被传送到
  body 下，scoped 的 data-v 属性带不过去，选择器一条都匹配不上。

  这一段的目的和 PdfViewer 里那段一样：让弹窗永远不超过视口。
  弹窗比视口高时，el-overlay（position:fixed + overflow:auto）会自己滚，
  而图片 / PDF / Word 的滚动区在里面也滚 —— 用户看到两条滚动条。
  限住高度后只剩内层那一条。
*/
.file-dialog {
  display: flex;
  flex-direction: column;
  /* 减去 top（5vh）和 el-dialog 自带的 50px 下边距，
     否则光是这两段空白就能把弹窗顶出视口 */
  max-height: calc(100vh - 5vh - 50px);
}

.file-dialog .el-dialog__body {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
</style>
