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
          :aria-label="'主题：' + theme.label.value + '，点击切换'"
          @click="theme.next"
        >
          <el-icon><component :is="theme.icon.value" /></el-icon>
          {{ theme.label.value }}</button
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
              <nav
                v-if="headings.length"
                class="help-outline"
                aria-label="本页目录"
              >
                <strong>本页内容</strong
                ><a
                  v-for="h in headings"
                  :key="h.id"
                  :href="'#' + h.id"
                  @click.prevent="scrollTo(h.id)"
                  >{{ h.text }}</a
                >
              </nav>
              <article
                ref="article"
                class="help-article"
                v-html="html"
                @click="articleClick"
                @error.capture="imageError"
              />
              <footer class="article-footer">
                <p>
                  说明中的姓名、学号和业务数据均为虚构示例。截图来自演示环境；页面权限以实际账号为准。
                </p>
                <button @click="returnToApp">
                  {{ route.query.from ? "返回刚才的页面" : "返回系统" }}</button
                ><router-link :to="link('')">查看全部帮助</router-link>
              </footer></template
            ></template
          ></template
        >
      </main>
    </div>
    <SiteFooter />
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
  showDirectory = ref(true),
  loading = ref(false),
  error = ref(false),
  html = ref(""),
  headings = ref([]),
  article = ref(null);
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
      h.id = `help-section-${i}`;
      headings.value.push({ id: h.id, text: h.textContent });
    });
    doc.querySelectorAll("img").forEach((img) => {
      img.setAttribute("loading", "lazy");
      img.setAttribute("decoding", "async");
      img.setAttribute("width", "1440");
      img.removeAttribute("height");
      const figure = doc.createElement("figure");
      const details = doc.createElement("details");
      const summary = doc.createElement("summary");
      summary.textContent = "查看界面对照：" + img.alt;
      img.replaceWith(figure);
      figure.append(details);
      details.append(summary);
      img.dataset.src = img.getAttribute("src");
      img.removeAttribute("src");
      details.append(img);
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
    article.value?.querySelectorAll("details").forEach((d) =>
      d.addEventListener("toggle", () => {
        if (d.open) {
          const img = d.querySelector("img[data-src]");
          if (img && !img.getAttribute("src")) img.src = img.dataset.src;
        }
      }),
    );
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
  if (e.target.tagName === "IMG" && e.target.getAttribute("src"))
    window.open(e.target.src, "_blank", "noopener,noreferrer");
}
function imageError(e) {
  if (e.target.tagName === "IMG") {
    e.target.alt = "截图加载失败，请收起后展开重试";
    e.target.removeAttribute("src");
  }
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
  max-width: 960px;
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
  border-left: 3px solid var(--el-color-primary);
  padding: 12px 20px;
  background: var(--el-bg-color);
  margin: 20px 0;
}
.help-outline a {
  display: block;
  font-size: 14px;
  padding: 5px 0;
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
  font-size: 16px;
  line-height: 1.9;
  overflow-wrap: anywhere;
}
.help-article :deep(h2) {
  font-size: 23px;
  margin-top: 36px;
  scroll-margin-top: 100px;
}
.help-article :deep(h3) {
  font-size: 18px;
  scroll-margin-top: 100px;
}
.help-article :deep(img) {
  width: 100%;
  height: auto;
  display: block;
  margin: 12px 0;
  cursor: zoom-in;
}
.help-article :deep(figure) {
  margin: 24px 0;
}
.help-article :deep(summary) {
  cursor: pointer;
  padding: 12px 16px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color);
  border-radius: 8px;
  font-size: 14px;
  color: var(--el-color-primary);
}
.help-article :deep(table) {
  display: block;
  overflow: auto;
  border-collapse: collapse;
  max-width: 100%;
  font-size: 14px;
}
.help-article :deep(td),
.help-article :deep(th) {
  border: 1px solid var(--el-border-color);
  padding: 8px 12px;
  min-width: 100px;
}
.help-article :deep(pre) {
  overflow: auto;
  padding: 16px;
  background: var(--el-bg-color);
  font-size: 13px;
}
.help-main :deep(mark) {
  background: #ffe38a;
  color: #302300;
  border-radius: 2px;
}
.article-footer {
  border-top: 1px solid var(--el-border-color);
  margin-top: 40px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.article-footer a {
  margin-left: 16px;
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
    font-size: 26px;
  }
  .help-main {
    padding: 20px 16px;
  }
}
</style>
