<template>
  <div class="help-site">
    <img
      :src="SITE.logoUrl"
      class="app-emblem"
      alt=""
      aria-hidden="true"
      @error="$event.target.style.display = 'none'"
    />
    <header class="help-top">
      <router-link to="/help" class="help-brand"
        ><img
          :src="SITE.logoUrl"
          class="help-logo"
          alt="校徽"
          @error="$event.target.style.display = 'none'"
        /><span
          ><strong>{{ SITE.name || "班级信息管理系统" }}</strong
          ><small>{{ SITE.subtitle || "班级事务使用指南" }}</small></span
        ><span class="help-badge">帮助中心</span></router-link
      >
      <div>
        <button
          class="theme-toggle"
          :title="'主题：' + theme.label.value + '，点击切换'"
          :aria-label="'主题：' + theme.label.value + '，点击切换'"
          @click="theme.next"
        >
          <el-icon><component :is="theme.icon.value" /></el-icon></button
        ><button @click="returnToApp">
          {{ route.query.from ? "返回刚才的页面" : "返回系统" }}
        </button>
      </div>
    </header>
    <div class="help-shell">
      <aside class="help-directory page-card">
        <label for="help-search">搜索全部帮助</label
        ><input
          id="help-search"
          v-model="query"
          type="search"
          maxlength="120"
          placeholder="输入事项、按钮或问题"
          autocomplete="off"
        /><button
          class="directory-toggle"
          @click="showDirectory = !showDirectory"
        >
          {{ showDirectory ? "收起目录" : "展开目录" }}
        </button>
        <nav v-show="showDirectory" aria-label="帮助目录">
          <section v-for="group in groups" :key="group">
            <h2>{{ group }}</h2>
            <router-link
              v-for="page in catalog.filter((p) => p.group === group)"
              :key="page.id"
              :to="link(page.id)"
              :aria-current="page.id === topic ? 'page' : undefined"
              >{{ page.title }}</router-link
            >
          </section>
        </nav>
      </aside>
      <main id="help-main" class="help-main page-card">
        <template v-if="query.trim()"
          ><h1>搜索帮助</h1>
          <p aria-live="polite">
            “{{ query }}” · {{ results.length }} 个主题，按目录聚合
          </p>
          <p v-if="!results.length">
            没有找到匹配内容，请缩短关键词，或按左侧目录浏览。
          </p>
          <section
            v-for="group in groups.filter((g) =>
              results.some((r) => r.group === g),
            )"
            :key="group"
            class="result-group"
          >
            <h2>{{ group }}</h2>
            <article
              v-for="result in results.filter((r) => r.group === group)"
              :key="result.id"
            >
              <router-link
                :to="{
                  ...link(result.id),
                  query: { ...link(result.id).query, q: query },
                }"
                @click="query = ''"
                ><span v-html="highlight(result.title)"
              /></router-link>
              <p v-html="highlight(snippet(result.text))" />
            </article></section
        ></template>
        <template v-else-if="!topic"
          ><p class="help-eyebrow">使用指南</p>
          <h1>从要办的事开始查找</h1>
          <p>
            按系统菜单与 Tab
            浏览操作步骤、权限说明和界面对照。帮助公开可读，业务办理仍需登录并具备对应权限。
          </p>
          <div class="help-overview">
            <section v-for="group in groups" :key="group" class="page-card">
              <h2>{{ group }}</h2>
              <router-link
                v-for="page in catalog.filter((p) => p.group === group)"
                :key="page.id"
                :to="link(page.id)"
                >{{ page.title }}</router-link
              >
            </section>
          </div></template
        >
        <template v-else
          ><p class="help-eyebrow">
            <router-link :to="link('')">全部帮助</router-link> /
            {{ current?.group || "帮助" }}
          </p>
          <p v-if="loading" role="status">正在加载说明…</p>
          <div v-else-if="error" role="alert">
            <h1>帮助暂未加载成功</h1>
            <p>已加载的目录与搜索仍可使用，请检查网络后重试。</p>
            <button @click="load">重新加载</button>
          </div>
          <template v-else
            ><div v-if="!current">
              <h1>没有找到这个帮助页面</h1>
              <router-link :to="link('')">查看帮助目录</router-link>
            </div>
            <template v-else
              ><h1><span v-html="highlight(current.title)" /></h1>
              <details
                v-if="headings.length > 1"
                :open="headings.length <= 8"
                class="help-outline"
                aria-label="本页目录"
              >
                <summary>
                  本页内容 <span>{{ headings.length }} 个小节</span>
                </summary>
                <div>
                  <a
                    v-for="h in headings"
                    :key="h.id"
                    :href="'#' + h.id"
                    @click.prevent="scrollTo(h.id)"
                    >{{ h.text }}</a
                  >
                </div>
              </details>
              <article
                ref="article"
                class="help-article"
                v-html="html"
                @click="articleClick"
                @error.capture="imageError"
              />
              <footer class="article-footer">
                <strong>继续查阅</strong>
                <nav aria-label="帮助页底部导航">
                  <router-link :to="link('')">帮助目录</router-link>
                  <router-link :to="link('faq')">常见问题</router-link>
                  <button @click="returnToApp">
                    {{ route.query.from ? "返回刚才的页面" : "返回系统" }}
                  </button>
                </nav>
                <p>
                  说明中的姓名、学号和业务数据均为虚构示例。截图来自演示环境；页面权限以实际账号为准。
                </p>
              </footer></template
            ></template
          ></template
        >
      </main>
    </div>
    <SiteFooter />
    <el-image-viewer
      v-if="viewerVisible"
      teleported
      :url-list="viewerList"
      :initial-index="viewerIndex"
      @close="viewerVisible = false"
    />
  </div>
