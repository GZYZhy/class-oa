<!--
  收集答卷（整卷）

  七种题型：单选、多选、短文本、长文本、图片（最多 3 张）、附件（最多 3 个）、
  评分（1–5）。上传题选中即传（图片先压缩），拿到签名 token 后随整卷提交；
  上传没完成不能交卷。
  提交后不能改（发起人允许时可撤回），所以确认框会写清楚这是第几份。
-->
<template>
  <div class="cb">
    <div v-for="(q, index) in collection.questions" :key="q.id" class="cb-q">
      <div class="cb-q-title">
        <span class="question-stem">
          {{ index + 1 }}. <span v-html="renderQuestionStem(q.title)"></span>
        </span>
        <el-tag size="small" type="info" effect="plain">
          {{ QUESTION_TYPE_LABEL[q.qtype] || q.qtype }}
        </el-tag>
        <el-tag v-if="q.required" size="small" type="danger" effect="plain">必答</el-tag>
        <span v-else class="cb-sub">选答</span>
        <span v-if="q.qtype === 'multiple'" class="cb-sub">最多选 {{ q.max_choices }} 项</span>
      </div>

      <!-- 单选 -->
      <el-radio-group v-if="q.qtype === 'single'" v-model="draft[q.id]">
        <el-radio v-for="(option, oi) in q.options" :key="oi" :value="oi">
          <span class="cb-letter">{{ letters[oi] }}.</span> {{ option }}
        </el-radio>
      </el-radio-group>

      <!-- 多选 -->
      <el-checkbox-group
        v-else-if="q.qtype === 'multiple'"
        v-model="draft[q.id]"
        :max="q.max_choices"
      >
        <el-checkbox v-for="(option, oi) in q.options" :key="oi" :value="oi">
          <span class="cb-letter">{{ letters[oi] }}.</span> {{ option }}
        </el-checkbox>
      </el-checkbox-group>

      <!-- 确认题 -->
      <el-checkbox v-else-if="q.qtype === 'confirm'" v-model="draft[q.id]">
        我已阅读并确认上述内容
      </el-checkbox>

      <!-- 短文本 / 长文本 -->
      <el-input
        v-else-if="q.qtype === 'short_text'"
        v-model="draft[q.id]"
        :maxlength="q.text_limit || 200"
        show-word-limit
        placeholder="请填写"
      />
      <el-input
        v-else-if="q.qtype === 'long_text'"
        v-model="draft[q.id]"
        type="textarea"
        :rows="5"
        :maxlength="q.text_limit || 2000"
        show-word-limit
        placeholder="请填写"
      />

      <!-- 评分（1–5） -->
      <el-radio-group v-else-if="q.qtype === 'rating'" v-model="draft[q.id]" class="cb-rating">
        <el-radio-button
          v-for="value in ratingValues(q)"
          :key="value"
          :value="value"
        >
          {{ value }} 分
        </el-radio-button>
      </el-radio-group>

      <!-- 图片 / 附件 -->
      <div v-else-if="UPLOAD_TYPES.has(q.qtype)" class="cb-images">
        <div v-for="(entry, fi) in draft[q.id]" :key="entry.key" class="cb-image">
          <!-- 图片给缩略图；附件给一个后缀角标（pdf/zip 之类没法当图看）。
               缩略图点一下能放大：小图看不出纸边裁没裁对、字糊没糊 -->
          <el-image
            v-if="entry.previewUrl"
            :src="entry.previewUrl"
            :preview-src-list="[entry.previewUrl]"
            :initial-index="0"
            fit="cover"
            class="cb-thumb"
            alt="待上传图片"
            preview-teleported
            hide-on-click-modal
          />
          <div v-else class="cb-thumb cb-file-badge">{{ entry.badge }}</div>
          <div class="cb-image-info">
            <div class="cb-image-name">{{ entry.name }}</div>
            <!-- 每张图各一个开关：一张卷子三页，可能只有中间那页反光，不该一刀切。
                 whitening 没跑成（服务端解不开这张图）就不显示开关，免得给出一个
                 切回去还是同一张的假选项 -->
            <div
              v-if="entry.whitenCandidate && q.whiten_mode === 'prompt'"
              class="cb-whiten-row"
            >
              <el-switch
                v-model="entry.useWhiten"
                size="small"
                inline-prompt
                active-text="处理"
                inactive-text="原图"
                :disabled="entry.uploading || submitting"
                @change="(use) => onWhitenChange(q, entry, use)"
              />
              <span
                class="cb-whiten-hint"
                title="按扫描件处理：自动裁掉桌面背景、压平纸色，看着像扫描件；不合适可以切回原图"
              >
                按扫描件处理
              </span>
            </div>
            <!-- 处理阶段也走这条进度条：这一段的百分比是「图传上去没有」，服务端
                 算的时候没有进度，退成不确定态 —— 总比只甩一行「正在处理…」强 -->
            <div v-if="entry.whitening" class="cb-sub">
              处理中{{ entry.percent != null ? ` ${entry.percent}%` : '' }}…
            </div>
            <el-progress
              v-if="entry.uploading || entry.whitening"
              :percentage="entry.percent ?? 0"
              :indeterminate="entry.percent === null"
              :stroke-width="5"
            />
            <div v-else-if="entry.error" class="cb-error">
              {{ entry.error }}
              <el-button link type="primary" size="small" @click="retryUpload(q, entry)">
                重试
              </el-button>
            </div>
            <div v-else class="cb-sub">已上传</div>
          </div>
          <el-button
            link
            type="danger"
            :disabled="entry.uploading"
            @click="removeFile(q, fi)"
          >
            移除
          </el-button>
        </div>
        <el-button
          v-if="draft[q.id].length < maxFilesOf(q)"
          size="small"
          :disabled="submitting"
          @click="pickFiles(q)"
        >
          {{ addLabel(q) }}（{{ draft[q.id].length }}/{{ maxFilesOf(q) }}）
        </el-button>
        <div class="cb-sub">{{ uploadHint(q) }}</div>
      </div>
    </div>

    <p class="cb-hint">
      带「必答」的题必须填写，选答题可以留空。提交后不能修改
      <template v-if="collection.allow_withdraw">；发起人允许撤回，提交后可在本页撤回</template>
    </p>

    <div class="cb-actions">
      <el-button type="primary" size="large" :loading="submitting" @click="handleSubmit">
        提交这份答卷
      </el-button>
    </div>

    <!-- 只有一个实例，靠 cameraQuestion 记住是哪个题要拍，避免每题挂一个弹窗 -->
    <CameraCaptureDialog v-model="cameraOpen" @captured="onCameraShot" />
  </div>
