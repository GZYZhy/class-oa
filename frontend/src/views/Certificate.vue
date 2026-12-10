<template>
  <div>
    <div class="page-card" v-loading="loading">
      <ServiceIntro
        intro="开具在读证明、实习介绍信等文书。"
        deadline="7 个工作日（仅供参考）"
        notice="提交前请先与班委联系。"
        submitted="依据/范本，PDF / 图片 / Word / 压缩包，单个 ≤50MB，最多 5 个，选填（可后补）"
        finished="班委上传的成品（PDF / 压缩包），多份可打包下载，审批后可取"
      />

      <el-tabs v-model="activeTab">
        <!-- ============ 申请开具 ============ -->
        <el-tab-pane :label="editingId ? '修改申请' : '申请开具'" name="apply">
          <!-- 修改这条申请时把表单预填成它的内容，提交走 PUT 覆盖原记录 -->
          <div v-if="editingId" class="edit-hint">
            正在修改申请，未重新上传的附件保持不变。
          </div>

          <el-form ref="formRef" :model="form" :rules="rules" label-width="110px" style="max-width: 640px;">
            <el-form-item label="证明标题" prop="title">
              <el-input v-model="form.title" placeholder="如：在读证明 / 实习介绍信" maxlength="200" />
            </el-form-item>
            <el-form-item label="收文单位" prop="recipient">
              <el-input v-model="form.recipient" placeholder="请填写收文单位全称" maxlength="200" />
            </el-form-item>
            <el-form-item label="证明正文" prop="content">
              <el-input
                v-model="form.content"
                type="textarea"
                :rows="5"
                placeholder="请写明需要证明的具体内容"
                maxlength="3000"
                show-word-limit
              />
            </el-form-item>
            <el-form-item label="其他要求">
              <el-input
                v-model="form.extra_request"
                type="textarea"
                :rows="3"
                placeholder="如份数、格式、特殊抬头要求等（选填）"
                maxlength="1000"
                show-word-limit
              />
            </el-form-item>
            <!-- 同请假页：附件不在 form 上，所以不能给 el-form-item 加 required ——
                 它会额外追一条读 form.attachments 的必填规则，选好文件也提交不了。
                 依据本身是选填：实在没有可以先交申请，之后由管理员补录 -->
            <el-form-item prop="attachments">
              <template #label>依据/范本</template>
              <el-upload
                ref="uploadRef"
                :auto-upload="false"
                :limit="MAX_FILES"
                :on-change="handleFileChange"
                :on-remove="handleFileRemove"
                :on-exceed="handleFileExceed"
                :file-list="fileList"
                accept=".pdf,.jpg,.jpeg,.png,.gif,.bmp,.webp,.doc,.docx,.zip,.rar,.7z"
                multiple
              >
                <el-button type="primary" plain>
                  <el-icon><Upload /></el-icon>
                  选择文件
                </el-button>
                <template #tip>
                  <div v-if="editingId" class="el-upload__tip">
                    支持 PDF / 图片 / Word / 压缩包，每个文件不超过 50MB，最多 {{ MAX_FILES }} 个。超过 1MB 的图片会自动压缩；不重选就沿用当前那批
                  </div>
                  <div v-else class="el-upload__tip">
                    支持 PDF / 图片 / Word / 压缩包，每个文件不超过 50MB，最多 {{ MAX_FILES }} 个。超过 1MB 的图片会自动压缩
                  </div>
                  <div v-if="attachmentsWhitening" class="el-upload__tip">
                    正在处理照片（{{ attachmentsWhitening }} 张）…
                  </div>
                  <div
                    v-else-if="attachmentsCount"
                    class="el-upload__tip"
                    style="display: flex; align-items: center; gap: 8px;"
                  >
                    <span>照片已按扫描件处理，请核对效果</span>
                    <el-switch
                      v-model="attachmentsUseWhiten"
                      size="small"
                      inline-prompt
                      active-text="处理"
                      inactive-text="原图"
                      :disabled="submitting"
                      @change="onAttachmentsWhitenChange"
                    />
                    <el-button link type="primary" size="small" @click="openWhitenPreview">
                      看效果
                    </el-button>
                  </div>
                </template>
              </el-upload>
            </el-form-item>
            <el-form-item prop="confirmed" class="confirm-item">
              <el-checkbox v-model="form.confirmed">
                我确认信息真实有效，提交前已与班委联系
              </el-checkbox>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="submitting" @click="handleSubmit">
                {{ editingId ? '保存修改' : '提交申请' }}{{ submitting && uploadProgress ? ` ${uploadProgress}%` : '' }}
              </el-button>
              <el-button v-if="editingId" @click="cancelEdit">取消修改</el-button>
            </el-form-item>
          </el-form>
        </el-tab-pane>

        <!-- ============ 我的申请 ============ -->
        <el-tab-pane label="我的申请" name="mine">
          <el-table :data="list" stripe border style="width: 100%;">
            <el-table-column prop="title" label="证明标题" min-width="180" show-overflow-tooltip align="left" />
            <el-table-column prop="recipient" label="收文单位" min-width="180" show-overflow-tooltip align="left" />
            <el-table-column prop="created_at" label="申请时间" width="160" align="center">
              <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
            </el-table-column>
            <el-table-column label="状态" width="100" align="center">
              <template #default="{ row }">
                <el-tag v-if="row.status === 'pending'" type="warning" size="small">待受理</el-tag>
                <el-tag v-else-if="row.status === 'accepted'" type="primary" size="small">已受理</el-tag>
                <el-tag v-else-if="row.status === 'correcting'" type="warning" size="small">待补正</el-tag>
                <el-tag v-else-if="row.status === 'approved'" type="success" size="small">已通过</el-tag>
                <el-tag v-else-if="row.status === 'rejected'" type="danger" size="small">已驳回</el-tag>
                <el-tag v-else-if="row.status === 'revoked'" type="info" size="small">已撤销</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" min-width="340" align="center">
              <template #default="{ row }">
                <!-- 一行里并排好几个 link 按钮，套一层 flex 统一基线：下拉按钮和普通
                     按钮的行高差一点，不套的时候「查看依据」会比「下载证明」错开 -->
                <div class="cert-actions">
                  <!-- 依据/范本最多 5 个（管理员还能后补）：只有一个就直接开，多个列出来挑 -->
                  <template v-if="row.attachments?.length === 1">
                    <el-button
                      type="primary"
                      link
                      size="small"
                      @click="viewAttachment(row, 0)"
                    >
                      查看依据
                    </el-button>
                  </template>
                  <el-dropdown v-else-if="row.attachments?.length > 1" trigger="click">
                    <el-button type="primary" link size="small">
                      查看依据（{{ row.attachments.length }}）
                    </el-button>
                    <template #dropdown>
                      <el-dropdown-menu>
                        <el-dropdown-item
                          v-for="(item, i) in row.attachments"
                          :key="i"
                          @click="viewAttachment(row, i)"
                        >
                          {{ item.name }}
                        </el-dropdown-item>
                      </el-dropdown-menu>
                    </template>
                  </el-dropdown>
                  <!-- 多个附件时给个整包：交上去的东西自己也留个底，转给别人看也方便 -->
                  <el-button
                    v-if="row.attachments?.length > 1"
                    type="primary"
                    link
                    size="small"
                    :loading="isDownloading(`cert-zip-${row.id}`)"
                    @click="downloadAttachmentsZip(row)"
                  >
                    {{ isDownloading(`cert-zip-${row.id}`) && downloadPercent
                      ? `${downloadPercent}%` : '打包下载' }}
                  </el-button>
                  <template v-if="row.status === 'approved'">
                    <!-- 成品默认**打开预览**：先看一眼是不是这张，再决定要不要落盘。
                         下载入口在预览弹窗里，那里带 download=1，日志分开记 -->
                    <el-button
                      v-if="row.results?.length === 1"
                      type="success"
                      link
                      size="small"
                      @click="openResultViewer(row, 0)"
                    >
                      查看证明
                    </el-button>
                    <el-dropdown
                      v-else-if="row.results?.length > 1"
                      trigger="click"
                    >
                      <el-button type="success" link size="small">
                        查看证明（{{ row.results.length }}）
                      </el-button>
                      <template #dropdown>
                        <el-dropdown-menu>
                          <el-dropdown-item
                            v-for="item in row.results"
                            :key="item.index"
                            @click="openResultViewer(row, item.index)"
                          >
                            {{ item.name }}
                          </el-dropdown-item>
                          <el-dropdown-item divided @click="downloadResultsZip(row)">
                            打包下载
                          </el-dropdown-item>
                        </el-dropdown-menu>
                      </template>
                    </el-dropdown>
                    <el-button
                      v-if="row.results?.length > 1"
                      type="success"
                      link
                      size="small"
                      :loading="isDownloading(`cert-zip-${row.id}`)"
                      @click="downloadResultsZip(row)"
                    >
                      {{ isDownloading(`cert-zip-${row.id}`) && downloadPercent
                        ? `${downloadPercent}%` : '打包下载证明' }}
                    </el-button>
                    <span
                      v-if="!row.results?.length"
                      style="color: #e6a23c; font-size: 12px;"
                    >
                      成品上传中…
                    </span>
                  </template>
                  <template v-if="row.status === 'rejected' && row.reject_reason">
                    <el-tooltip :content="row.reject_reason" placement="top">
                      <span style="color: #f56c6c; font-size: 12px; cursor: help;">驳回原因</span>
                    </el-tooltip>
                  </template>
                  <!-- 退回补正的理由是让申请人照办的话，得看得见才补得对 -->
                  <el-tooltip
                    v-if="row.status === 'correcting' && row.correction_reason"
                    :content="row.correction_reason"
                    placement="top"
                  >
                    <span style="color: #e6a23c; font-size: 12px; cursor: help;">补正说明</span>
                  </el-tooltip>
                  <!-- 待受理、待补正都能改；撤只有待受理能撤（受理过的要撤得找班委先撤回受理） -->
                  <el-button
                    v-if="row.status === 'pending' || row.status === 'correcting'"
                    type="warning"
                    link
                    size="small"
                    @click="startEdit(row)"
                  >
                    修改
                  </el-button>
                  <el-button
                    v-if="row.status === 'pending'"
                    type="danger"
                    link
                    size="small"
                    @click="handleDelete(row)"
                  >
                    撤销
                  </el-button>
                </div>
              </template>
            </el-table-column>
          </el-table>
          <el-empty v-if="!list.length" description="暂无申请记录" style="margin-top: 20px;" />
        </el-tab-pane>
      </el-tabs>
    </div>

    <!-- 附件预览弹框：预览记「查看」，弹窗里的下载带 download=1 再记一笔「下载」 -->
    <FileViewer
      v-model="attachmentViewerVisible"
      :file-url="attachmentFileUrl"
      :download-url="attachmentFileUrl + '?download=1'"
      :file-name="attachmentFileName"
      title="依据/范本附件"
    />

    <!-- 成品预览：预览走 inline（记「查看」），弹窗里的下载带 download=1（记「下载」） -->
    <FileViewer
      v-model="resultViewer.visible"
      :file-url="resultViewer.url"
      :download-url="resultViewer.downloadUrl"
      :file-name="resultViewer.fileName"
      title="成品证明"
    />

    <!-- 扫描件处理前后对比：整批用同一个档位，看一张就够判断 -->
    <WhitenPreviewDialog v-model="preview.visible" :items="preview.items" />
  </div>
