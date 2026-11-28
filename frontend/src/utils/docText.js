/**
 * Word 文档的文字抽取
 *
 * 需求只到「示意」：把正文文字抽出来让人看个大概，不还原字号、行距、分栏、表格
 * 边框和图片 —— 真做排版就得塞字体、量文本框，为一个「看一眼」的预览不值当。
 *
 *   - .docx 是 zip + XML，从 word/document.xml 里按 <w:p> 抽段落、<w:t> 取文字；
 *   - .doc 是 CFB（OLE2）复合文档，从 WordDocument 流里扫出可读文字。
 *
 * 解压走浏览器自带的 DecompressionStream('deflate-raw')，不引第三方库；环境不
 * 支持时抛一句人话，弹框里照样能下载。
 */

const utf8 = new TextDecoder('utf-8')

/** 抽正文。返回段落数组，抽不出内容时抛错（由调用方显示成「预览失败」）。 */
export async function extractWordText(bytes, fileName) {
  const name = (fileName || '').toLowerCase()
  if (name.endsWith('.docx')) return extractDocx(bytes)
  if (name.endsWith('.doc')) return extractDoc(bytes)
  return []
}

// ---- docx ----

async function extractDocx(bytes) {
  const entry = findZipEntry(bytes, 'word/document.xml')
  if (!entry) throw new Error('这个 docx 里没有正文')
  const raw = entry.method === 0 ? entry.data : await inflateRaw(entry.data)
  const paragraphs = xmlToParagraphs(utf8.decode(raw))
  if (!paragraphs.length) throw new Error('这个文档里没有文字内容')
  return paragraphs
}

/**
 * 在 zip 的中央目录里找指定文件。
 * 只读目录、不碰数据，所以用不上解压；返回的 data 仍是压缩过的字节。
 */
function findZipEntry(bytes, target) {
  const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  let eocd = -1
  for (let i = bytes.length - 22; i >= Math.max(0, bytes.length - 65558); i--) {
    if (dv.getUint32(i, true) === 0x06054b50) {
      eocd = i
      break
    }
  }
  if (eocd < 0) throw new Error('文件已损坏，读不到 docx 的目录')

  const count = dv.getUint16(eocd + 10, true)
  let p = dv.getUint32(eocd + 16, true)
  for (let i = 0; i < count; i++) {
    if (dv.getUint32(p, true) !== 0x02014b50) break
    const method = dv.getUint16(p + 10, true)
    const compSize = dv.getUint32(p + 20, true)
    const nameLen = dv.getUint16(p + 28, true)
    const extraLen = dv.getUint16(p + 30, true)
    const commentLen = dv.getUint16(p + 32, true)
    const localOffset = dv.getUint32(p + 42, true)
    const name = utf8.decode(bytes.subarray(p + 46, p + 46 + nameLen))
    if (name === target) {
      // 本地头里的名字/扩展区长度可能和中央目录不同，得以本地头为准
      const lNameLen = dv.getUint16(localOffset + 26, true)
      const lExtraLen = dv.getUint16(localOffset + 28, true)
      const start = localOffset + 30 + lNameLen + lExtraLen
      return { method, data: bytes.subarray(start, start + compSize) }
    }
    p += 46 + nameLen + extraLen + commentLen
  }
  return null
}

async function inflateRaw(data) {
  if (typeof DecompressionStream === 'undefined') {
    throw new Error('当前浏览器不支持在线预览 docx，请下载后查看')
  }
  const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw'))
  return new Uint8Array(await new Response(stream).arrayBuffer())
}

const ENTITIES = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" }

function unescapeXml(s) {
  return s.replace(/&(#x?[0-9a-fA-F]+|amp|lt|gt|quot|apos);/g, (all, code) => {
    if (code[0] === '#') {
      const cp = code[1] === 'x' || code[1] === 'X'
        ? parseInt(code.slice(2), 16)
        : parseInt(code.slice(1), 10)
      return Number.isFinite(cp) ? String.fromCodePoint(cp) : all
    }
    return ENTITIES[code] ?? all
  })
}