</template>

<script setup>
import { onBeforeUnmount, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { uploadCollectionFile } from '@/api/collection'
import CameraCaptureDialog from '@/components/CameraCaptureDialog.vue'
import { compressImage } from '@/utils/imageCompress'
import { whitenFile } from '@/utils/imageWhiten'
import {
  ATTACH_SUFFIXES,
  FILE_MAX_FILES,
  FILE_MAX_MB,
  IMAGE_MAX_FILES,
  IMAGE_MAX_MB,
  QUESTION_TYPE_LABEL,
  RATING_MAX,
  RATING_MIN,
  TEXT_LIMITS,
  UPLOAD_TYPES
} from '@/utils/collection'
import { POLL_LETTERS as letters } from '@/utils/poll'
import { renderQuestionStem } from '@/utils/markdown'
import { errText } from '@/utils/request'

const props = defineProps({
  collection: { type: Object, required: true },
  submitting: { type: Boolean, default: false },
  /** 管理员代填时的目标学号；图片凭证要绑到这个人 */
  studentNo: { type: String, default: '' },
  /** 管理员代填时的目标姓名，用于确认文案 */
  proxyName: { type: String, default: '' }
})
const emit = defineEmits(['submit'])

const draft = reactive({})
let entrySeq = 0
/** 上一次弹出、用户直接点了「取消」的 input。下次选文件前顺手扔掉 */
let stalePicker = null

/** 电脑端摄像头弹窗；同一时刻只会有题目在拍，用 cameraQuestion 记住是哪个 */
const cameraOpen = ref(false)
let cameraQuestion = null

function blankValue(question) {
  if (question.qtype === 'single') return null
  if (question.qtype === 'multiple') return []
  if (question.qtype === 'confirm') return false
  if (UPLOAD_TYPES.has(question.qtype)) return []
  if (question.qtype === 'rating') return null
  return ''
}

function maxFilesOf(question) {
  if (question.qtype === 'image') return question.max_files || IMAGE_MAX_FILES
  return question.max_files || FILE_MAX_FILES
}

/** 图片题的提亮策略；非图片题后端已经一律存成 off */
function whitenModeOf(question) {
  return question.qtype === 'image' ? question.whiten_mode || 'off' : 'off'
}

/** 上传区下面那行小字：说清能传什么、多大、会不会被压缩、能不能挑来源 */
function uploadHint(question) {
  if (question.qtype === 'image') {
    const parts = [`JPG / PNG / WebP，单张 ≤${IMAGE_MAX_MB}MB，自动压缩`]
    if (question.camera_only) parts.push('仅限现场拍摄，不能从相册选')
    const mode = whitenModeOf(question)
    if (mode === 'force') parts.push('提交前自动按扫描件处理')
    else if (mode === 'prompt') parts.push('每张可单独选择处理或用原图')
    return parts.join('；')
  }
  return `图片 / 视频 / 音频 / 文档 / 压缩包，单个 ≤${FILE_MAX_MB}MB`
}

/** 按钮文案：只允许现场拍摄时，「添加图片」这个词就是错的 */
function addLabel(question) {
  if (question.qtype !== 'image') return '添加附件'
  return question.camera_only ? '拍照' : '添加图片'
}

function resetDraft() {
  Object.keys(draft).forEach((key) => {
    revokeImages(draft[key])
    delete draft[key]
  })
  ;(props.collection?.questions || []).forEach((question) => {
    draft[question.id] = blankValue(question)
  })
}

function revokeImages(entries) {
  if (!Array.isArray(entries)) return
  entries.forEach((entry) => {
    if (entry.previewUrl) URL.revokeObjectURL(entry.previewUrl)
  })
}

watch(() => props.collection?.id, resetDraft, { immediate: true })
onBeforeUnmount(() => {
  Object.values(draft).forEach(revokeImages)
  stalePicker?.remove()
})

function ratingValues(question) {
  const min = question.rating_min || RATING_MIN
  const max = question.rating_max || RATING_MAX
  return Array.from({ length: max - min + 1 }, (_, index) => min + index)
}

// ---------- 图片 / 附件上传 ----------

/** 图片题只收这三种，跟后端 IMAGE_SUFFIXES 对齐 */
const IMAGE_ACCEPT = 'image/jpeg,image/png,image/webp'

/** 手机/平板：只有这种设备能靠 input 的 capture 属性直接进系统相机 */
function isMobileCamera() {
  return (
    typeof navigator !== 'undefined' &&
    /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent)
  )
}