</template>

<script setup>
import { useUnsavedChanges } from '@/composables/useUnsavedChanges'
import { ref, reactive, computed, onMounted } from 'vue'
import { syncRecordTab } from '@/composables/recordTab'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Upload } from '@element-plus/icons-vue'
import {
  getMyCertificates,
  submitCertificate,
  updateCertificate,
  deleteCertificate
} from '@/api/certificate'
import { formatDateTime, formatFileSize } from '@/utils/format'
import { compressImage } from '@/utils/imageCompress'
import { enhanceFile, shouldWhitenPhoto } from '@/utils/imageWhiten'
import WhitenPreviewDialog from '@/components/WhitenPreviewDialog.vue'
import { blobErrorDetail, downloadFile, canPreviewFile } from '@/utils/download'
import { useDownloadProgress } from '@/composables/useDownloadProgress'
import FileViewer from '@/components/FileViewer.vue'
import ServiceIntro from '@/components/ServiceIntro.vue'

const activeTab = ref('apply')
// 从站内信 / 办件空间的「详情」进来时带 ?tab=record，直接落在记录页签
syncRecordTab(activeTab, 'mine')
const loading = ref(false)
const submitting = ref(false)
const uploadProgress = ref(0)
// 下载成品证明的进度（同一时间只跑一个）
const { percent: downloadPercent, isDownloading, run: runDownload } = useDownloadProgress()
const list = ref([])
const formRef = ref(null)
const uploadRef = ref(null)
// 正在修改的那条记录（null = 新建）。改完走 PUT 覆盖原记录，不会又多出一条
const editingId = ref(null)

