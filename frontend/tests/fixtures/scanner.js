import { createApp, h, reactive, ref } from 'vue'
import ElementPlus, { ElDialog } from 'element-plus'
import 'element-plus/dist/index.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import '../../src/styles/main.css'
import DocumentScanDialog from '../../src/components/DocumentScanDialog.vue'
import ScanPreparationNotice from '../../src/components/ScanPreparationNotice.vue'
import HeaderAvatar from '../../src/components/HeaderAvatar.vue'
import CollectBallot from '../../src/components/CollectBallot.vue'
import CollectionCreateDialog from '../../src/components/CollectionCreateDialog.vue'
import FileViewer from '../../src/components/FileViewer.vue'
import { uploadPreview, previewUploadFile, closeUploadPreview } from '../../src/utils/uploadPreview'
import { requestDocumentScan, scanRequest, scanPreparation, cancelDocumentScans } from '../../src/utils/documentScan'

const info = reactive({ student_no: 'test', name: '演示同学', qq_avatar: '/__avatar/qq', avatar: '/__avatar/photo' })
window.avatarInfo = info
const creator = ref(null)
const collection = reactive({ id: 1, title: '上传验证', questions: [
  { id: 1, title: '开启扫描', qtype: 'image', max_files: 3, whiten_mode: 'prompt', required: false },
  { id: 2, title: '正常上传', qtype: 'image', max_files: 3, whiten_mode: 'off', required: false }
] })
const showBallot = ref(false)
const ballotStudentNo = ref('')
const ballotKey = ref(0)
const ballot = () => h(CollectBallot, { key: ballotKey.value, collection, studentNo: ballotStudentNo.value })
createApp({ render: () => h('main', [
  h(HeaderAvatar, { info }),
  h(CollectionCreateDialog, { ref: creator }),
  showBallot.value ? (ballotStudentNo.value
    ? h(ElDialog, { modelValue: true, title: '补录验证', appendToBody: true }, { default: ballot })
    : ballot()) : null,
  scanPreparation.value ? h(ScanPreparationNotice, { key: scanPreparation.value.id, preparation: scanPreparation.value }) : null,
  uploadPreview.value ? h(FileViewer, { key: uploadPreview.value.url, modelValue: true, fileUrl: uploadPreview.value.url,
    fileName: uploadPreview.value.name, showDownload: false, 'onUpdate:modelValue': value => { if (!value) closeUploadPreview() } }) : null,
  scanRequest.value ? h(DocumentScanDialog, { key: scanRequest.value.id, job: scanRequest.value }) : null
]) }).use(ElementPlus).mount('#app')

window.startScanTest = async () => {
  const canvas = document.createElement('canvas')
  canvas.width = 3000; canvas.height = 4000
  const ctx = canvas.getContext('2d')
  ctx.fillStyle = '#46677e'; ctx.fillRect(0, 0, 3000, 4000)
  ctx.fillStyle = '#fff'; ctx.fillRect(300, 400, 2400, 3200)
  ctx.fillStyle = '#222'; ctx.font = '100px sans-serif'
  ctx.fillText('材料扫描示例', 600, 900)
  for (let i = 0; i < 8; i++) ctx.fillText(`第 ${i + 1} 项：请核对材料内容`, 600, 1400 + i * 220)
  const file = new File([await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg'))], window.prepareName || (window.slowScan ? 'slow-material.jpg' : '演示材料.jpg'), { type: 'image/jpeg' })
  window.scanTestResult = 'pending'
  requestDocumentScan(file, { crop: true }).then(result => {
    // 三种交回：处理后的 File / 原图（同一个 file）/ 取消（null）
    window.scanTestResult = result === null ? 'cancelled'
      : result === file ? 'original'
      : { name: result.name, type: result.type, size: result.size, hasOriginal: !!result.__scanOriginal }
  })
}
window.openCreatorTest = () => creator.value.open()
window.showBallotTest = (studentNo = '') => {
  ballotStudentNo.value = studentNo
  ballotKey.value++
  showBallot.value = true
}
window.cancelScanTest = cancelDocumentScans
window.scanStateTest = () => ({ preparing: !!scanPreparation.value, editing: !!scanRequest.value })
window.previewFileTest = (name, bytes, type = 'text/plain') => previewUploadFile(new File([new Uint8Array(bytes)], name, { type }))
window.fixtureReady = true
