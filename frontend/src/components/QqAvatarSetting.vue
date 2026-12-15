<template>
  <div class="channel-block">
    <el-collapse v-model="active">
      <el-collapse-item name="qq-avatar">
        <template #title>
          <span class="collapse-title">使用 QQ 头像</span>
          <span class="collapse-badge">{{ enabled ? '已开启' : '未开启' }}</span>
        </template>

        <p class="desc">
          <template v-if="qq">
            打开后将使用个人档案中登记的QQ（{{ qq }}）的头像。关闭时右上角使用个人档案照片。
          </template>
          <template v-else>
            个人档案中还没有登记有效的 QQ 号，请先到「基本信息」提交修改申请，登记后再来开启。
          </template>
        </p>

        <div class="actions">
          <el-switch
            :model-value="enabled"
            :loading="saving"
            :disabled="!qq || saving"
            aria-label="使用 QQ 头像"
            @change="handleToggle"
          />
          <el-button
            size="small"
            :loading="refreshing"
            :disabled="!enabled || !qq"
            @click="handleRefresh"
          >
            刷新头像
          </el-button>
        </div>
      </el-collapse-item>
    </el-collapse>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getQqAvatarSetting, setQqAvatarSetting, refreshQqAvatar } from '@/api/auth'
import { useUserStore } from '@/store/user'

const userStore = useUserStore()
const active = ref([])
const enabled = ref(false)
const qq = ref('')
const saving = ref(false)
const refreshing = ref(false)

async function load() {
  try {
    const data = await getQqAvatarSetting()
    enabled.value = !!data?.enabled
    qq.value = data?.qq || ''
  } catch {
    // 读不到设置时保持关闭状态，不影响账户设置里的其它功能
  }
}

async function syncAvatar() {
  // 顶栏头像取自 userStore.info，开关或缓存变化后要重新同步一次
  await userStore.fetchMe()
}

async function handleToggle(next) {
  saving.value = true
  try {
    const res = await setQqAvatarSetting(!!next)
    enabled.value = !!next
    if (res?.message) ElMessage.success(res.message)
    await syncAvatar()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '保存失败，请稍后再试')
  } finally {
    saving.value = false
  }
}

async function handleRefresh() {
  refreshing.value = true
  try {
    const res = await refreshQqAvatar()
    if (res?.message) ElMessage.success(res.message)
    await syncAvatar()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '刷新失败，请稍后再试')
  } finally {
    refreshing.value = false
  }
}

onMounted(load)
</script>

<style scoped>
/* 父组件 MyInfo.vue 的样式是 scoped 的，跨组件不生效，所以这里自带一份 */
.collapse-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.collapse-badge {
  margin-left: 8px;
  padding: 1px 8px;
  border-radius: 10px;
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
  font-size: 12px;
  font-weight: 400;
}

.desc {
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}

.actions {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 12px 0 0;
}
</style>