const form = reactive({
  title: '',
  recipient: '',
  content: '',
  extra_request: '',
  confirmed: false
})

// el-upload 的绑定列表。这里**不往里写**：它是单向绑定，内部增删不会回写这个 ref，
// 我们回写又会触发它内部的 watch 重建条目（压缩替换过的 raw 会丢）。它只在
// resetForm 时被置空一次，用来把内部列表一起清掉
const fileList = ref([])
/**
 * 附件的处理状态，按 el-upload 的 uid 记
 *
 * 不往 UploadFile 上挂 __whitenCandidate 这类属性：el-upload 在 file-list 变化、
 * 重新渲染时会换掉对象，挂在对象上的东西跟着丢 —— 表现就是「看效果」说没有可
 * 对比的图片、按钮行忽隐忽现。uid 由 el-upload 生成且稳定，拿它当键。
 *
 * { origin, candidate, useWhiten, current }
 *   origin    选进来的原图（切回原图时拿它重压）
 *   candidate 扫描件处理的结果，失败为 null
 *   useWhiten 这一份用不用处理版
 *   current   当前该提交的那一份
 */
const attachmentState = ref(new Map())
// 手上有几个附件。不用 selectedFiles.length：那个要等压缩任务落地才准
const attachmentsCount = computed(() => attachmentState.value.size)
// 实际提交用的 File 对象数组（顺序即选择顺序）
const selectedFiles = ref([])
// 份数上限，与后端 certificates.MAX_ATTACHMENTS 对齐
const MAX_FILES = 5
// 还没落地的图片压缩任务；提交前要等它们（提亮也串在这条链上）
const compressTasks = ref([])