function pickFiles(question) {
  // 出卷人要求只能现场拍：手机上给 capture 直接进相机，电脑上没有 capture，
  // 只能走 getUserMedia 弹窗
  if (question.qtype === 'image' && question.camera_only) {
    if (isMobileCamera()) {
      openNativePicker(question, 'environment')
      return
    }
    cameraQuestion = question
    cameraOpen.value = true
    return
  }
  openNativePicker(question)
}

function openNativePicker(question, capture = '') {
  // 每次都新建一个 input，不复用模板里那一个：安卓微信（X5 内核）会把运行时
  // 改过的 accept 忽略掉，附件题于是还带着上一题图片题的 accept，点下去只能
  // 从相册挑图，系统文件管理器压根不出来。
  //
  // 附件题**不设 accept** —— 只要设了（哪怕写成 `.pdf,.docx...`），安卓上的
  // 选择器就会退化成「图片」；不设才会弹完整的文件选择器。类型限制交给下面
  // 的后缀白名单拦一道、后端再按白名单验一次。
  stalePicker?.remove()
  const input = document.createElement('input')
  input.type = 'file'
  // 现场拍摄一次只有一张；同时给 multiple 的话部分安卓机会退回相册选择
  input.multiple = !capture
  if (question.qtype === 'image') input.accept = IMAGE_ACCEPT
  if (capture) input.capture = capture
  input.style.position = 'fixed'
  input.style.left = '-9999px'
  input.addEventListener('change', (event) => {
    const picked = Array.from(event.target.files || [])
    input.remove()
    if (stalePicker === input) stalePicker = null
    onFilesPicked(question, picked)
  })
  document.body.appendChild(input)
  stalePicker = input
  input.click()
}

