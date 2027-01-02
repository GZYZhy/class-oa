<template>
  <section class="archive-page" v-loading="preparing">
    <p v-if="error" class="archive-error" role="alert">{{ error }}</p>
    <template v-else-if="ready">
      <div class="archive-toolbar">
        <el-button size="small" @click="copyDirectoryLink">复制本目录链接</el-button>
      </div>
      <iframe
        ref="frame"
        :src="spaceUrl"
        title="班级云盘"
        class="archive-frame"
        allow="clipboard-read; clipboard-write"
        @load="hideNativeMenus"
      />
    </template>
  </section>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import request, { errText } from '@/utils/request'
import { copyText } from '@/utils/clipboard'
import { buildSpaceDeepLink, normalizeSpacePath, pathnameToSpacePath, spaceFilesUrl } from '@/utils/spaceLink'

const route = useRoute()
const preparing = ref(false)
const ready = ref(false)
const error = ref('')
const frame = ref(null)
const spaceUrl = computed(() => spaceFilesUrl(route.query.path))
let observer = null
let menuDocument = null
let clickGuard = null
let contextMenuGuard = null
let contextMenuFolderName = ''

/**
 * 云盘仍使用 Quantum 的管理员权限，但 OA 不需要在嵌入界面暴露另一套
 * 用户、系统和分享管理。这里只隐藏界面入口，后端权限边界仍由网关控制。
 */