// 证据/范本多是盖章的彩色材料，所以整批统一用 preserve 提亮；开关一关就全部用原图
const attachmentsUseWhiten = ref(true)
// 正在提亮的文件数，>0 时提示「正在提亮」
const attachmentsWhitening = ref(0)
// 对比弹窗：多张时攒成列表，弹窗里翻页看
const preview = reactive({ visible: false, items: [] })

const validateConfirmed = (_rule, _value, callback) => {
  if (!form.confirmed) callback(new Error('请勾选确认'))
  else callback()
}

const { markSaved } = useUnsavedChanges(() => ({
  ...form,
  files: selectedFiles.value.map((file) => [file.name, file.size])
}))

const rules = {
  title: [{ required: true, message: '请填写证明标题', trigger: 'blur' }],
  recipient: [{ required: true, message: '请填写收文单位', trigger: 'blur' }],
  content: [{ required: true, message: '请填写证明正文', trigger: 'blur' }],
  confirmed: [{ validator: validateConfirmed, trigger: 'change' }]
}

/** 附件状态 → 待提交的 File 数组（顺序即加入顺序） */
function syncSelected() {
  selectedFiles.value = [...attachmentState.value.values()]
    .map((state) => state.current)
    .filter(Boolean)
}

function handleFileChange(file) {
  if (!file.raw) return
  const state = {
    origin: file.raw,
    candidate: null,
    useWhiten: attachmentsUseWhiten.value,
    current: file.raw
  }
  attachmentState.value.set(file.uid, state)
  syncSelected()

  // 图片附件先裁边处理再压小（PDF / Word / 压缩包原样，规则见 utils/imageCompress.js）。
  // 任务挂在 compressTasks 上，提交前会等它。别再往 file 上挂 —— 见 attachmentState 的注释
  const task = (async () => {
    // 依据/范本用 normal 压到纸色；纸面带明显颜色时服务端会自动降级 preserve，
    // 所以彩色表单不会整片洗白。只有行驶证固定 preserve（见 EvPass）
    if (shouldWhitenPhoto(state.origin)) {
      attachmentsWhitening.value += 1
      try {
        const processed = await enhanceFile(state.origin, 'normal')
        if (processed) {
          state.candidate = processed
          state.current = state.useWhiten ? processed : state.origin
        }
      } finally {
        attachmentsWhitening.value -= 1
      }
    }
    const compressed = await compressImage(state.current)
    state.current = compressed
    syncSelected()
    if (compressed.size > 50 * 1024 * 1024) {
      ElMessage.error(`文件「${file.name}」超过 50MB`)
      // 交给 el-upload 自己删：它会回调 on-remove，状态跟着清
      uploadRef.value?.handleRemove(file)
    }
  })()
  compressTasks.value.push(task)
}

