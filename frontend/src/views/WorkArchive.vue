<template>
  <section class="page-card archive-entry">
    <div class="archive-heading">
      <div>
        <h3 class="page-title">工作存档</h3>
        <p>查阅获授权的工作文件，或在你负责的目录中上传和整理材料。</p>
      </div>
      <div class="archive-actions">
        <el-button v-if="accounts.length" @click="mappingVisible = true"
          >账号姓名对照</el-button
        >
        <el-button
          tag="a"
          href="/work-files/"
          target="_blank"
          rel="noopener"
          :disabled="Boolean(error) || preparing"
          >新窗口打开</el-button
        >
      </div>
    </div>
    <p v-if="error" class="archive-error" role="alert">{{ error }}</p>
    <div class="archive-frame-shell" v-loading="preparing">
      <iframe
        v-if="ready && !error"
        src="/work-files/"
        title="工作存档文件库"
        class="archive-frame"
        allow="clipboard-read; clipboard-write"
      />
    </div>
  </section>

  <el-dialog
    v-model="mappingVisible"
    title="账号姓名对照"
    width="min(620px, 94vw)"
  >
    <p class="archive-tip">
      Quantum 用户管理中使用 OA 登录名：学生为学号，域外账号为登录名。
    </p>
    <el-table :data="accounts" max-height="420" size="small">
      <el-table-column prop="name" label="姓名" min-width="120" />
      <el-table-column prop="login_name" label="OA 登录名" min-width="150" />
      <el-table-column label="账号类型" width="110">
        <template #default="{ row }">
          {{ row.is_external ? '域外账号' : '学生账号' }}
        </template>
      </el-table-column>
    </el-table>
  </el-dialog>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import request, { errText } from '@/utils/request'

const preparing = ref(false)
const error = ref('')
const accounts = ref([])
const ready = ref(false)
const mappingVisible = ref(false)

async function prepare() {
  preparing.value = true
  error.value = ''
  try {
    const data = await request({ url: '/work-archive/prepare', method: 'post' })
    accounts.value = data.accounts || []
    ready.value = true
  } catch (e) {
    error.value = errText(e, '工作存档暂时不可用')
    ElMessage.error(error.value)
  } finally {
    preparing.value = false
  }
}

onMounted(prepare)
</script>

<style scoped>
.archive-entry {
  min-height: 680px;
}
.archive-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}
.archive-heading > div > p {
  line-height: 1.7;
}
.archive-actions {
  display: flex;
  flex: 0 0 auto;
  gap: 8px;
}
.archive-actions .el-button + .el-button {
  margin-left: 0;
}
.archive-error {
  color: var(--el-color-danger);
}
.archive-frame-shell {
  position: relative;
  min-height: 620px;
  height: calc(100vh - 255px);
  margin-top: 18px;
  overflow: hidden;
  border: 1px solid var(--el-border-color);
  border-radius: 8px;
  background: var(--el-bg-color);
}
.archive-frame {
  display: block;
  width: 100%;
  height: 100%;
  border: 0;
}
.archive-tip {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
@media (max-width: 720px) {
  .archive-heading {
    flex-direction: column;
  }
  .archive-frame-shell {
    min-height: 560px;
    height: calc(100vh - 310px);
  }
}
</style>
