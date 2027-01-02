<template>
  <div v-loading="loading" class="notify-admin">
    <template v-if="settings">
      <!-- 电子邮件 -->
      <section class="notify-card">
        <div class="card-head">
          <span class="card-title">电子邮件</span>
          <el-switch v-model="form.email_enabled" active-text="开启" inactive-text="关闭" />
        </div>
        <div class="card-stats">
          已开启：<strong>{{ settings.email.enabled_users }}</strong> / {{ settings.email.total_users }} 人
        </div>
        <p class="tip">
          关闭全局开关后，所有账号的邮件通知都会暂停发送，个人设置保留；重新开启后自动恢复。
        </p>
        <el-alert
          v-if="!settings.email.smtp_enabled"
          type="warning"
          :closable="false"
          show-icon
          style="margin: 10px 0;"
          title="SMTP 尚未配置，即使开启也无法发信"
          description="请先在「全局配置 → 邮件通知（SMTP）」中配置发信服务。"
        />
        <div class="card-actions">
          <el-button size="small" plain :loading="forcing === 'on'" @click="handleForceEmail(true)">
            强制开启所有人的邮件通知
          </el-button>
          <el-button size="small" plain :loading="forcing === 'off'" @click="handleForceEmail(false)">
            强制关闭所有人的邮件通知
          </el-button>
        </div>
        <p class="tip">强制操作会直接改写所有账号的邮件通知开关，用户之后仍可自己重新开关。</p>
      </section>

      <!-- Webhook -->
      <section class="notify-card">
        <div class="card-head">
          <span class="card-title">Webhook</span>
          <el-switch v-model="form.webhook_enabled" active-text="开启" inactive-text="关闭" />
        </div>
        <div class="card-stats">
          已开启：<strong>{{ settings.webhook.enabled_users }}</strong> / {{ settings.webhook.total_users }} 人
        </div>
        <p class="tip">
          Webhook 全局开关只控制个人 Webhook；全局 Webhook 不受该开关和域名白名单限制（仍会校验 HTTPS 与公网 IP）。
        </p>
        <el-form label-width="140px" class="webhook-form" @submit.prevent>
          <el-form-item label="域名白名单">
            <el-input
              v-model="form.webhook_domains"
              type="textarea"
              :rows="3"
              placeholder="每行一个域名，例如 example.com&#10;留空表示不限制域名"
            />
            <span class="help">
              只作用于个人 Webhook 及其测试发送：填写后只允许这些域名及其子域名，仍会执行 HTTPS 与公网 IP 校验；留空默认全部放通。
            </span>
          </el-form-item>
          <el-form-item label="全局 Webhook 地址">
            <el-input v-model="form.global_webhook_url" placeholder="https://…（留空关闭）" clearable />
            <span class="help">
              配置后，任何人的站内信都会向该地址 POST 一次；发给域外账号的通知不会请求全局 Webhook。
            </span>
          </el-form-item>
          <el-form-item label="全局 Webhook 模板">
            <el-input
              v-model="form.global_webhook_template"
              type="textarea"
              :rows="10"
              :placeholder="settings.webhook.default_global_template"
            />
            <span class="help">
              JSON 对象，留空使用内置默认模板。可用占位符：{{ placeholderText }}（后五项取自收件人档案）。
            </span>
          </el-form-item>
          <el-form-item label="全局 Webhook 请求头">
            <el-input
              v-model="form.global_webhook_headers"
              type="textarea"
              :rows="4"
              placeholder='{"Authorization": "Bearer xxx"}'
            />
            <span class="help">
              JSON 键值对，留空表示不带额外请求头；值只能使用可见 ASCII 字符，Host、Content-Type 等系统请求头不可自定义。
            </span>
          </el-form-item>
        </el-form>
      </section>

      <!-- 简单开关渠道 -->
      <section v-for="item in simpleChannels" :key="item.key" class="notify-card">
        <div class="card-head">
          <span class="card-title">{{ item.label }}</span>
          <el-switch v-model="form[item.formKey]" active-text="开启" inactive-text="关闭" />
        </div>
        <div class="card-stats">
          已开启：<strong>{{ item.stats.enabled_users }}</strong> / {{ item.stats.total_users }} 人
        </div>
        <p class="tip">{{ item.desc }}</p>
      </section>

      <!-- 天气提醒 -->
      <section class="notify-card">
        <div class="card-head">
          <span class="card-title">天气提醒</span>
          <el-switch v-model="form.weather_enabled" active-text="开启" inactive-text="关闭" />
        </div>
        <div class="card-stats">
          已开启：<strong>{{ settings.weather.enabled_users }}</strong> / {{ settings.weather.total_users }} 人
        </div>
        <p class="tip">
          关闭后所有人的个人天气提醒都会暂停推送，个人设置保留；不影响首页天气卡和管理员天气横幅。
        </p>
        <div class="weather-force">
          <div class="force-title">按指定配置强制开启</div>
          <p class="tip">
            只应用到尚未开启天气提醒的账号；已经开启的账号会保留自己的配置，不会被覆盖。
          </p>
          <WeatherRuleForm :rule="weatherRule" :meta="weatherMeta" show-quiet />
          <div class="card-actions">
            <el-button
              size="small"
              plain
              :loading="forcingWeather === 'on'"
              @click="handleForceWeather(true)"
            >
              按以上配置强制开启所有人的提醒
            </el-button>
            <el-button
              size="small"
              plain
              :loading="forcingWeather === 'off'"
              @click="handleForceWeather(false)"
            >
              强制关闭所有人的天气提醒
            </el-button>
          </div>
        </div>
        <p class="tip">强制关闭所有人的天气提醒会保留每个人已保存的天气条件，之后可自行重新开启。</p>
      </section>

      <!-- 浏览器通知 -->
      <section class="notify-card">
        <div class="card-head">
          <span class="card-title">浏览器通知（Web Push）</span>
        </div>
        <div class="card-stats">
          已开启：<strong>{{ settings.browser.enabled_users }}</strong> / {{ settings.browser.total_users }} 人
          （共 {{ settings.browser.subscriptions }} 条设备订阅）
        </div>
        <div class="card-actions">
          <el-button
            size="small"
            type="danger"
            plain
            :loading="revoking"
            :disabled="settings.browser.subscriptions === 0"
            @click="handleRevokeAll"
          >
            一键吊销全部浏览器通知订阅
          </el-button>
        </div>
        <p class="tip">
          吊销后会删除所有设备的浏览器推送订阅，所有账号都将停止收到浏览器通知，需要重新开启订阅。
        </p>
      </section>

      <div class="panel-actions">
        <el-button type="primary" :loading="saving" @click="handleSave">保存设置</el-button>
        <el-button :disabled="saving" @click="fetchSettings()">放弃修改</el-button>
        <span class="tip">保存后立即生效，不需要重启后端。</span>
      </div>
    </template>
    <el-empty v-else-if="!loading" description="消息通知设置加载失败" />
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  getNotifySettings,
  saveNotifySettings,
  forceEmailNotify,
  revokeAllWebPush,
  forceWeatherNotify
} from '@/api/admin'
import WeatherRuleForm from '@/components/WeatherRuleForm.vue'