function handleFileRemove(file) {
  attachmentState.value.delete(file.uid)
  syncSelected()
}

/** 整批切「处理 / 原图」：每个文件重新压一遍，提交前 await 的就是这批新任务 */
async function onAttachmentsWhitenChange() {
  const tasks = []
  for (const state of attachmentState.value.values()) {
    state.useWhiten = attachmentsUseWhiten.value
    // 处理失败的（candidate 为 null）没有第二份可切，保持原样
    if (!state.candidate) continue
    tasks.push(
      (async () => {
        state.current = await compressImage(state.useWhiten ? state.candidate : state.origin)
        syncSelected()
      })()
    )
  }
  compressTasks.value.push(...tasks)
  await Promise.all(tasks)
}

/** 预览对比：把所有处理过的图都攒起来（PDF / Word 没有可比的画面） */
function openWhitenPreview() {
  const items = [...attachmentState.value.values()]
    .filter((item) => item.candidate)
    .map((item) => ({ origin: item.origin, whitened: item.candidate }))
  if (!items.length) {
    ElMessage.info(
      attachmentsWhitening.value ? '照片还在处理，稍后再看效果' : '这一批暂时没有可比对的处理结果'
    )
    return
  }
  preview.items = items
  preview.visible = true
}

/** 超出份数上限时 el-upload 只会静默不接，得自己说一句 */
function handleFileExceed() {
  ElMessage.warning(`最多上传 ${MAX_FILES} 个文件`)
}

/** 清空表单，回到「新建」状态 */
function resetForm() {
  form.title = ''
  form.recipient = ''
  form.content = ''
  form.extra_request = ''
  form.confirmed = false
  fileList.value = []
  selectedFiles.value = []
  compressTasks.value = []
  attachmentState.value.clear()
  attachmentsUseWhiten.value = true
  attachmentsWhitening.value = 0
  editingId.value = null
  uploadRef.value?.clearFiles()
  markSaved()
}

