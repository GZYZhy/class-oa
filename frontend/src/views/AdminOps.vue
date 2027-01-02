<template>
  <div class="page-card">
    <h3 class="page-title">运行维护</h3>

    <el-tabs v-model="activeTab" :before-leave="confirmLeaveOps" @tab-change="handleTabChange">
      <!-- ============ 全局配置 ============ -->
      <el-tab-pane label="全局配置" name="ops">
        <div v-loading="loadingOps" class="ops-wrap">
          <!-- 系统更新：只有点按钮才外呼一次 -->
          <section class="ops-block">
            <div class="ops-block-head">
              <span class="ops-title">系统更新</span>
              <el-button :loading="checkingUpdate" @click="handleCheckUpdate">
                <el-icon v-if="!checkingUpdate"><Refresh /></el-icon>
                检查更新
              </el-button>
            </div>

            <div class="ops-version">
              当前版本
              <strong>{{ opsConfig?.version?.app_version || '—' }}</strong>
              <span v-if="updateResult && !updateResult.current_parsed" class="ops-note">开发版</span>
            </div>

            <template v-if="updateResult">
              <el-alert
                v-if="updateResult.error"
                type="info"
                :closable="false"
                show-icon
                title="暂时查不到新版本"
                description="连不上发布页（部分校园网会拦截），不影响使用，稍后再试即可。"
              />
              <el-alert
                v-else-if="!updateResult.current_parsed"
                type="info"
                :closable="false"
                show-icon
                title="当前是开发版，不做新旧比较"
                :description="`最新发布版本 ${updateResult.latest_tag || '未知'}`"
              />
              <el-alert
                v-else-if="updateResult.update_available"
                type="warning"
                :closable="false"
                show-icon
                :title="`有新版本 ${updateResult.latest_tag}`"
                :description="updateResult.published_at
                  ? `发布于 ${formatDate(updateResult.published_at)}`
                  : '该版本是补丁更新，未单独发布 Release 说明'"
              />
              <el-alert
                v-else
                type="success"
                :closable="false"
                show-icon
                title="已是最新版本"
                :description="`最新发布版本 ${updateResult.latest_tag || '未知'}`"
              />

              <div v-if="updateResult.update_available && !updateResult.error" class="ops-upgrade">
                <code class="ops-code">{{ UPGRADE_COMMAND }}</code>
                <el-button link type="primary" size="small" @click="copyText(UPGRADE_COMMAND)">
                  复制
                </el-button>
                <a
                  v-if="updateResult.release_url"
                  class="ops-link"
                  :href="updateResult.release_url"
                  target="_blank"
                  rel="noopener noreferrer"
                >更新说明</a>
                <p v-else class="tip">补丁版本只打 tag，没有单独的 Release 说明。</p>
                <p class="tip">
                  升级前先备份 <code>data/</code> 目录。只执行 up -d 不会去 registry 拉新镜像，必须带 pull。
                </p>
              </div>

              <div class="ops-checked">
                检查于 {{ formatDateTime(updateResult.checked_at) }}
                <span v-if="updateResult.cached">（刚刚查询失败，10 分钟内不再重试）</span>
              </div>
            </template>
          </section>

          <!-- 运行配置：字段清单由后端给，前端只按分组渲染 -->
          <section v-for="group in opsGroups" :key="group" class="ops-block">
            <div class="ops-block-head">
              <span class="ops-title">{{ group }}</span>
            </div>
            <el-form
              :label-width="isMobile ? 'auto' : '250px'"
              :label-position="isMobile ? 'top' : 'left'"
              class="ops-form"
            >
              <el-form-item v-for="f in fieldsOf(group)" :key="f.key">
                <template #label>
                  <span class="ops-label">
                    {{ f.label }}
                    <el-tag v-if="f.source === 'database'" size="small" type="primary" effect="plain">
                      后台
                    </el-tag>
                    <el-tag v-else-if="f.source === 'environment'" size="small" type="info" effect="plain">
                      环境变量
                    </el-tag>
                  </span>
                </template>

                <div class="ops-field">
                  <template v-if="f.kind === 'secret'">
                    <el-input
                      v-if="!opsClear[f.key]"
                      v-model="opsForm[f.key]"
                      type="password"
                      show-password
                      class="ops-input"
                      :placeholder="f.value === SECRET_MASK ? '已配置，留空表示不修改' : '未配置'"
                    />
                    <span v-else class="ops-note">保存后清除</span>
                    <el-checkbox v-if="f.value === SECRET_MASK" v-model="opsClear[f.key]">
                      清除
                    </el-checkbox>
                  </template>

                  <el-select v-else-if="f.kind === 'choice'" v-model="opsForm[f.key]" class="ops-input">
                    <el-option v-for="choice in f.choices" :key="choice" :label="choice" :value="choice" />
                  </el-select>

                  <el-switch
                    v-else-if="f.kind === 'bool'"
                    v-model="opsForm[f.key]"
                    active-text="开启"
                    inactive-text="关闭"
                  />

                  <el-input-number
                    v-else-if="f.kind === 'int'"
                    v-model="opsForm[f.key]"
                    :min="f.min"
                    :max="f.max"
                    :controls="false"
                    class="ops-input"
                  />

                  <el-date-picker
                    v-else-if="f.kind === 'datetime-hour'"
                    v-model="opsForm[f.key]"
                    type="datetime"
                    format="YYYY-MM-DD HH时"
                    value-format="YYYY-MM-DD HH:00:00"
                    time-format="HH"
                    placeholder="选择启用日期与小时"
                    class="ops-input"
                  />
                  <!-- markdown：多行写，落库后由页面用 renderMarkdown 渲染 -->
                  <el-input
                    v-else-if="f.kind === 'markdown'"
                    v-model="opsForm[f.key]"
                    type="textarea"
                    :rows="4"
                    placeholder="选填，支持 Markdown"
                    class="ops-input"
                  />
                  <el-input v-else v-model="opsForm[f.key]" class="ops-input" />

                  <span v-if="f.help" class="ops-help">{{ f.help }}</span>
                </div>
              </el-form-item>
            </el-form>
          </section>

          <section class="ops-block">
            <div class="ops-block-head">
              <span class="ops-title">班级云盘</span>
            </div>
            <el-form
              :label-width="isMobile ? 'auto' : '250px'"
              :label-position="isMobile ? 'top' : 'left'"
              class="ops-form"
            >
              <el-form-item label="启用班级云盘">
                <el-switch v-model="archiveLimits.enabled" />
                <span class="ops-help">关闭后菜单栏隐藏，已有文件保留。</span>
              </el-form-item>
              <el-form-item label="个人空间：普通账号（MB）">
                <el-input-number v-model="archiveLimits.personal_student_mb" :min="1" :precision="0" />
              </el-form-item>
              <el-form-item label="个人空间：班委及以上（MB）">
                <el-input-number v-model="archiveLimits.personal_committee_mb" :min="1" :precision="0" />
              </el-form-item>
              <el-form-item label="公共空间（GB）">
                <el-input-number v-model="archiveLimits.public_gb" :min="0.1" :step="0.5" :precision="1" />
              </el-form-item>
              <el-form-item label="工作空间（GB）">
                <el-input-number v-model="archiveLimits.work_gb" :min="0.1" :step="0.5" :precision="1" />
              </el-form-item>
              <el-form-item label="支部空间（GB）">
                <el-input-number v-model="archiveLimits.league_gb" :min="0.1" :step="0.5" :precision="1" />
                <span class="ops-help">仅共青团员可读写，团员身份变化后自动重算。</span>
              </el-form-item>
              <el-form-item label="管理空间（GB）">
                <el-input-number v-model="archiveLimits.management_gb" :min="0.1" :step="0.5" :precision="1" />
              </el-form-item>
              <el-form-item label="公告空间（GB）">
                <el-input-number v-model="archiveLimits.announcement_gb" :min="0.1" :step="0.5" :precision="1" />
              </el-form-item>
            </el-form>
            <p class="tip">保存后立即同步到 Quantum；同步失败时云盘会暂停授权，管理员再次进入时重试。</p>
          </section>

          <div class="ops-actions">
            <el-button type="primary" :loading="savingOps" @click="handleSaveOps">保存配置</el-button>
            <el-button :disabled="savingOps" @click="fetchOpsConfig">放弃修改</el-button>
            <span class="tip">保存后立即生效，不需要重启后端。</span>
          </div>

          <!-- 仍由环境变量配置的项 -->
          <section class="ops-block">
            <div class="ops-block-head">
              <span class="ops-title">以下项仍由环境变量配置</span>
            </div>
            <p class="tip">
              机密、安全边界、前端品牌与部署形态不放进后台 —— 具体理由逐条写在下面。
            </p>
            <div v-for="item in opsConfig?.env_only || []" :key="item.keys" class="ops-env-row">
              <div class="ops-env-head">
                <span class="ops-env-label">{{ item.label }}</span>
                <code class="ops-code">{{ item.keys }}</code>
              </div>
              <div class="tip">{{ item.reason }}</div>
            </div>
          </section>
        </div>
      </el-tab-pane>
      <!-- 消息通知：各渠道全局开关、开启人数统计、Webhook 白名单 / 全局 webhook、浏览器通知吊销 -->
      <el-tab-pane label="消息通知" name="notify">
        <NotifySettingsPanel />
      </el-tab-pane>
      <el-tab-pane label="数据体检" name="health">
        <div v-loading="loadingHealth" class="health-wrap">
          <div class="health-head">
            <span v-if="healthLoaded" class="health-summary">
              全班 {{ health.total_students }} 名学生，查出 {{ healthCount }} 处待确认
            </span>
            <span v-else class="health-summary">
              检查身份证、联系方式、必填字段、照片，以及签字图与各类文件的「库里有、盘上没有」
            </span>
            <el-button :loading="loadingHealth" @click="fetchHealth">重新检查</el-button>
          </div>

          <el-alert
            v-if="healthLoaded && !health.groups.length"
            type="success"
            :closable="false"
            show-icon
            title="没查出问题"
            description="四项检查均通过"
          />

          <!-- 一项问题都没有的那类不会出现在结果里（后端就不返回），所以这里直接顺序渲染 -->
          <div v-for="group in health.groups" :key="group.key" class="health-card">
            <div class="health-card-head">
              <el-tag :type="group.level === 'error' ? 'danger' : 'warning'" size="small">
                {{ group.label }}
              </el-tag>
              <!-- 一个人可能在同一类里占两条（比如身份证号和生日都对不上），所以数的是「条」不是「人」 -->
              <span class="health-count">{{ group.items.length }} 条</span>
              <!-- 只有孤儿文件能清理：删的是磁盘上没有记录引用的文件，库一行不动 -->
              <el-button
                v-if="group.can_cleanup"
                class="health-cleanup"
                link
                type="danger"
                size="small"
                :loading="cleaningOrphans"
                @click="handleCleanupOrphans(group)"
              >
                一键清理
              </el-button>
            </div>
            <el-table :data="group.items" size="small" border>
              <!-- 学生问题显示姓名，文件类显示「资料『xx』」「公告『xx』」这类对象说明 -->
              <el-table-column label="对象" min-width="200">
                <template #default="{ row }">
                  <span v-if="row.subject">{{ row.subject }}</span>
                  <span v-else>{{ row.name }}</span>
                </template>
              </el-table-column>
              <el-table-column label="学号" width="130">
                <template #default="{ row }">{{ row.student_no || '—' }}</template>
              </el-table-column>
              <el-table-column prop="reason" label="问题" min-width="260" />
              <el-table-column label="操作" width="90" align="center">
                <template #default="{ row }">
                  <el-button v-if="row.id" link type="primary" size="small" @click="openStudent(row.id)">
                    查看
                  </el-button>
                  <span v-else>—</span>
                </template>
              </el-table-column>
            </el-table>
          </div>
        </div>
      </el-tab-pane>
      <!--
        管理员的批次面板看**全站**：传 admin-mode 后接口带 all=true，
        能列出并撤销其他人建/导入的批次（收拾烂摊子用）。
        班委没有系统管理页，自己的批次入口在日程页的「批次」弹窗。
      -->
      <el-tab-pane label="日程批次" name="schedule-batches">
        <ScheduleBatchPanel admin-mode />
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  getDataHealth,
  cleanupOrphanFiles,
  getOpsConfig,
  saveOpsConfig,
  checkUpdate,
  getSpaceLimits,
  saveSpaceLimits
} from '@/api/admin'
import { formatDate, formatDateTime, formatFileSize } from '@/utils/format'
import { copyText } from '@/utils/clipboard'
import { useUserStore } from '@/store/user'
import { useIsMobile } from '@/composables/useIsMobile'
import { onBeforeRouteLeave, useRouter } from 'vue-router'
import ScheduleBatchPanel from '@/components/ScheduleBatchPanel.vue'
import NotifySettingsPanel from '@/components/NotifySettingsPanel.vue'