function hideNativeMenus() {
  observer?.disconnect()
  const doc = frame.value?.contentDocument
  if (!doc?.head || !doc.body) return

  const style = doc.createElement('style')
  style.dataset.oaArchiveMenus = '1'
  style.textContent = [
    '#shares-sidebar, #api-sidebar, #users-sidebar, #systemAdmin-sidebar { display: none !important; }',
    'a.person-button[href*="/settings"] .person-button__icon[aria-label="settings"] { display: none !important; }',
    'button.logout-button, [aria-label="logout-button"] { display: none !important; }',
  ].join('\n')
  doc.head.appendChild(style)

  const openFolderLink = (folderName) => {
    let current = ''
    try {
      current = pathnameToSpacePath(frame.value?.contentWindow?.location?.pathname || '')
    } catch {
      current = ''
    }
    const raw = normalizeSpacePath([current, folderName].filter(Boolean).join('/'))
    copyText(buildSpaceDeepLink(raw, window.location))
  }

  // Quantum 的右键菜单由 Vue 渲染在 #context-menu 里；同源 iframe 下插一个原生按钮，
  // 点击时复制所点目录（或当前目录）的 OA 深链。只挂在文件列表视图，预览页不插。
  const injectCopyDirAction = () => {
    const menu = doc.querySelector('#context-menu')
    if (!menu || menu.querySelector('.oa-copy-dir-link') || !menu.querySelector('.action')) return
    if (!doc.querySelector('.listing-view-root')) return

    const action = doc.createElement('button')
    action.type = 'button'
    action.className = 'action no-select oa-copy-dir-link'
    action.setAttribute('aria-label', '复制本目录链接')
    action.setAttribute('title', '复制本目录链接')
    const icon = doc.createElement('i')
    icon.className = 'material-symbols'
    icon.textContent = 'link'
    const label = doc.createElement('span')
    label.textContent = '复制本目录链接'
    action.append(icon, label)
    action.addEventListener('click', (event) => {
      event.preventDefault()
      event.stopPropagation()
      const folder = contextMenuFolderName
      contextMenuFolderName = ''
      openFolderLink(folder)
      const win = doc.defaultView
      if (win) {
        win.dispatchEvent(new win.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
      }
    })
    menu.appendChild(action)
  }

  const hideForbiddenControls = () => {
    for (const link of doc.querySelectorAll('a.person-button[href*="/settings"], a[href*="/settings"]')) {
      link.style.pointerEvents = 'none'
      link.style.cursor = 'default'
      link.setAttribute('aria-disabled', 'true')
      link.tabIndex = -1
    }
    for (const button of doc.querySelectorAll('button.logout-button, [aria-label="logout-button"]')) {
      button.style.display = 'none'
      const card = button.closest('.inner-card')
      if (card) card.style.display = 'none'
    }
    for (const action of doc.querySelectorAll('#context-menu .action')) {
      const icon = action.querySelector('.material-symbols')?.textContent?.trim()
      const label = action.textContent?.trim()
      if (icon === 'share' || ['分享', 'share'].includes(label?.toLowerCase())) {
        action.style.display = 'none'
      }
    }
    injectCopyDirAction()
  }
  hideForbiddenControls()
  contextMenuGuard = (event) => {
    const item = event.target?.closest?.('.listing-item')
    contextMenuFolderName = item?.dataset?.dir === 'true' ? (item.dataset.name || '') : ''
  }
  doc.addEventListener('contextmenu', contextMenuGuard, true)
  clickGuard = (event) => {
    if (!event.target.closest?.('#context-menu')) contextMenuFolderName = ''
    const settings = event.target.closest?.('a.person-button[href*="/settings"], a[href*="/settings"]')
    const logout = event.target.closest?.('button.logout-button, [aria-label="logout-button"]')
    const action = event.target.closest?.('#context-menu .action')
    const share = action && (
      action.querySelector('.material-symbols')?.textContent?.trim() === 'share'
      || ['分享', 'share'].includes(action.textContent?.trim().toLowerCase())
    )
    if (settings || logout || share) {
      event.preventDefault()
      event.stopImmediatePropagation()
    }
  }
  doc.addEventListener('click', clickGuard, true)
  menuDocument = doc
  observer = new MutationObserver(hideForbiddenControls)
  observer.observe(doc.body, { childList: true, subtree: true })
}

function copyDirectoryLink() {
  let raw = ''
  try {
    raw = pathnameToSpacePath(frame.value?.contentWindow?.location?.pathname || '')
  } catch {
    raw = ''
  }
  copyText(buildSpaceDeepLink(raw, window.location))
}

async function prepare() {
  preparing.value = true
  error.value = ''
  try {
    await request({ url: '/space/prepare', method: 'post' })
    ready.value = true
  } catch (e) {
    error.value = errText(e, '班级云盘暂时不可用')
  } finally {
    preparing.value = false
  }
}

onMounted(prepare)
onBeforeUnmount(() => {
  observer?.disconnect()
  if (menuDocument && clickGuard) menuDocument.removeEventListener('click', clickGuard, true)
  if (menuDocument && contextMenuGuard) {
    menuDocument.removeEventListener('contextmenu', contextMenuGuard, true)
  }
  frame.value?.contentDocument?.querySelector('style[data-oa-archive-menus]')?.remove()
})
</script>

<style scoped>
.archive-page {
  display: flex;
  flex-direction: column;
  height: calc(100% + 48px);
  min-height: calc(100dvh - var(--header-h) - 64px);
  margin: -24px -28px;
  background: var(--el-bg-color);
}
.archive-toolbar {
  display: flex;
  flex: none;
  justify-content: flex-end;
  align-items: center;
  padding: 8px 16px;
  border-bottom: 1px solid var(--el-border-color-lighter);
  background: var(--el-bg-color);
}
.archive-frame {
  display: block;
  flex: 1;
  width: 100%;
  min-height: 0;
  border: 0;
}
.archive-error {
  margin: 0;
  padding: 32px;
  color: var(--el-color-danger);
  text-align: center;
}
@media (max-width: 768px) {
  .archive-page {
    height: calc(100% + 28px);
    min-height: calc(100dvh - var(--header-h) - 48px);
    margin: -14px -12px;
  }
}
@media (min-width: 769px) and (max-width: 1100px) {
  .archive-page {
    height: calc(100% + 40px);
    margin: -20px -18px;
  }
}
</style>