const loading = ref(false)
const saving = ref(false)
// '' | 'on' | 'off'，用来只让被点击的那个强制按钮转圈
const forcing = ref('')
const forcingWeather = ref('')
const revoking = ref(false)
const settings = ref(null)

const form = reactive({
  email_enabled: true,
  bark_enabled: true,
  webhook_enabled: true,
  pushplus_enabled: true,
  serverchan_enabled: true,
  weather_enabled: true,
  webhook_domains: '',
  global_webhook_url: '',
  global_webhook_template: '',
  global_webhook_headers: ''
})

// 管理员强制开启天气提醒时使用的配置；默认值由后端下发
const weatherRule = reactive({
  conditions: ['rain'],
  rain_threshold: 60,
  heat_threshold: 35,
  cold_threshold: 0,
  wind_threshold: 39,
  window: 'tomorrow',
  quiet_start: 22,
  quiet_end: 7
})
const weatherMeta = reactive({ conditions: [], windows: [] })

const placeholderText = computed(() => {
  const keys = settings.value?.webhook?.placeholders || []
  return keys.map((key) => `{{${key}}}`).join('、')
})

const simpleChannels = computed(() => {
  const data = settings.value
  if (!data) return []
  return [
    {
      key: 'bark',
      label: 'Bark 推送',
      formKey: 'bark_enabled',
      stats: data.bark,
      desc: '关闭后所有账号的 Bark 推送都会暂停发送，个人已保存的设备 ID 保留。'
    },
    {
      key: 'pushplus',
      label: 'PushPlus 推送',
      formKey: 'pushplus_enabled',
      stats: data.pushplus,
      desc: '关闭后所有账号的 PushPlus 推送都会暂停发送，个人 Token 保留。'
    },
    {
      key: 'serverchan',
      label: 'Server酱（Turbo）',
      formKey: 'serverchan_enabled',
      stats: data.serverchan,
      desc: '关闭后所有账号的 Server酱推送都会暂停发送，个人 SendKey 保留。'
    }
  ]
})

