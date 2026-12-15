import assert from 'node:assert/strict'
import { appendMaterial, appendCertificateMaterials } from '../src/utils/scanOriginal.js'

const raw = new File(['original bytes'], 'camera.png', { type: 'image/png' })
const processed = new File(['processed bytes'], 'scan.jpg', { type: 'image/jpeg' })
processed.__scanOriginal = raw
const form = new FormData()
appendMaterial(form, 'proof', processed, 'proof_original')
assert.equal(await form.get('proof').text(), 'processed bytes')
assert.equal(await form.get('proof_original').text(), 'original bytes')
const plain = new FormData()
appendMaterial(plain, 'proof', raw, 'proof_original')
assert.equal(plain.has('proof_original'), false)
const multiple = new FormData()
appendCertificateMaterials(multiple, [new File(['pdf'], 'document.pdf'), processed])
assert.equal(multiple.getAll('attachments').length, 2)
assert.deepEqual(multiple.getAll('attachment_original_indexes'), ['1'])
assert.equal(await multiple.get('attachment_originals').text(), 'original bytes')
console.log('原图传输检查通过：仅处理确认后携带副本，普通上传不重复，多附件按下标配对')