const activeTab = ref('ops')
const isMobile = useIsMobile()
const router = useRouter()
const userStore = useUserStore()

const opsConfig = ref(null)
const loadingOps = ref(false)
const savingOps = ref(false)
// key → 表单值。密文项初始为空，留空表示「不修改」
const opsForm = reactive({})
// key → 是否勾了「清除」
const opsClear = reactive({})
const archiveLimits = reactive({
  enabled: true,
  personal_student_mb: 200,
  personal_committee_mb: 1024,
  public_gb: 10,
  work_gb: 10,
  league_gb: 10,
  management_gb: 10,
  announcement_gb: 10
})
const archiveLimitsSaved = reactive({ ...archiveLimits })
const checkingUpdate = ref(false)
const updateResult = ref(null)
// 后端给密文项的占位符：前端只判断「是否已配置」，不关心真值
const SECRET_MASK = '********'
// 升级始终是人工动作，这里只把命令摆出来方便复制
const UPGRADE_COMMAND = 'docker compose pull && docker compose up -d'
let opsLoaded = false

// 「消息通知」组有独立页签自己的表单，不在全局配置页重复渲染
const opsGroups = computed(() =>
  (opsConfig.value?.groups || []).filter((group) => group !== '消息通知')
)

function fieldsOf(group) {
  return (opsConfig.value?.fields || []).filter((field) => field.group === group)
}