/** 电脑摄像头拍完一张，走和「选文件」同一条路 */
function onCameraShot(file) {
  const question = cameraQuestion
  cameraQuestion = null
  if (question && file) onFilesPicked(question, [file])
}

/** 小写后缀（含点） */
function fileExt(name) {
  const text = String(name || '')
  const index = text.lastIndexOf('.')
  return index >= 0 ? text.slice(index).toLowerCase() : ''
}

async function onFilesPicked(question, picked) {
  if (!question || !picked.length) return

  const isImage = question.qtype === 'image'
  const maxFiles = maxFilesOf(question)
  const unit = isImage ? '张图片' : '个附件'
  const slots = maxFiles - draft[question.id].length
  if (slots <= 0) return ElMessage.warning(`这题最多 ${maxFiles} ${unit}`)
  const files = picked.slice(0, slots)
  if (picked.length > slots) {
    ElMessage.warning(`这题最多 ${maxFiles} ${unit}，已选择前 ${slots} 个`)
  }

  const created = []
  for (const file of files) {
    if (isImage) {
      if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
        ElMessage.warning(`${file.name} 不是 JPG/PNG/WebP 图片`)
        continue
      }
    } else {
      // 前端先拦一道，后端还会按白名单再验一次（真正算数的在后端）
      if (!ATTACH_SUFFIXES.includes(fileExt(file.name))) {
        ElMessage.warning(`${file.name} 的类型不支持`)
        continue
      }
      if (file.size > FILE_MAX_MB * 1024 * 1024) {
        ElMessage.warning(`${file.name} 超过 ${FILE_MAX_MB}MB`)
        continue
      }
    }
    const entry = reactive({
      key: `up-${entrySeq++}`,
      // 原始照片单独留一份：处理失败时退回它，重新处理也从它开始
      // （真正上传的是压过的那一份，见 sourceFile）
      originalFile: file,
      file,
      previewUrl: isImage ? URL.createObjectURL(file) : '',
      // 附件没有缩略图，用后缀当角标（PDF / ZIP / DOCX）
      badge: (fileExt(file.name).replace('.', '') || '文件').toUpperCase().slice(0, 5),
      name: file.name,
      token: '',
      uploading: true,
      percent: null,
      error: '',
      // 白化为 null 表示这张没提亮：策略是 off，或者服务端没处理成功
      whitening: false,
      whitenCandidate: null,
      // 处理前压过的那一份：切回「原图」时传它，别把 5MB 的原始照片再传一遍
      sourceFile: null,
      useWhiten: false
    })
    draft[question.id].push(entry)
    created.push(entry)
  }

  // 处理好一张传一张，但两两并行：处理是服务端的 CPU 活儿，十几张一起塞进去
  // 只会互相拖慢；完全串行又要排队等，手机上一次选三张就能明显感觉到
  const queue = created.slice()
  await Promise.all(
    Array.from({ length: Math.min(2, queue.length) }, async () => {
      for (let entry = queue.shift(); entry; entry = queue.shift()) {
        if (isImage && whitenModeOf(question) !== 'off') await applyWhiten(entry)
        await uploadEntry(question, entry)
      }
    })
  )
}

/**
 * 提亮这张图
 *
 * **先在本机压小再送去处理**：手机原图 5~8MB，整张往返两趟要十几秒；压到 1MB
 * 上下再传，服务端的解码和算法也快得多。压过的图带 __compressed 标记，上传那步
 * 不会重复解码。
 *
 * 失败就什么都不做（whitenCandidate 保持 null），继续传原图 —— 美化不能挡路。
 * force 模式下也不额外提示：提交人没有别的选择，报个错只是徒增焦虑。
 */
async function applyWhiten(entry) {
  entry.whitening = true
  entry.percent = null
  try {
    const source = await compressImage(entry.originalFile)
    entry.sourceFile = source
    entry.file = source
    // 处理阶段也报进度：送图这一段是实打实的传输，服务端算的时候没有进度可报
    entry.percent = 0
    const whitened = await whitenFile(source, 'normal', (loaded, total) => {
      entry.percent = total ? Math.min(100, Math.round((loaded / total) * 100)) : null
    })
    if (!whitened) return
    entry.whitenCandidate = whitened
    entry.useWhiten = true
    entry.file = whitened
    if (entry.previewUrl) URL.revokeObjectURL(entry.previewUrl)
    entry.previewUrl = URL.createObjectURL(whitened)
  } finally {
    entry.whitening = false
    // 交给上传那一段重新从 0 数
    entry.percent = null
  }
}

