<template>
  <div class="channel-block">
    <!-- 和 Bark / Webhook 一样默认折叠：这是配置凭据的入口，收起时看角标即可 -->
    <el-collapse v-model="active">
      <el-collapse-item :name="channel">
        <template #title>
          <span class="collapse-title">{{ title }}</span>
          <span class="collapse-badge" :class="{ off: !available || !savedToken }">
            {{ !available ? '已停用' : savedToken ? '已绑定' : '未绑定' }}
          </span>
        </template>

        <div class="panel-sub">{{ sub }}</div>

        <el-alert
          v-if="!available"
          type="info"
          :closable="false"
          show-icon
          style="margin-bottom: 16px;"
          title="管理员已暂时关闭此通知渠道，暂不可用"
        />

        <el-form :model="form" label-width="100px" :disabled="busy || !available">
          <el-form-item :label="tokenLabel">
            <el-input
              v-model="form.token"
              type="password"
              show-password
              clearable
              :placeholder="placeholder"
            />
          </el-form-item>
          <el-form-item v-if="savedToken" label="已读设置">
            <el-checkbox v-model="form.auto_read">推送成功即标记已读</el-checkbox>
            <div class="desc">
              服务返回推送成功后，把对应的站内信自动标为已读；推送失败时仍保留未读。
            </div>
          </el-form-item>
        </el-form>

        <div class="hint-note">{{ hint }}</div>

        <div class="actions">
          <el-button size="small" :disabled="!available" :loading="testing" @click="handleTest">
            发送测试
          </el-button>
          <el-button
            type="primary"
            size="small"
            :disabled="!available"
            :loading="saving"
            @click="handleSave"
          >
            保存
          </el-button>
          <el-button
            v-if="savedToken"
            link
            type="danger"
            size="small"
            :disabled="busy || !available"
            @click="handleUnbind"
          >
            解除绑定
          </el-button>
        </div>
      </el-collapse-item>
    </el-collapse>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  getPushPlusSetting,
  savePushPlusSetting,
  testPushPlus,
  getServerChanSetting,
  saveServerChanSetting,
  testServerChan
} from '@/api/notifyChannels'

const props = defineProps({
  // pushplus 或 serverchan，决定调用哪一组接口和文案
  channel: { type: String, required: true },
  title: { type: String, required: true },
  sub: { type: String, default: '' },
  tokenLabel: { type: String, default: 'Token' },
  placeholder: { type: String, default: '' },
  hint: { type: String, default: '' }
})

// 空数组 = 默认收起，和通知设置页其它渠道保持一致
const active = ref([])
const form = reactive({ token: '', auto_read: false })
// 库里已保存的凭据，只用于角标与「解除绑定」按钮，不参与提交
const savedToken = ref('')
const available = ref(true)
const saving = ref(false)
const testing = ref(false)
const busy = ref(false)

const isPushPlus = computed(() => props.channel === 'pushplus')

function api() {
  return isPushPlus.value
    ? {
        get: getPushPlusSetting,
        save: savePushPlusSetting,
        test: testPushPlus
      }
    : {
        get: getServerChanSetting,
        save: saveServerChanSetting,
        test: testServerChan
      }
}

async function load() {
  try {
    const data = await api().get()
    form.token = data.token || ''
    form.auto_read = !!data.auto_read
    savedToken.value = data.token || ''
    available.value = data.available !== false
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || `读取${props.title}设置失败`)
  }
}

async function doSave() {
  const token = form.token.trim()
  const autoRead = !!form.auto_read && !!token
  const res = await api().save(token, autoRead)
  form.token = token
  form.auto_read = autoRead
  savedToken.value = token
  return res
}

async function handleSave() {
  saving.value = true
  busy.value = true
  try {
    const res = await doSave()
    ElMessage.success(res.message || '已保存')
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '保存失败')
  } finally {
    saving.value = false
    busy.value = false
  }
}

async function handleTest() {
  testing.value = true
  busy.value = true
  try {
    // 先存再测：测试接口只发库里已存的凭据，不接受请求体直接传
    await doSave()
    const res = await api().test()
    ElMessage.success(res.message || '已发送')
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '发送失败')
  } finally {
    testing.value = false
    busy.value = false
  }
}

async function handleUnbind() {
  busy.value = true
  try {
    const res = await api().save('')
    form.token = ''
    form.auto_read = false
    savedToken.value = ''
    ElMessage.success(res.message || '已解除绑定')
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '解除绑定失败')
  } finally {
    busy.value = false
  }
}

onMounted(load)
</script>

<style scoped>
/* 父组件 MyInfo.vue 的样式是 scoped 的，跨组件不生效，这里自带一份 */
.panel-sub {
  margin-bottom: 12px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.desc {
  width: 100%;
  margin-top: 4px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}

.hint-note {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-top: 8px;
  line-height: 1.6;
}

.actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 12px 0 0 0;
}
</style>