function fillOpsForm() {
  for (const field of opsConfig.value?.fields || []) {
    if (field.kind === 'int') opsForm[field.key] = Number(field.value) || 0
    else if (field.kind === 'secret') opsForm[field.key] = ''
    else if (field.kind === 'bool') opsForm[field.key] = field.value === 'true'
    else opsForm[field.key] = field.value
    opsClear[field.key] = false
  }
}

function fillArchiveLimits(values) {
  Object.assign(archiveLimits, values)
  Object.assign(archiveLimitsSaved, values)
}

async function fetchOpsConfig() {
  loadingOps.value = true
  try {
    const [config, limits] = await Promise.all([getOpsConfig(), getSpaceLimits()])
    opsConfig.value = config
    fillOpsForm()
    fillArchiveLimits(limits)
    opsLoaded = true
  } catch (e) {
    ElMessage.error('运维配置加载失败')
  } finally {
    loadingOps.value = false
  }
}

const archiveLimitsDirty = computed(() => Object.keys(archiveLimits).some((key) =>
  String(archiveLimits[key]) !== String(archiveLimitsSaved[key])
))

/**
 * 收集相对「上次保存的值」有改动的项
 *
 * 保存和「未保存就离开」的提示共用这一份判断：两处各写一套，迟早出现
 * 一个说没改、一个说不让走的尴尬。返回空对象 = 没有改动。
 */
