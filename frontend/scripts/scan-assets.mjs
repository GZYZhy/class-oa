// 摘要只从 lockfile 安装的 npm 包生成，不向运行时 CDN 索取可信摘要。
import { readFileSync, writeFileSync, mkdirSync, existsSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { fileURLToPath } from 'node:url'
import { resolve, dirname } from 'node:path'

const root = fileURLToPath(new URL('..', import.meta.url))
const packages = { '@aiif/docscan': '0.1.1', 'onnxruntime-web': '1.31.1' }
const files = {
  model: ['@aiif/docscan', 'models/lcnet100_h_e_bifpn_256_fp16.onnx'],
  opencv: ['@aiif/docscan', 'vendor/opencv.js'],
  wasm: ['onnxruntime-web', 'dist/ort-wasm-simd-threaded.wasm']
}
const assets = {}
for (const [name, [pkg, file]] of Object.entries(files)) {
  const installed = JSON.parse(readFileSync(resolve(root, 'node_modules', pkg, 'package.json')))
  if (installed.version !== packages[pkg]) throw new Error(`扫描依赖版本不匹配：${pkg}`)
  const data = readFileSync(resolve(root, 'node_modules', pkg, file))
  assets[name] = {
    path: `/npm/${pkg}@${installed.version}/${file}`,
    integrity: `sha384-${createHash('sha384').update(data).digest('base64')}`,
    bytes: data.length
  }
}
const target = resolve(root, 'src/generated/scanAssets.js')
mkdirSync(dirname(target), { recursive: true })
const content = `// 由 scripts/scan-assets.mjs 生成，升级依赖后重新生成。\nexport const SCAN_ASSETS = ${JSON.stringify(assets, null, 2)}\n`
// 构建与开发可能同时运行；相同内容不触碰 mtime，避免把 Worker 热更新成整页刷新。
if (!existsSync(target) || readFileSync(target, 'utf8') !== content) writeFileSync(target, content)