/** 切「提亮 / 原图」：换了文件就必须重传，token 绑的是已经落到服务端那一份 */
async function onWhitenChange(question, entry, use) {
  // 切回「原图」用的是压过的那一份：原始 5MB 的原图再传一遍纯属浪费
  const next = use ? entry.whitenCandidate : (entry.sourceFile || entry.originalFile)
  if (!next) return
  entry.file = next
  if (entry.previewUrl) URL.revokeObjectURL(entry.previewUrl)
  entry.previewUrl = URL.createObjectURL(next)
  entry.token = ''
  await uploadEntry(question, entry)
}

async function uploadEntry(question, entry) {
  entry.uploading = true
  entry.percent = null
  entry.error = ''
  const isImage = question.qtype === 'image'
  try {
    let file = entry.file
    if (isImage) {
      // 压缩是优化：失败会退回原文件（见 imageCompress.js）。已经压过的（处理前
      // 压的那一份）跳过，别为同一张图再解一次码、再糊一遍
      file = file.__compressed ? file : await compressImage(entry.file)
      if (file.size > IMAGE_MAX_MB * 1024 * 1024) {
        entry.error = `图片超过 ${IMAGE_MAX_MB}MB，请换一张`
        return
      }
      entry.file = file
    } else if (file.size > FILE_MAX_MB * 1024 * 1024) {
      entry.error = `附件超过 ${FILE_MAX_MB}MB，请换一个`
      return
    }
    // kind 交给后端选白名单和大小上限：图片题和附件题的限制不一样
    const res = await uploadCollectionFile(
      props.collection.id,
      file,
      (loaded, total) => {
        entry.percent = total ? Math.min(100, Math.round((loaded / total) * 100)) : null
      },
      props.studentNo,
      question.qtype
    )
    entry.token = res.token
    entry.name = res.name || entry.name
  } catch (e) {
    entry.error = errText(e, '上传失败，请重试')
  } finally {
    entry.uploading = false
  }
}

function retryUpload(question, entry) {
  if (!entry.file) return
  uploadEntry(question, entry)
}

function removeFile(question, index) {
  const [entry] = draft[question.id].splice(index, 1)
  if (entry?.previewUrl) URL.revokeObjectURL(entry.previewUrl)
}

// ---------- 校验与提交 ----------

function isEmpty(question, value) {
  if (question.qtype === 'multiple') return !value.length
  if (question.qtype === 'confirm') return !value
  if (UPLOAD_TYPES.has(question.qtype)) return !value.length
  if (question.qtype === 'rating' || question.qtype === 'single') return value == null || value === ''
  return !String(value || '').trim()
}

function buildAnswers() {
  const answers = []
  for (const question of props.collection.questions) {
    const value = draft[question.id]
    if (isEmpty(question, value)) continue
    if (question.qtype === 'confirm') {
      answers.push({ question_id: question.id, choices: value ? [0] : [] })
    } else if (question.qtype === 'single' || question.qtype === 'multiple') {
      answers.push({
        question_id: question.id,
        choices: (Array.isArray(value) ? [...value] : [value]).sort((a, b) => a - b)
      })
    } else if (UPLOAD_TYPES.has(question.qtype)) {
      answers.push({
        question_id: question.id,
        files: value.map((entry) => entry.token)
      })
    } else if (question.qtype === 'rating') {
      answers.push({ question_id: question.id, rating: Number(value) })
    } else {
      answers.push({ question_id: question.id, text: String(value).trim() })
    }
  }
  return answers
}