function collectOpsChanges() {
  const values = {}
  for (const field of opsConfig.value?.fields || []) {
    if (field.group === '消息通知') continue // 由「消息通知」页签单独保存
    if (field.kind === 'secret') {
      // 留空 = 不修改；勾了「清除」才真的删掉库里的覆盖值
      if (opsClear[field.key]) values[field.key] = '__CLEAR__'
      else if (String(opsForm[field.key] || '').trim()) values[field.key] = opsForm[field.key]
      continue
    }
    if (field.kind === 'bool') {
      if (Boolean(opsForm[field.key]) !== (field.value === 'true')) {
        values[field.key] = opsForm[field.key] ? 'true' : 'false'
      }
      continue
    }
    // 只提交改动过的项：没碰的字段不该被重新写一遍（也会让日志里多出一串无关项）
    if (String(opsForm[field.key] ?? '') !== String(field.value ?? '')) {
      values[field.key] = opsForm[field.key]
    }
  }
  return values
}

/** 全局配置有没有没保存的改动 —— 切 tabs、离开页面都靠它拦一道 */
const opsDirty = computed(() => Object.keys(collectOpsChanges()).length > 0 || archiveLimitsDirty.value)

/**
 * 离开全局配置前确认（el-tabs 的 before-leave + 路由离开都走它）
 *
 * 只在这一页有改动时才问。返回 false 会让 el-tabs / 路由取消这次跳转，
 * 用户点「继续编辑」就留在原地，输入的内容一个都不丢。
 */
