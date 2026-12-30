import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { dirname, join, relative, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../', import.meta.url))
const packages = JSON.parse(readFileSync(join(root, 'package-lock.json'), 'utf8')).packages
const noticeName = /^(licen[cs]es?|copying|notice|copyright(?:notice)?|authors|third.?party.?notices)(?:$|[._-])/i

function licenseFiles(dir) {
  if (!existsSync(dir)) return []
  const files = []
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name)
    if (entry.isFile() && noticeName.test(entry.name)) files.push(path)
    if (entry.isDirectory() && entry.name !== 'node_modules') files.push(...licenseFiles(path))
  }
  return files.sort()
}

export function thirdPartyLicenses() {
  // PDF.js 的 worker 以静态资源发布，扫描包的部分产物预先打包或由 CDN 提供。
  const assetPackages = [
    'node_modules/pdfjs-dist', 'node_modules/@aiif/docscan',
    'node_modules/onnxruntime-web', 'node_modules/onnxruntime-common'
  ]
  let included

  function collect(bundle) {
    for (const chunk of Object.values(bundle)) {
      if (chunk.type !== 'chunk') continue
      for (const [id, module] of Object.entries(chunk.modules)) {
        if (!id.includes('/node_modules/')) continue
        if (module.renderedLength === 0 && !/\.(css|scss|sass|less|styl)(\?|$)/i.test(id)) continue
        let location = relative(root, dirname(id.replace(/^\0/, '').split('?')[0])).split(sep).join('/')
        while (location.startsWith('node_modules/') && !packages[location]) location = dirname(location)
        if (packages[location]) included.add(location)
      }
    }
  }

  return {
    worker: () => ({
      name: 'third-party-worker-licenses',
      generateBundle(_options, bundle) { collect(bundle) }
    }),
    site: {
      name: 'third-party-licenses',
      apply: 'build',
      buildStart() { included = new Set(assetPackages) },
      generateBundle(_options, bundle) {
        collect(bundle)
        const index = []
        const notices = []
        for (const location of [...included].sort()) {
          const dir = join(root, location)
          const { name, version, license } = JSON.parse(readFileSync(join(dir, 'package.json'), 'utf8'))
          if (version !== packages[location]?.version || !license) {
            this.error(`无法核对前端许可的包版本或声明：${name}@${version}`)
          }
          const supplemental = join(root, 'licenses', name, version)
          const files = [...licenseFiles(dir), ...licenseFiles(supplemental)]
          if (!files.length) this.error(`未找到随包许可，请核对上游原文：${name}@${version}`)

          const heading = `${name}@${version} · ${license}`
          index.push(`${heading} · https://www.npmjs.com/package/${name}/v/${version}`)
          notices.push(`\n${heading}\n${'='.repeat(64)}`)
          for (const file of files) {
            notices.push(`\n${relative(root, file)}\n${readFileSync(file, 'utf8')}`)
          }
        }
        this.emitFile({
          type: 'asset',
          fileName: 'licenses/third-party.txt',
          source: [
            'class-oa 前端第三方软件与许可',
            '清单来自本站构建实际包含的代码、Worker 以及随站点或 CDN 提供的相关资源。',
            '扫描组件的原始说明另见 /licenses/scan-runtime.txt。',
            '', ...index, ...notices, ''
          ].join('\n')
        })
      }
    }
  }
}