/** 修改：把这条记录预填进表单并切回申请那一栏 */
function startEdit(row) {
  editingId.value = row.id
  form.title = row.title
  form.recipient = row.recipient
  form.content = row.content
  form.extra_request = row.extra_request || ''
  // 附件不预填（拿不到原来的 File 对象），不重选后端就沿用原来那批
  fileList.value = []
  selectedFiles.value = []
  compressTasks.value = []
  attachmentState.value.clear()
  // 「信息真实有效、已与班委联系」是每次提交都要认一遍的话，不替申请人预勾
  form.confirmed = false
  uploadRef.value?.clearFiles()
  activeTab.value = 'apply'
  formRef.value?.clearValidate()
  markSaved()
}

function cancelEdit() {
  resetForm()
  activeTab.value = 'mine'
}

// 提交 / 保存修改
async function handleSubmit() {
  // 连点保护：这一次没回来之前再点一律丢掉（开证明可以开多张，交完还能再提）
  if (submitting.value) return
  if (!formRef.value) return
  submitting.value = true
  uploadProgress.value = 0
  try {
    // 刚选的图可能还在压：等它们落地再校验、再取文件，别把原图或空列表交上去
    await Promise.all(compressTasks.value)
    try {
      await formRef.value.validate()
    } catch {
      return
    }

    const data = {
      title: form.title.trim(),
      recipient: form.recipient.trim(),
      content: form.content.trim(),
      extra_request: form.extra_request.trim(),
      files: selectedFiles.value
    }
    const onProgress = (loaded, total) => {
      uploadProgress.value = total ? Math.round((loaded / total) * 100) : 0
    }

    if (editingId.value) {
      await updateCertificate(editingId.value, data, onProgress)
      ElMessage.success('已保存修改')
    } else {
      await submitCertificate(data, onProgress)
      ElMessage.success('提交成功，等待管理员审核')
    }
    activeTab.value = 'mine'
    fetchList()
    resetForm()
  } catch (e) {
    ElMessage.error('提交失败：' + (e.response?.data?.detail || e.message))
  } finally {
    submitting.value = false
  }
}

/** 撤销：只有待受理能撤，撤了就真删掉了（连附件） */
function handleDelete(row) {
  ElMessageBox.confirm(
    '撤销后这条申请和附件都会被删掉，不能恢复。',
    '撤销申请',
    { confirmButtonText: '撤销', cancelButtonText: '再想想', type: 'warning' }
  ).then(async () => {
    try {
      await deleteCertificate(row.id)
      ElMessage.success('已撤销')
      // 撤的正好是正在改的那条，就别让表单还停在「修改」上
      if (editingId.value === row.id) resetForm()
      fetchList()
    } catch (e) {
      ElMessage.error(e?.response?.data?.detail || '撤销失败')
    }
  }).catch(() => {})
}

// 附件预览
const attachmentViewerVisible = ref(false)
const attachmentFileUrl = ref('')
const attachmentFileName = ref('')
const _currentRow = ref(null)
const _currentIndex = ref(0)

/**
 * 看依据/范本。压缩包同样不能预览，直接下载 —— 依据里整包扫描件比成品更常见
 */
function viewAttachment(row, index) {
  if (!row.attachments?.length) return
  _currentRow.value = row
  _currentIndex.value = index
  const item = row.attachments[index]
  if (!canPreviewFile(item?.name)) {
    downloadAttachment(row, index, item?.name)
    return
  }
  attachmentFileUrl.value = `/api/certificates/${row.id}/attachment/${index}`
  attachmentFileName.value = item.name
  attachmentViewerVisible.value = true
}