async function handleSubmit() {
  if (props.submitting) return
  const questions = props.collection.questions || []

  for (let index = 0; index < questions.length; index += 1) {
    const question = questions[index]
    const value = draft[question.id]
    if (!question.required) continue
    if (isEmpty(question, value)) {
      return ElMessage.warning(`第 ${index + 1} 题是必答题，还没填写`)
    }
  }

  // 图片/附件必须先传出 token；有还在传或失败的，整卷先别交
  for (let index = 0; index < questions.length; index += 1) {
    const question = questions[index]
    if (!UPLOAD_TYPES.has(question.qtype)) continue
    const entries = draft[question.id]
    const thing = question.qtype === 'image' ? '图片' : '附件'
    if (entries.some((entry) => entry.uploading)) {
      return ElMessage.warning(`第 ${index + 1} 题的${thing}还在上传，请稍候`)
    }
    if (entries.some((entry) => !entry.token)) {
      return ElMessage.warning(`第 ${index + 1} 题有${thing}没上传成功，请重试或移除`)
    }
  }

  for (let index = 0; index < questions.length; index += 1) {
    const question = questions[index]
    if (question.qtype === 'multiple' && draft[question.id].length > (question.max_choices || 0)) {
      return ElMessage.warning(`第 ${index + 1} 题最多选 ${question.max_choices} 项`)
    }
    if (question.qtype === 'short_text' || question.qtype === 'long_text') {
      const limit = question.text_limit || TEXT_LIMITS[question.qtype]
      if (String(draft[question.id] || '').length > limit) {
        return ElMessage.warning(`第 ${index + 1} 题最多 ${limit} 字`)
      }
    }
  }

  const answers = buildAnswers()
  if (!answers.length) return ElMessage.warning('至少填写一道题')

  const quota = props.collection.submit_quota || 1
  const nth = (props.collection.my_submitted_count || 0) + 1
  const owner = props.proxyName ? `${props.proxyName}的` : '你的'
  const withdrawTip = props.collection.allow_withdraw
    ? '发起人允许撤回，提交后可以在本页撤回。'
    : '提交后不能修改。'
  try {
    await ElMessageBox.confirm(
      quota > 1
        ? `这是${owner}第 ${nth} 份答卷，每人最多 ${quota} 份。${withdrawTip}确定提交吗？`
        : `每人只能填 1 份。${withdrawTip}确定提交吗？`,
      '提交确认',
      { type: 'warning', confirmButtonText: '确定提交', cancelButtonText: '再检查一下' }
    )
  } catch {
    return
  }

  // 确认框开着的时候可能上一次已经交出去了（同一人还能交多份的情形），
  // 这里必须再查一次，否则连点会多交一份。交完 props.submitting 会复位，
  // 真要交第二份照样点得动，不挡正常的多次提交
  if (props.submitting) return
  emit('submit', answers)
}
</script>

<style scoped>
.cb-q {
  margin-bottom: 20px;
  padding-bottom: 16px;
  border-bottom: 1px dashed var(--el-border-color-lighter);
}

.cb-q:last-of-type {
  border-bottom: none;
}

.cb-q-title {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-bottom: 8px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.cb-sub {
  font-size: 12px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
  line-height: 1.6;
}

.cb-letter {
  display: inline-block;
  min-width: 1.5em;
}

.cb-q :deep(.el-radio-group),
.cb-q :deep(.el-checkbox-group) {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
}

/* 评分是横排按钮，不跟着上面的纵向排列 */
.cb-q :deep(.el-radio-group.cb-rating) {
  flex-direction: row;
  flex-wrap: wrap;
  gap: 0;
}

.cb-images {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}

.cb-image {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  max-width: 460px;
  padding: 6px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}

.cb-thumb {
  width: 54px;
  height: 54px;
  flex: none;
  object-fit: cover;
  border-radius: 4px;
  background: var(--el-fill-color-light);
}

/* 缩略图点一下放大看效果，给个手型 */
.el-image.cb-thumb {
  cursor: zoom-in;
}

/* 处理开关 + 说明同一行 */
.cb-whiten-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 4px;
}

.cb-whiten-hint {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  cursor: help;
}

/* 附件没有缩略图：同一个 54×54 的方块里写后缀，和图片列表对齐 */
.cb-file-badge {
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
  letter-spacing: 0.5px;
}

.cb-image-info {
  flex: 1;
  min-width: 0;
}

.cb-image-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
}

.cb-error {
  font-size: 12px;
  color: var(--el-color-danger);
}

.cb-hint {
  margin: 4px 0 16px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  line-height: 1.6;
}

.cb-actions {
  display: flex;
  justify-content: center;
  padding-top: 8px;
}
</style>