async function confirmLeaveOps() {
  if (activeTab.value !== 'ops' || !opsDirty.value) return true
  try {
    await ElMessageBox.confirm(
      '全局配置还有改动没有保存，离开会丢失这些修改。',
      '有未保存的改动',
      { type: 'warning', confirmButtonText: '放弃修改', cancelButtonText: '继续编辑' }
    )
    return true
  } catch (e) {
    return false // 点了取消或关掉弹窗：留在这一页
  }
}

async function handleSaveOps() {
  const values = collectOpsChanges()
  if (!Object.keys(values).length && !archiveLimitsDirty.value) {
    ElMessage.info('没有改动')
    return
  }

  savingOps.value = true
  try {
    if (Object.keys(values).length) await saveOpsConfig(values)
    if (archiveLimitsDirty.value) await saveSpaceLimits({ ...archiveLimits })
    ElMessage.success('已保存，立即生效')
    if (archiveLimitsDirty.value) await userStore.fetchMe()
    window.dispatchEvent(new Event('site-footer-settings-changed'))
    await fetchOpsConfig()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '保存失败')
  } finally {
    savingOps.value = false
  }
}

async function handleCheckUpdate() {
  checkingUpdate.value = true
  try {
    updateResult.value = await checkUpdate()
  } catch (e) {
    // 接口本身失败（权限/网络）也不弹错误：卡片里说「暂时查不到」就够了
    updateResult.value = { error: 'unreachable', current_parsed: true }
  } finally {
    checkingUpdate.value = false
  }
}

// ---------- 数据体检 ----------

const healthLoaded = ref(false)
const loadingHealth = ref(false)
// 一份报告的形状：{total_students, checked_at, groups: [{key, label, level, items}]}
const health = reactive({ total_students: 0, checked_at: null, groups: [] })

/** 所有卡片加起来多少条。卡片标题里的数字是各类分开算的，这个用于顶部汇总 */
const healthCount = computed(() =>
  health.groups.reduce((sum, group) => sum + group.items.length, 0)
)

// 清理孤儿文件：删的是磁盘上没人认领的文件，数据库一行不动
const cleaningOrphans = ref(false)

async function fetchHealth() {
  loadingHealth.value = true
  try {
    const data = await getDataHealth()
    health.total_students = data.total_students || 0
    health.checked_at = data.checked_at || null
    health.groups = data.groups || []
    healthLoaded.value = true
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '数据体检失败')
  } finally {
    loadingHealth.value = false
  }
}

