<!--
  建日程时那场「配套签到」的设置
  默认值全部由日程推导，这里只负责让用户改；不改就原样提交。
-->
<template>
  <el-dialog
    :model-value="modelValue"
    title="配套签到"
    width="min(560px, calc(100% - 24px))"
    append-to-body
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <el-form label-width="84px" label-position="left">
      <el-form-item label="签到方式">
        <el-radio-group v-model="form.mode">
          <el-radio-button value="fixed">固定链接</el-radio-button>
          <el-radio-button value="rolling">滚动二维码</el-radio-button>
        </el-radio-group>
      </el-form-item>
      <el-form-item v-if="form.mode === 'rolling'" label="刷新间隔">
        <el-select v-model="form.qr_interval" style="width: 150px;">
          <el-option v-for="s in [20, 30, 45]" :key="s" :label="s + '秒'" :value="s" />
        </el-select>
      </el-form-item>
      <el-form-item label="标题">
        <el-input v-model="form.title" maxlength="100" :placeholder="scheduleTitle" />
      </el-form-item>
      <el-form-item label="说明">
        <el-input v-model="form.remark" type="textarea" :rows="2" maxlength="500" placeholder="选填" />
      </el-form-item>
      <el-form-item label="开始时间">
        <el-date-picker
          v-model="form.start_at"
          type="datetime"
          :placeholder="defaultStart"
          format="YYYY-MM-DD HH:mm"
          value-format="YYYY-MM-DD HH:mm"
          style="width: 100%;"
        />
      </el-form-item>
      <el-form-item label="截止时间">
        <el-date-picker
          v-model="form.end_at"
          type="datetime"
          :placeholder="defaultEnd"
          format="YYYY-MM-DD HH:mm"
          value-format="YYYY-MM-DD HH:mm"
          style="width: 100%;"
        />
      </el-form-item>
      <el-form-item label="宽限期">
        <el-input-number v-model="form.grace_minutes" :min="0" :max="1440" :precision="0" controls-position="right" style="width: 120px;" />
        <span class="cc-tip">分钟</span>
      </el-form-item>
      <el-form-item label="迟到期">
        <el-input-number v-model="form.late_minutes" :min="0" :max="1440" :precision="0" controls-position="right" style="width: 120px;" />
        <span class="cc-tip">分钟</span>
      </el-form-item>
      <el-form-item label="开始时提醒">
        <el-switch v-model="form.notify_on_start" />
      </el-form-item>
      <el-form-item label="要求拍照">
        <el-switch v-model="form.require_photo" />
      </el-form-item>
      <el-form-item label="要求定位">
        <el-switch v-model="form.useLocation" :disabled="!hasCoords" />
        <span v-if="!hasCoords" class="cc-tip">日程没有地点坐标</span>
      </el-form-item>
      <el-form-item v-if="form.useLocation && hasCoords" label="半径">
        <el-input-number v-model="form.radius_m" :min="100" :max="10000" :precision="0" controls-position="right" style="width: 120px;" />
        <span class="cc-tip">米</span>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="reset">恢复默认</el-button>
      <span style="flex: 1"></span>
      <el-button type="primary" @click="emit('update:modelValue', false)">完成</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, reactive, watch } from 'vue'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  config: { type: Object, default: () => ({}) },
  scheduleTitle: { type: String, default: '' },
  scheduleStart: { type: String, default: '' },   // YYYY-MM-DD HH:mm
  scheduleLat: { type: Number, default: null },
  scheduleLng: { type: Number, default: null },
})
const emit = defineEmits(['update:modelValue', 'update:config'])

const hasCoords = computed(
  () => props.scheduleLat != null && props.scheduleLng != null
)

/** 开始 = 日程前 10 分钟；跨日也算得对，用纯字符串日期做算术 */
const defaultStart = computed(() => shift(props.scheduleStart, -10))
const defaultEnd = computed(() => props.scheduleStart || '')

function shift(value, minutes) {
  if (!value) return ''
  const [date, time] = value.split(' ')
  const [h, m] = (time || '00:00').split(':').map(Number)
  const total = h * 60 + m + minutes
  const dayShift = Math.floor(total / 1440)
  const rest = ((total % 1440) + 1440) % 1440
  const base = new Date(`${date}T00:00:00`)
  base.setDate(base.getDate() + dayShift)
  const pad = (n) => String(n).padStart(2, '0')
  return `${base.getFullYear()}-${pad(base.getMonth() + 1)}-${pad(base.getDate())} `
    + `${pad(Math.floor(rest / 60))}:${pad(rest % 60)}`
}

const DEFAULT = () => ({
  mode: 'fixed',
  qr_interval: 30,
  title: '',
  remark: '',
  start_at: '',
  end_at: '',
  grace_minutes: 5,
  late_minutes: 5,
  notify_on_start: true,
  require_photo: false,
  camera_only: true,
  useLocation: false,
  radius_m: 500,
})

const form = reactive(DEFAULT())

// 每次打开都从外面那份配置灌进来；空白项保持空，表示「跟日程走」
watch(
  () => props.modelValue,
  (open) => {
    if (!open) return
    Object.assign(form, DEFAULT(), props.config || {})
  }
)

watch(
  form,
  () => emit('update:config', { ...form }),
  { deep: true }
)

function reset() {
  Object.assign(form, DEFAULT())
}
</script>

<style scoped>
.cc-tip {
  margin-left: 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
</style>
