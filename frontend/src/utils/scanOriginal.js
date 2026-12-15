/** 仅办件使用。扫描选择记录在 File 上，普通压缩、原图回退不产生副本。 */
export function appendMaterial(form, field, file, originalField) {
  form.append(field, file)
  if (file.__scanOriginal) form.append(originalField, file.__scanOriginal)
}

export function appendCertificateMaterials(form, files = []) {
  files.forEach((file, index) => {
    form.append('attachments', file)
    if (file.__scanOriginal) {
      form.append('attachment_originals', file.__scanOriginal)
      form.append('attachment_original_indexes', String(index))
    }
  })
}
