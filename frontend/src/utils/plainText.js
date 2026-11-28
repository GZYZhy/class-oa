/**
 * 纯文本预览：把 .txt / .md 解成一串字符
 *
 * 只负责解码，不排版 —— 附件里的文本可能是 UTF-8，也可能是 Windows 记事本
 * 存的 GBK（中文版系统导出的 txt 多半是 GBK），认错了整篇就是乱码。
 * 所以先按 UTF-8 严格解，解不动再退 GBK；有 BOM 就按 BOM 来。
 */

/** 只看前 2MB：更大的文件后面那截也不可能有人靠滚动条读完 */
const MAX_BYTES = 2 * 1024 * 1024

export function decodeText(bytes) {
  if (!bytes || !bytes.length) return ''
  const slice = bytes.length > MAX_BYTES ? bytes.subarray(0, MAX_BYTES) : bytes
  // 带 UTF-16 BOM 的文本本来就是一串 0x00，别让下面的二进制判断把它挡了
  const utf16 = slice.length >= 2 &&
    ((slice[0] === 0xff && slice[1] === 0xfe) || (slice[0] === 0xfe && slice[1] === 0xff))
  if (!utf16 && looksBinary(slice)) throw new Error('这不是文本文件，没法预览')
  // 去掉解出来的 BOM 字符，否则正文第一行前面会挂个看不见的方块
  return decode(slice).replace(/^\uFEFF/, '')
}

function decode(bytes) {
  if (bytes.length >= 2 && bytes[0] === 0xff && bytes[1] === 0xfe) {
    return decodeWith('utf-16le', bytes.subarray(2))
  }
  if (bytes.length >= 2 && bytes[0] === 0xfe && bytes[1] === 0xff) {
    return decodeWith('utf-16be', bytes.subarray(2))
  }
  try {
    // fatal：碰到不合法的字节直接抛，说明它不是 UTF-8，得换编码
    return decodeWith('utf-8', bytes, true)
  } catch {
    return decodeWith('gbk', bytes)
  }
}

function decodeWith(label, bytes, fatal = false) {
  try {
    return new TextDecoder(label, { fatal }).decode(bytes)
  } catch (e) {
    // fatal 是探路用的：解不动必须让调用方知道，换编码重来。
    // 这里吞掉的话，外层永远收不到错，GBK 文本就会一直显示成 latin1 乱码
    if (fatal) throw e
    // 环境里没带 GBK 码表（老浏览器 / 极简 ICU）就退回 latin1：
    // 中文会坏，但英文内容仍然可读，总比空白强
    return new TextDecoder('latin1').decode(bytes)
  }
}

/** 前 8KB 里 0x00 成片出现就是二进制（真文本不会这样，UTF-16 已按 BOM 放过） */
function looksBinary(bytes) {
  const n = Math.min(bytes.length, 8192)
  if (!n) return false
  let zeros = 0
  for (let i = 0; i < n; i++) {
    if (bytes[i] === 0) zeros++
  }
  return zeros / n > 0.1
}