/** 段落里的行内文字：<w:t> 是正文，<w:tab/> 是制表符，<w:br/> 是软换行 */
function inlineText(frag) {
  let s = ''
  const re = /<w:t(?:\s[^>]*)?>([\s\S]*?)<\/w:t>|<w:(tab|br|cr)\s*\/>/g
  let m
  while ((m = re.exec(frag))) {
    if (m[1] !== undefined) s += unescapeXml(m[1])
    else if (m[2] === 'tab') s += '\t'
    else s += '\n'
  }
  return s
}

function xmlToParagraphs(xml) {
  const out = []
  // 表格单元格里的段落也是 <w:p>，顺序抽出来就够示意了
  const re = /<w:p(?:\s[^>]*)?>([\s\S]*?)<\/w:p>/g
  let m
  while ((m = re.exec(xml))) {
    const text = inlineText(m[1])
    if (text.trim()) out.push(text)
  }
  return out
}

// ---- doc（Word 97-2003，CFB 复合文档）----

/**
 * 老 doc 的正文有两种存法（UTF-16 或 ANSI）。真正准确的抽法要顺着 FIB 里的
 * piece table 走一遍，那套偏移随 nFib 变，写歪一点整段就错位。预览只要「示意」，
 * 所以这里改成扫连续可读字符：正文是成片出现的，结构区是零散字节，扫一遍足够
 * 拼出能看的内容；万一一个字都扫不出来就报错，让人下载。
 */
function extractDoc(bytes) {
  const stream = readCfbStream(bytes, 'WordDocument')
  if (!stream) throw new Error('不是有效的 Word 文档')
  const paragraphs = scanReadableText(stream)
  if (!paragraphs.length) throw new Error('这份 .doc 里没有抽到文字')
  return paragraphs
}

const utf16le = new TextDecoder('utf-16le')

/** CFB 的扇区从头部之后算起，所以第 id 个扇区的起点是 (id + 1) * 扇区大小 */
function readCfbStream(bytes, wanted) {
  if (bytes.length < 512) return null
  const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  // D0 CF 11 E0 A1 B1 1A E1，按小端读就是这两个 32 位数
  if (dv.getUint32(0, true) !== 0xE011CFD0 || dv.getUint32(4, true) !== 0xE11AB1A1) return null

  const sectorSize = 1 << dv.getUint16(30, true)
  const miniSize = 1 << dv.getUint16(32, true)
  const firstDir = dv.getUint32(48, true)
  const miniCutoff = dv.getUint32(56, true)
  const firstMiniFat = dv.getUint32(60, true)

  const sectorAt = (id) => (id + 1) * sectorSize
  // DIFAT 前 109 项直接写在头部；再多的链式 FAT 表在 Word 文档里基本见不到
  const fatIds = []
  for (let i = 0; i < 109; i++) {
    const id = dv.getUint32(76 + i * 4, true)
    if (id !== 0xFFFFFFFF) fatIds.push(id)
  }
  const fat = []
  for (const id of fatIds) {
    const off = sectorAt(id)
    for (let i = 0; i < sectorSize / 4; i++) fat.push(dv.getUint32(off + i * 4, true))
  }

  const readChain = (start, size) => {
    const out = new Uint8Array(size)
    let id = start
    let written = 0
    while (written < size && id < fat.length && id !== 0xFFFFFFFE && id !== 0xFFFFFFFF) {
      const n = Math.min(sectorSize, size - written)
      out.set(bytes.subarray(sectorAt(id), sectorAt(id) + n), written)
      written += n
      id = fat[id]
    }
    return out
  }

  const readChainAll = (start) => {
    const parts = []
    const seen = new Set()
    let id = start
    while (id < fat.length && id !== 0xFFFFFFFE && id !== 0xFFFFFFFF && !seen.has(id)) {
      seen.add(id)
      parts.push(bytes.subarray(sectorAt(id), sectorAt(id) + sectorSize))
      id = fat[id]
    }
    const out = new Uint8Array(parts.length * sectorSize)
    parts.forEach((p, i) => out.set(p, i * sectorSize))
    return out
  }

  const dir = readChainAll(firstDir)
  let root = null
  let target = null
  for (let off = 0; off + 128 <= dir.length; off += 128) {
    const entry = new DataView(dir.buffer, dir.byteOffset + off, 128)
    const len = entry.getUint16(64, true)
    if (len < 2) continue
    const name = utf16le.decode(dir.subarray(off, off + Math.min(len - 2, 62)))
    const type = entry.getUint8(66)
    if (type === 5) root = { start: entry.getUint32(116, true), size: entry.getUint32(120, true) }
    else if (type === 2 && name === wanted) {
      target = { start: entry.getUint32(116, true), size: entry.getUint32(120, true) }
    }
    if (root && target) break
  }
  if (!target) return null
  if (target.size >= miniCutoff || !root || firstMiniFat === 0xFFFFFFFE) {
    return readChain(target.start, target.size)
  }
  // 小于 4096 字节的流放在 mini stream 里，得先用 mini FAT 找它的扇区
  const miniFatBytes = readChainAll(firstMiniFat)
  const miniFat = new DataView(miniFatBytes.buffer, miniFatBytes.byteOffset, miniFatBytes.byteLength)
  const miniStream = readChain(root.start, root.size)
  const out = new Uint8Array(target.size)
  let id = target.start
  let written = 0
  const guard = new Set()
  while (written < target.size && !guard.has(id) && id * 4 + 4 <= miniFatBytes.length) {
    guard.add(id)
    const n = Math.min(miniSize, target.size - written)
    out.set(miniStream.subarray(id * miniSize, id * miniSize + n), written)
    written += n
    id = miniFat.getUint32(id * 4, true)
  }
  return out
}