</template>
<script setup>
import { ref, computed, watch, nextTick } from "vue";
import { useRoute, useRouter } from "vue-router";
import { marked } from "marked";
import DOMPurify from "dompurify";
import catalog from "@/help/catalog.json";
import searchIndex from "@/help/generated/search.json";
import { safeReturn } from "@/help/context";
import { useTheme } from "@/composables/useTheme";
import { SITE } from "@/utils/site";
import SiteFooter from "@/components/SiteFooter.vue";
const route = useRoute(),
  router = useRouter(),
  theme = useTheme();
const documents = import.meta.glob("../help/content/*.md", {
  query: "?raw",
  import: "default",
});
const topic = computed(() => String(route.params.topic || ""));
const current = computed(() => catalog.find((p) => p.id === topic.value));
const groups = [...new Set(catalog.map((p) => p.group))];
const query = ref(""),
  showDirectory = ref(
    typeof window === "undefined" || window.innerWidth >= 768,
  ),
  loading = ref(false),
  error = ref(false),
  html = ref(""),
  headings = ref([]),
  article = ref(null),
  viewerVisible = ref(false),
  viewerList = ref([]),
  viewerIndex = ref(0);
const terms = computed(() =>
  (query.value || String(route.query.q || ""))
    .slice(0, 120)
    .trim()
    .toLocaleLowerCase()
    .split(/\s+/)
    .filter(Boolean),
);
const results = computed(() =>
  searchIndex
    .filter((p) =>
      terms.value.every((t) =>
        (p.title + "\n" + p.group + "\n" + p.text)
          .toLocaleLowerCase()
          .includes(t),
      ),
    )
    .sort(
      (a, b) =>
        Number(terms.value.some((t) => b.title.includes(t))) -
        Number(terms.value.some((t) => a.title.includes(t))),
    ),
);
function link(id) {
  return {
    path: "/help" + (id ? "/" + id : ""),
    query: { from: route.query.from, tabs: route.query.tabs },
  };
}
function escape(s) {
  return s.replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
}
function highlight(s) {
  const escaped = terms.value
    .map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
    .sort((a, b) => b.length - a.length);
  if (!escaped.length) return escape(s);
  return s
    .split(new RegExp("(" + escaped.join("|") + ")", "ig"))
    .map((t) =>
      terms.value.includes(t.toLocaleLowerCase())
        ? "<mark>" + escape(t) + "</mark>"
        : escape(t),
    )
    .join("");
}
function snippet(text) {
  const pos = Math.max(
    0,
    text.toLocaleLowerCase().indexOf(terms.value[0] || "") - 50,
  );
  return (pos ? "…" : "") + text.slice(pos, pos + 200) + "…";
}
let request = 0;
async function load() {
  const id = ++request;
  error.value = false;
  viewerVisible.value = false;
  html.value = "";
  headings.value = [];
  if (!current.value) {
    loading.value = false;
    return;
  }
  loading.value = true;
  try {
    const md = await documents[`../help/content/${topic.value}.md`]();
    if (id !== request) return;
    const doc = new DOMParser().parseFromString(
      DOMPurify.sanitize(
        marked.parse(md.replaceAll("](media/", "](/help-media/")),
      ),
      "text/html",
    );
    doc.querySelector("h1")?.remove();
    doc.querySelectorAll("h2,h3").forEach((h, i) => {
      h.id = h.id || `help-section-${i}`;
      if (h.tagName === "H2")
        headings.value.push({ id: h.id, text: h.textContent });
    });
    doc.querySelectorAll("img").forEach((img) => {
      img.setAttribute("loading", "lazy");
      img.setAttribute("decoding", "async");
      img.setAttribute("width", "1440");
      img.removeAttribute("height");
      const figure = doc.createElement("figure");
      const caption = doc.createElement("figcaption");
      caption.textContent = img.alt + " · 点击查看大图";
      const trigger = doc.createElement("button");
      trigger.type = "button";
      trigger.className = "help-image-trigger";
      trigger.setAttribute("aria-label", "查看大图：" + img.alt);
      const parent = img.parentElement;
      if (parent.tagName === "P" && parent.childNodes.length === 1)
        parent.replaceWith(figure);
      else img.replaceWith(figure);
      trigger.append(img);
      figure.append(trigger, caption);
    });
    doc.querySelectorAll("table").forEach((table) => {
      const wrapper = doc.createElement("div");
      wrapper.className = "help-table-scroll";
      wrapper.tabIndex = 0;
      wrapper.setAttribute("role", "region");
      wrapper.setAttribute("aria-label", "表格，可左右滚动查看");
      table.replaceWith(wrapper);
      wrapper.append(table);
    });
    doc.querySelectorAll("a").forEach((a) => {
      if (/^https?:/.test(a.getAttribute("href") || "")) {
        a.target = "_blank";
        a.rel = "noopener noreferrer";
      }
    });
    if (terms.value.length) {
      const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
      const nodes = [];
      while (walker.nextNode()) nodes.push(walker.currentNode);
      for (const n of nodes) {
        if (n.parentElement.closest("script,style")) continue;
        const span = doc.createElement("span");
        span.innerHTML = highlight(n.textContent);
        n.replaceWith(span);
      }
    }
    html.value = doc.body.innerHTML;
    loading.value = false;
    await nextTick();
  } catch {
    if (id === request) error.value = true;
  } finally {
    if (id === request) loading.value = false;
  }
}
function scrollTo(id) {
  document
    .getElementById(id)
    ?.scrollIntoView({ behavior: "auto", block: "start" });
}
function articleClick(e) {
  const anchor = e.target.closest("a");
  const href = anchor?.getAttribute("href") || "";
  if (href.startsWith("#")) {
    e.preventDefault();
    scrollTo(decodeURIComponent(href.slice(1)));
  } else if (/^[\w-]+(?:\.md)?(?:#.*)?$/.test(href)) {
    const [page, hash] = href.split("#");
    const id = page.replace(/\.md$/, "");
    if (catalog.some((p) => p.id === id)) {
      e.preventDefault();
      router.push(link(id)).then(async () => {
        await nextTick();
        if (hash) scrollTo(decodeURIComponent(hash));
      });
    }
  }
  const trigger = e.target.closest(".help-image-trigger");
  if (trigger) {
    const image = trigger.querySelector("img");
    if (!image.hidden && image.getAttribute("src")) {
      const images = [...article.value.querySelectorAll("img[src]")];
      viewerList.value = images.map((img) => img.src);
      viewerIndex.value = images.indexOf(image);
      viewerVisible.value = true;
    }
  }
  const retry = e.target.closest(".image-retry");
  if (retry) {
    const img = retry.parentElement.querySelector("img");
    img.hidden = false;
    img.src = img.dataset.originalSrc;
    retry.remove();
  }
}
function imageError(e) {
  if (e.target.tagName !== "IMG") return;
  const img = e.target;
  img.dataset.originalSrc = img.getAttribute("src");
  img.hidden = true;
  const figure = img.closest("figure");
  if (figure.querySelector(".image-retry")) return;
  const retry = document.createElement("button");
  retry.className = "image-retry";
  retry.textContent = "截图未加载成功，点击重试";
  figure.append(retry);
}
function returnToApp() {
  try {
    if (
      window.opener &&
      !window.opener.closed &&
      window.opener.location.origin === window.location.origin
    ) {
      window.opener.focus();
      window.close();
      return;
    }
  } catch {}
  const from = safeReturn(route.query.from);
  const target = router.resolve(from);
  router.push({
    path: target.path,
    query: { ...target.query, helpTabs: route.query.tabs },
  });
}
watch(
  () => [topic.value, route.query.q],
  () => {
    load();
    window.scrollTo(0, 0);
  },
  { immediate: true },
);
</script>
<style scoped>
.help-site {
  min-height: 100vh;
  background: transparent;
  color: var(--el-text-color-primary);
}
.help-top {
  position: sticky;
  top: 0;
  z-index: 10;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 4vw;
  background: var(--app-header-bg);
  backdrop-filter: blur(var(--app-glass-blur-chrome));
  border-bottom: 1px solid var(--app-border);
}
.help-brand {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 18px;
  color: var(--el-text-color-primary);
  text-decoration: none;
  min-width: 0;
}
.help-brand strong {
  display: block;
  color: var(--el-color-primary);
}
.help-brand small {
  display: block;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  font-weight: 400;
  margin-top: 4px;
}
.help-logo {
  width: 42px;
  height: 42px;
  border-radius: 50%;
  background: #fff;
  padding: 2px;
  border: 1px solid var(--app-border);
  flex-shrink: 0;
}
.help-badge {
  border: 1px solid var(--app-border);
  border-radius: 20px;
  padding: 5px 10px;
  color: var(--el-color-primary);
  font-size: 12px;
  white-space: nowrap;
}
.help-top div {
  display: flex;
  gap: 8px;
}
.help-site button {
  padding: 8px 12px;
  border: 1px solid var(--el-border-color);
  border-radius: 8px;
  background: var(--el-bg-color);
  color: var(--el-color-primary);
  font: inherit;
  cursor: pointer;
}
.help-shell {
  max-width: 1440px;
  margin: auto;
  display: grid;
  grid-template-columns: 270px minmax(0, 1fr);
  gap: 24px;
  padding: 28px 4vw;
  position: relative;
  z-index: 1;
  min-height: calc(100vh - 180px);
}
.help-directory {
  position: sticky;
  top: 92px;
  max-height: calc(100vh - 120px);
  overflow: auto;
  align-self: start;
  padding: 20px 16px;
}
.help-directory label {
  display: block;
  font-weight: 600;
  margin-bottom: 10px;
}
.help-directory input {
  box-sizing: border-box;
  width: 100%;
  padding: 12px;
  border: 1px solid var(--el-border-color);
  border-radius: 8px;
  background: var(--el-bg-color);
  color: inherit;
  font: inherit;
}
.help-directory h2 {
  font-size: 14px;
  margin: 26px 0 8px;
  color: var(--el-text-color-secondary);
}
.help-directory a,
.help-overview a {
  display: block;
  padding: 8px 10px;
  font-size: 14px;
  text-decoration: none;
  color: var(--el-text-color-primary);
  border-radius: 6px;
}
.help-directory a[aria-current="page"] {
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
  font-weight: 600;
}
.help-main {
  min-width: 0;
  max-width: 900px;
  padding: 28px 36px 40px;
  align-self: start;
  padding-bottom: 40px;
}
.help-main h1 {
  font-size: 30px;
  line-height: 1.4;
  margin: 16px 0 24px;
}
.help-eyebrow {
  font-size: 14px;
  color: var(--el-text-color-secondary);
}
.help-main p {
  line-height: 1.9;
}
.help-main a {
  color: var(--el-color-primary);
}
.help-overview {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px 32px;
  margin-top: 32px;
}
.help-overview section {
  padding: 16px;
}
.help-overview h2 {
  font-size: 18px;
}
.help-outline {
  border: 1px solid var(--app-border);
  border-radius: 12px;
  padding: 12px 16px;
  margin: 20px 0 28px;
  background: var(--app-surface);
}
.help-outline summary {
  cursor: pointer;
  font-size: 14px;
  font-weight: 600;
}
.help-outline summary span {
  color: var(--el-text-color-secondary);
  font-size: 12px;
  font-weight: 400;
  margin-left: 8px;
}
.help-outline > div {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 4px 20px;
  padding-top: 12px;
}
.help-outline a {
  font-size: 13px;
  line-height: 1.6;
  padding: 3px 0;
  text-decoration: none;
}
.help-site .theme-toggle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  padding: 0;
  flex: 0 0 auto;
  border: 1px solid var(--app-outline);
  border-radius: 50%;
  background: var(--app-surface);
  color: var(--el-text-color-regular);
  transition:
    color 0.2s,
    background 0.2s,
    border-color 0.2s;
}
.help-site .theme-toggle:hover {
  color: var(--app-secondary-deep);
  background: var(--app-secondary-soft);
  border-color: var(--app-secondary-border);
}
.theme-toggle .el-icon {
  font-size: 16px;
}
.help-top > div {
  align-items: center;
}
.result-group {
  margin: 28px 0;
}
.result-group article {
  padding: 12px 0;
  border-bottom: 1px solid var(--el-border-color);
}
.result-group article a {
  font-size: 18px;
}
.help-article {
  font-size: 15px;
  line-height: 1.85;
  overflow-wrap: anywhere;
  color: var(--el-text-color-regular);
}
.help-article :deep(p) {
  margin: 0 0 1.1em;
  line-height: inherit;
}
.help-article :deep(h2) {
  font-size: 22px;
  line-height: 1.5;
  margin: 36px 0 16px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--app-border);
  color: var(--el-text-color-primary);
  scroll-margin-top: 110px;
}
.help-article :deep(h3) {
  font-size: 18px;
  line-height: 1.6;
  margin: 28px 0 12px;
  color: var(--el-text-color-primary);
  scroll-margin-top: 110px;
}
.help-article :deep(ul),
.help-article :deep(ol) {
  padding-left: 1.6em;
  margin: 12px 0 20px;
}
.help-article :deep(li) {
  padding-left: 0.25em;
  margin: 6px 0;
}
.help-article :deep(strong) {
  color: var(--el-text-color-primary);
  font-weight: 600;
}
.help-article :deep(blockquote) {
  margin: 20px 0;
  padding: 14px 18px;
  border-left: 3px solid var(--el-color-primary);
  background: var(--app-surface);
  border-radius: 0 8px 8px 0;
  font-size: 14px;
}
.help-article :deep(blockquote p:last-child) {
  margin-bottom: 0;
}
.help-article :deep(img) {
  width: 100%;
  height: auto;
  max-height: 300px;
  object-fit: contain;
  display: block;
  cursor: zoom-in;
  border-radius: 8px;
}
.help-article :deep(img[hidden]) {
  display: none;
}
.help-article :deep(figure) {
  box-sizing: border-box;
  width: min(100%, 520px);
  margin: 24px auto 32px;
  padding: 8px;
  border: 1px solid var(--app-border);
  border-radius: 12px;
  background: var(--app-surface);
}
.help-article :deep(figcaption) {
  padding: 10px 8px 4px;
  color: var(--el-text-color-secondary);
  text-align: center;
  font-size: 12px;
  line-height: 1.6;
}
.help-article :deep(.help-table-scroll) {
  width: 100%;
  max-width: 100%;
  overflow-x: auto;
  margin: 16px 0 24px;
  border: 1px solid var(--app-border);
  border-radius: 8px;
}
.help-article :deep(table) {
  display: table;
  width: 100%;
  border-spacing: 0;
  border-collapse: separate;
  font-size: 13px;
  line-height: 1.7;
  margin: 0;
}
.help-article :deep(.help-image-trigger) {
  display: block;
  width: 100%;
  padding: 0;
  border: 0;
  border-radius: 8px;
  background: transparent;
  cursor: zoom-in;
}
.help-article :deep(td),
.help-article :deep(th) {
  border-bottom: 1px solid var(--app-border);
  padding: 10px 14px;
  min-width: 75px;
  text-align: left;
  vertical-align: top;
}
.help-article :deep(th) {
  background: var(--app-surface);
  color: var(--el-text-color-primary);
  font-weight: 600;
  white-space: nowrap;
}
.help-article :deep(tr:last-child td) {
  border-bottom: 0;
}
.help-article :deep(code) {
  padding: 2px 5px;
  border-radius: 4px;
  background: var(--app-surface);
  font-size: 0.88em;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}