/** 单份依据直接落盘 */
async function downloadAttachment(row, index, name) {
  try {
    await runDownload(`cert-att-${row.id}-${index}`, (onProgress) =>
      downloadFile(
        `/api/certificates/${row.id}/attachment/${index}?download=1`,
        name || `${row.title || '证明'}_依据`,
        onProgress
      )
    )
  } catch (e) {
    ElMessage.error(await blobErrorDetail(e, '下载失败'))
  }
}

// 成品预览：预览走 inline（后端记「查看」），弹窗里的下载带 download=1（记「下载」）
const resultViewer = reactive({
  visible: false,
  url: '',
  downloadUrl: '',
  fileName: ''
})

/**
 * 打开第 index 份成品
 *
 * PDF、图片这类能看才开预览；成品是压缩包（zip/rar/7z，整包扫描件常这么交）
 * 时预览框里只会写「不支持」，纯属多一步，直接下载。
 */
function openResultViewer(row, index = 0) {
  const item = row.results?.[index]
  const name = item?.name || `证明_${row.title || ''}.pdf`
  if (!canPreviewFile(name)) {
    downloadResult(row, index, name)
    return
  }
  const base = `/api/certificates/${row.id}/result/${index}`
  resultViewer.url = base
  resultViewer.downloadUrl = `${base}?download=1`
  resultViewer.fileName = name
  resultViewer.visible = true
}

/** 单份成品直接落盘（不可预览时走这里，与预览框里的下载同一口径） */
async function downloadResult(row, index, name) {
  try {
    await runDownload(`cert-${row.id}-${index}`, (onProgress) =>
      downloadFile(
        `/api/certificates/${row.id}/result/${index}?download=1`,
        name || `${row.title || '证明'}_成品`,
        onProgress
      )
    )
  } catch (e) {
    ElMessage.error(await blobErrorDetail(e, '下载失败'))
  }
}

/** 多份成品打成一个 zip（包里的 PDF 后端逐份盖水印） */
async function downloadResultsZip(row) {
  try {
    await runDownload(`cert-zip-${row.id}`, (onProgress) =>
      downloadFile(
        `/api/certificates/${row.id}/results/zip`,
        `${row.title || '证明'}_成品.zip`,
        onProgress
      )
    )
  } catch (e) {
    ElMessage.error(await blobErrorDetail(e))
  }
}

/** 依据/范本一次打包下来（多个附件时才有这个按钮） */
async function downloadAttachmentsZip(row) {
  try {
    await runDownload(`cert-zip-${row.id}`, (onProgress) =>
      downloadFile(
        `/api/certificates/${row.id}/attachments/zip`,
        `${row.title || '证明'}_依据.zip`,
        onProgress
      )
    )
  } catch (e) {
    ElMessage.error(await blobErrorDetail(e))
  }
}

async function fetchList() {
  loading.value = true
  try {
    list.value = await getMyCertificates()
  } catch (e) {
    ElMessage.error('申请记录加载失败')
  } finally {
    loading.value = false
  }
}

onMounted(fetchList)
</script>

<style scoped>
/* 操作列一行多按钮：统一基线、居中，窄屏自动换行 */
.cert-actions {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-wrap: wrap;
  gap: 4px 12px;
}

/* 文件类表单项不能靠 el-form-item 的 required，星号单独画 */
.req-star {
  color: var(--el-color-danger);
  margin-right: 4px;
}

/* 修改模式的提示条。用 Element 的调色板变量，深色模式跟着一起变 */
.edit-hint {
  max-width: 640px;
  margin-bottom: 12px;
  padding: 8px 12px;
  border-radius: 4px;
  background: var(--el-fill-color-light);
  color: var(--el-text-color-regular);
  font-size: 13px;
}

/* 复选框折行：窄屏下长句子能正常换行，勾选框对齐第一行 */
.confirm-item :deep(.el-form-item__content) {
  line-height: 1.5;
}

.confirm-item :deep(.el-checkbox) {
  align-items: flex-start;
  height: auto;
  white-space: normal;
}

.confirm-item :deep(.el-checkbox__input) {
  margin-top: 2px;
}
</style>