const wordChars = /[\p{L}\p{N}]/u

/** 一段字节看起来像不像人写的：得有一定长度，且过半是文字/数字 */
function looksLikeText(s) {
  if (s.length < 6) return false
  let word = 0
  for (const ch of s) if (wordChars.test(ch)) word++
  return word / s.length >= 0.5
}

function scanReadableText(stream) {
  const out = []
  const seen = new Set()
  const push = (s) => {
    const text = s.trim()
    if (text && looksLikeText(text) && !seen.has(text)) {
      seen.add(text)
      out.push(text)
    }
  }

  // UTF-16LE：从一个偶数字节开始扫；有中文的正文几乎都走这条路。
  // 奇偶两种对齐都扫一遍会把同一段文本解成一份正文加一份乱码，所以先按偶数
  // 对齐扫，扫不出东西才换个起始字节再试。
  const scanUtf16 = (offset) => {
    let buf = ''
    for (let i = offset; i + 1 < stream.length; i += 2) {
      const cp = stream[i] | (stream[i + 1] << 8)
      const ok = cp === 9 || cp === 10 || cp === 13 ||
        (cp >= 0x20 && cp !== 0x7f && (cp < 0xd800 || cp > 0xdfff))
      if (ok) buf += String.fromCharCode(cp)
      else {
        if (buf) push(buf)
        buf = ''
      }
    }
    if (buf) push(buf)
  }
  scanUtf16(0)
  if (!out.length) scanUtf16(1)

  // 纯英文的老文档可能是 ANSI（中文版 Word 存的是 CP936）
  if (!out.length) {
    const decoder = pickTextDecoder()
    let buf = []
    const flush = () => {
      if (buf.length >= 6) push(decoder.decode(new Uint8Array(buf)))
      buf = []
    }
    for (const byte of stream) {
      if (byte >= 0x20) buf.push(byte)
      else flush()
    }
    flush()
  }
  return out
}

/** gbk 不是所有环境都认，认不出就退回 latin1（英文文档够用） */
function pickTextDecoder() {
  try {
    return new TextDecoder('gbk')
  } catch {
    return new TextDecoder('latin1')
  }
}