function applyData(data, keepWeatherRule = false) {
  settings.value = data
  form.email_enabled = !!data.email.enabled
  form.bark_enabled = !!data.bark.enabled
  form.webhook_enabled = !!data.webhook.enabled
  form.pushplus_enabled = !!data.pushplus.enabled
  form.serverchan_enabled = !!data.serverchan.enabled
  form.weather_enabled = !!data.weather?.enabled
  form.webhook_domains = data.webhook.domains || ''
  form.global_webhook_url = data.webhook.global_url || ''
  form.global_webhook_template = data.webhook.global_template || ''
  form.global_webhook_headers = data.webhook.global_headers || ''
  if (!keepWeatherRule) {
    const defaults = data.weather?.defaults || {}
    weatherRule.conditions = defaults.conditions || ['rain']
    weatherRule.rain_threshold = defaults.rain_threshold ?? 60
    weatherRule.heat_threshold = defaults.heat_threshold ?? 35
    weatherRule.cold_threshold = defaults.cold_threshold ?? 0
    weatherRule.wind_threshold = defaults.wind_threshold ?? 39
    weatherRule.window = defaults.window || 'tomorrow'
    weatherRule.quiet_start = defaults.quiet_start ?? 22
    weatherRule.quiet_end = defaults.quiet_end ?? 7
    weatherMeta.conditions = data.weather?.available_conditions || []
    weatherMeta.windows = data.weather?.windows || []
  }
}

async function fetchSettings(showError = true, keepWeatherRule = false) {
  loading.value = true
  try {
    applyData(await getNotifySettings(), keepWeatherRule)
  } catch (e) {
    if (showError) ElMessage.error(e?.response?.data?.detail || '消息通知设置加载失败')
  } finally {
    loading.value = false
  }
}

async function handleSave() {
  saving.value = true
  try {
    const data = await saveNotifySettings({ ...form })
    applyData(data, true)
    ElMessage.success('已保存，立即生效')
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '保存失败')
  } finally {
    saving.value = false
  }
}

async function handleForceEmail(enabled) {
  const action = enabled ? '开启' : '关闭'
  try {
    await ElMessageBox.confirm(
      `将强制${action}所有账号的邮件通知开关，确定继续吗？`,
      `强制${action}邮件通知`,
      { type: 'warning', confirmButtonText: '确定', cancelButtonText: '取消' }
    )
  } catch (e) {
    return
  }
  forcing.value = enabled ? 'on' : 'off'
  try {
    const res = await forceEmailNotify(enabled)
    ElMessage.success(res.message || `已强制${action}`)
    await fetchSettings(false)
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || `强制${action}失败`)
  } finally {
    forcing.value = ''
  }
}

async function handleForceWeather(enabled) {
  if (enabled && !weatherRule.conditions.length) {
    ElMessage.warning('请至少选择一种天气条件')
    return
  }
  const title = enabled ? '强制开启所有人的天气提醒' : '强制关闭所有人的天气提醒'
  const tip = enabled
    ? '将按当前选择的配置开启所有尚未开启天气提醒的账号；已经开启的账号配置不会被覆盖。确定继续吗？'
    : '将关闭所有人的天气提醒，个人已保存的天气条件会保留。确定继续吗？'
  try {
    await ElMessageBox.confirm(tip, title, {
      type: 'warning', confirmButtonText: '确定', cancelButtonText: '取消'
    })
  } catch (e) {
    return
  }
  forcingWeather.value = enabled ? 'on' : 'off'
  try {
    const res = await forceWeatherNotify({ enabled, ...weatherRule })
    ElMessage.success(res.message || title)
    await fetchSettings(false, true)
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || `${title}失败`)
  } finally {
    forcingWeather.value = ''
  }
}

async function handleRevokeAll() {
  try {
    await ElMessageBox.confirm(
      '将删除所有账号的全部浏览器通知订阅，所有设备都将停止收到浏览器通知，且需要重新开启。确定继续吗？',
      '一键吊销全部浏览器通知订阅',
      { type: 'warning', confirmButtonText: '吊销全部', cancelButtonText: '取消' }
    )
  } catch (e) {
    return
  }
  revoking.value = true
  try {
    const res = await revokeAllWebPush()
    ElMessage.success(res.message || '已吊销全部浏览器通知订阅')
    await fetchSettings(false)
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '吊销失败')
  } finally {
    revoking.value = false
  }
}

onMounted(() => fetchSettings())
</script>

<style scoped>
.notify-admin {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.notify-card {
  padding: 16px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}

.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 10px;
}

.card-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.card-stats {
  font-size: 13px;
  color: var(--el-text-color-regular);
}

.card-stats strong {
  color: var(--el-color-primary);
}

.card-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}

.webhook-form {
  margin-top: 12px;
}

.weather-force {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.force-title {
  margin-bottom: 4px;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.webhook-form :deep(.el-form-item) {
  margin-bottom: 14px;
}

.help {
  display: block;
  width: 100%;
  margin-top: 4px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}

.tip {
  margin-top: 8px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}

.panel-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.panel-actions .tip {
  margin: 0;
}

@media (max-width: 640px) {
  .webhook-form :deep(.el-form-item) {
    display: block;
  }
}
</style>
