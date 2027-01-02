<template>
  <div class="channel-block">
    <!-- 和其他几个通知渠道一样：默认收起，标题行带「开 / 关」状态 -->
    <el-collapse v-model="active">
      <el-collapse-item name="weather">
        <template #title>
          <span class="collapse-title">天气提醒</span>
          <span class="collapse-badge" :class="{ off: !available || !rule.enabled }">
            {{ !available ? '已停用' : rule.enabled ? '已开启' : '未开启' }}
          </span>
        </template>

        <div class="panel-sub">按你选的条件定期看一次预报，命中就推给你</div>

        <el-alert
          v-if="!available"
          type="info"
          :closable="false"
          show-icon
          style="margin-bottom: 16px;"
          title="管理员已暂时关闭天气提醒功能，暂不可用"
        />

        <div v-loading="loading">
          <el-form label-width="96px" :disabled="!available">
            <el-form-item label="开启提醒">
              <el-switch v-model="rule.enabled" />
              <span class="rule-hint">关掉就什么都不会推</span>
            </el-form-item>
          </el-form>

          <WeatherRuleForm :rule="rule" :meta="meta" show-quiet :disabled="!available || !rule.enabled" />

          <div class="actions">
            <el-button type="primary" size="small" :disabled="!available" :loading="saving" @click="handleSave">
              保存
            </el-button>
          </div>

          <div class="desc rule-note">
            预报来自 {{ sourceLabel }}，是概率型数据：写着「可能有雨」不代表一定下。
            「官方预警」只在本站使用和风天气数据源时才有数据；位置由管理员在站点配置里
            指定（当前是本班级所在地）。
          </div>
        </div>
      </el-collapse-item>
    </el-collapse>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getWeatherNotify, saveWeatherNotify } from '@/api/weather'
import WeatherRuleForm from '@/components/WeatherRuleForm.vue'

// 空数组 = 收起。整页渠道都收起时，一屏能扫完五个渠道
const active = ref([])

const loading = ref(false)
const saving = ref(false)
// 管理员在「运行维护 → 消息通知」里的天气提醒全局开关
const available = ref(true)

// 字段名和后端一一对应；未加载完成时给一份保守默认值，避免表单项闪成空
const rule = reactive({
  enabled: false,
  conditions: ['rain'],
  rain_threshold: 60,
  heat_threshold: 35,
  cold_threshold: 0,
  wind_threshold: 39,
  window: 'tomorrow',
  quiet_start: 22,
  quiet_end: 7
})

// 可选条件 / 时段的中文标签由后端给，前端不另写一份
const meta = reactive({ conditions: [], windows: [] })
// 数据源名字也由后端给（换供应商时页面说明跟着变，不在前端写死）
const sourceLabel = ref('Open-Meteo')

async function load() {
  loading.value = true
  try {
    const data = await getWeatherNotify()
    rule.enabled = !!data.enabled
    rule.conditions = data.conditions || []
    rule.rain_threshold = data.rain_threshold
    rule.heat_threshold = data.heat_threshold
    rule.cold_threshold = data.cold_threshold
    rule.wind_threshold = data.wind_threshold
    rule.window = data.window || 'tomorrow'
    rule.quiet_start = data.quiet_start
    rule.quiet_end = data.quiet_end
    meta.conditions = data.available_conditions || []
    meta.windows = data.windows || []
    sourceLabel.value = data.source_label || 'Open-Meteo'
    available.value = data.available !== false
  } catch (e) {
    ElMessage.error('天气提醒设置加载失败')
  } finally {
    loading.value = false
  }
}

async function handleSave() {
  if (rule.enabled && !rule.conditions.length) {
    return ElMessage.warning('至少要选一种天气')
  }
  saving.value = true
  try {
    await saveWeatherNotify({ ...rule })
    ElMessage.success('已保存')
  } catch (e) {
    ElMessage.error('保存失败')
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<style scoped>
/* 父组件的样式是 scoped 的，跨组件不生效，这几个类得自带一份
   （同 EmailNotifySetting / WebhookSetting 的写法） */
.panel-sub {
  margin-bottom: 12px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.rule-hint {
  margin-left: 12px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 4px 0 0;
}

.desc {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.rule-note {
  margin-top: 12px;
  line-height: 1.7;
  color: var(--el-text-color-placeholder);
}
</style>