async function handleCleanupOrphans(group) {
  const count = group.items.length
  try {
    await ElMessageBox.confirm(
      `将删除 ${count} 个没有任何记录引用的文件，删除后不可恢复。` +
        '数据库里的记录不会被修改，也不会让任何页面变成 404。',
      '清理孤儿文件',
      { type: 'warning', confirmButtonText: '清理', cancelButtonText: '取消' }
    )
  } catch (e) {
    return // 用户取消
  }

  cleaningOrphans.value = true
  try {
    // 不传 domains：后端自己按目录白名单重算一遍孤儿，不信任前端这份列表
    const result = await cleanupOrphanFiles()
    ElMessage.success(
      `已删除 ${result.deleted} 个文件，释放 ${formatFileSize(result.freed_bytes)}`
      + (result.skipped_domains?.length ? `，${result.skipped_domains.length} 个目录因引用异常跳过` : '')
    )
    await fetchHealth()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '清理失败')
  } finally {
    cleaningOrphans.value = false
  }
}

/** 跳到学生名单并直接弹开这个学生的详情（学生名单页认 ?open=<id>） */
function openStudent(id) {
  router.push({ path: '/students', query: { open: String(id) } })
}

/** 切到某个 tab 才拉它的数据 */
function handleTabChange(name) {
  if (name === 'ops' && !opsLoaded) fetchOpsConfig()
  // 体检每次都重查：脏数据是改完才没的，缓存住上次的结果反而误导人
  if (name === 'health') fetchHealth()
}

// 从侧边栏切到别的页面同样要拦：只防 tab 切走、不防跳走，等于没防
onBeforeRouteLeave(() => confirmLeaveOps())

onMounted(() => {
  fetchOpsConfig()
})
</script>

<style scoped>
/* ---------- 数据体检 ---------- */
.health-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 16px;
}

.health-summary {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.health-card {
  margin-bottom: 20px;
}

.health-card:last-child {
  margin-bottom: 0;
}

.health-card-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

/* 「一键清理」推到卡片头最右边，别和标签、条数挤在一起 */
.health-cleanup {
  margin-left: auto;
}

.health-count {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

/* ---------- 运维 ---------- */
.ops-wrap {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.ops-block {
  padding: 16px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}

.ops-block-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.ops-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.ops-version {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.ops-version strong {
  font-size: 15px;
  color: var(--el-text-color-primary);
}

.ops-note {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.ops-upgrade {
  margin-top: 12px;
  padding: 12px;
  border-radius: 8px;
  background: var(--el-fill-color-lighter);
}

.ops-upgrade .tip {
  margin: 8px 0 0;
}

.ops-code {
  padding: 2px 6px;
  border-radius: 4px;
  background: var(--el-fill-color);
  font-family: monospace;
  font-size: 12px;
  word-break: break-all;
}

.ops-link {
  margin-left: 12px;
  font-size: 13px;
  color: var(--el-color-primary);
  text-decoration: none;
}

.ops-checked {
  margin-top: 10px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.ops-form :deep(.el-form-item) {
  margin-bottom: 14px;
}

.ops-label {
  display: inline-flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: 6px;
  white-space: nowrap;
}

/* el-input-number 默认把数字居中；和相邻的文本框保持左对齐 */
.ops-form :deep(.el-input-number .el-input__inner) {
  text-align: left;
}

.ops-field {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  width: 100%;
}

.ops-input {
  width: 320px;
  max-width: 100%;
}

.ops-help {
  flex: 1 1 260px;
  min-width: 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}

.ops-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.ops-actions .tip {
  margin: 0;
}

.ops-env-row {
  padding: 10px 0;
  border-top: 1px dashed var(--el-border-color-lighter);
}

.ops-env-row:first-of-type {
  border-top: none;
}

.ops-env-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 4px;
}

.ops-env-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-regular);
}

.tip {
  margin-top: 12px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
</style>