.help-article :deep(pre) {
  overflow: auto;
  padding: 16px 20px;
  border: 1px solid var(--app-border);
  border-radius: 10px;
  background: var(--app-surface);
  font-size: 13px;
  line-height: 1.75;
}
.help-article :deep(pre code) {
  padding: 0;
  background: none;
  font-size: inherit;
}
.help-article :deep(hr) {
  border: 0;
  border-top: 1px solid var(--app-border);
  margin: 32px 0;
}
.help-main :deep(mark) {
  background: #ffe38a;
  color: #302300;
  border-radius: 2px;
}
.article-footer {
  border: 1px solid var(--app-border);
  background: var(--app-surface);
  padding: 20px;
  border-radius: 12px;
  margin-top: 40px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.article-footer nav {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 16px;
  margin: 12px 0;
}
.article-footer nav a {
  text-decoration: none;
}
.article-footer p {
  margin-bottom: 0;
}
.article-footer strong {
  color: var(--el-text-color-primary);
}
.directory-toggle {
  display: none;
}
button:focus-visible,
a:focus-visible,
input:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 3px;
}
@media (max-width: 767px) {
  .help-top {
    padding: 12px;
    flex-wrap: wrap;
  }
  .help-brand strong {
    max-width: 240px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .help-brand small {
    max-width: 250px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .help-logo {
    width: 36px;
    height: 36px;
  }
  .help-badge {
    font-size: 11px;
    padding: 4px 7px;
  }
  .help-brand {
    font-size: 16px;
  }
  .help-top button {
    font-size: 13px;
  }
  .help-shell {
    display: block;
    padding: 20px 16px;
  }
  .help-directory {
    position: static;
    max-height: none;
    padding: 16px;
    margin-bottom: 16px;
  }
  .help-directory nav {
    max-height: 45vh;
    overflow: auto;
    margin: 12px 0;
    border-bottom: 1px solid var(--el-border-color);
  }
  .directory-toggle {
    display: block;
    margin: 8px 0;
  }
  .help-overview {
    grid-template-columns: 1fr;
  }
  .help-main h1 {
    font-size: 24px;
  }
  .help-outline > div {
    grid-template-columns: 1fr;
  }
  .help-main {
    padding: 20px 16px;
  }
}
</style>
