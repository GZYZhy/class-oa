<template>
  <div class="checklists-page">
    <div v-if="!sheet" class="page-card">
      <div class="cl-heading">
        <div class="cl-sheet-title">
          <h3 class="page-title">电子名单</h3>
        </div>
        <el-button type="primary" @click="openConfig('create')"
          ><el-icon><Plus /></el-icon>新建名单</el-button
        >
      </div>
      <div class="cl-toolbar">
        <el-input
          v-model="keyword"
          placeholder="搜索名单标题"
          clearable
          @keyup.enter="loadList(1)"
          @clear="loadList(1)"
        />
        <el-select v-model="listState" @change="loadList(1)"
          ><el-option label="全部名单" value="all" /><el-option
            label="使用中"
            value="active" /><el-option label="已归档" value="archived"
        /></el-select>
        <el-button @click="loadList(1)">查询</el-button>
      </div>
      <ListFeedback
        :error="listError"
        :loading="listLoading"
        @retry="loadList()"
      />
      <el-table
        v-if="!listError"
        :data="lists"
        v-loading="listLoading"
        empty-text="还没有可管理的名单，点击右上角新建"
        @row-click="(row) => openSheet(row.id)"
      >
        <el-table-column label="名单" min-width="220" align="center"
          ><template #default="{ row } = {}"
            ><template v-if="row"
              ><el-button link type="primary" @click.stop="openSheet(row.id)">{{
                row.title
              }}</el-button>
              <div class="cl-muted cl-description">
                {{ row.description }}
              </div></template
            ></template
          ></el-table-column
        >
        <el-table-column label="规模" width="125"
          ><template #default="{ row } = {}"
            ><template v-if="row"
              >{{ row.member_count }} 人 / {{ row.column_count }} 项</template
            ></template
          ></el-table-column
        >
        <el-table-column label="已完成 / 应完成" width="150"
          ><template #default="{ row } = {}"
            ><template v-if="row"
              >{{ row.done }} / {{ row.done + row.pending }}</template
            ></template
          ></el-table-column
        >
        <el-table-column prop="creator_name" label="负责人" width="95" />
        <el-table-column label="状态" width="95"
          ><template #default="{ row } = {}"
            ><template v-if="row"
              ><el-tag :type="row.archived ? 'info' : 'success'">{{
                row.archived ? '已归档' : '使用中'
              }}</el-tag></template
            ></template
          ></el-table-column
        >
        <el-table-column label="最近更新" width="165"
          ><template #default="{ row } = {}"
            ><template v-if="row">{{
              dateText(row.updated_at)
            }}</template></template
          ></el-table-column
        >
        <el-table-column label="操作" width="82" align="center" fixed="right">
          <template #default="{ row } = {}">
            <el-button v-if="row" link type="primary" @click.stop="openSheet(row.id)">详情</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination
        v-if="listTotal > 20"
        layout="prev, pager, next"
        :total="listTotal"
        :page-size="20"
        v-model:current-page="listPage"
        @current-change="loadList($event)"
      />
    </div>

    <div v-else class="page-card cl-sheet">
      <div class="cl-detail-head">
        <el-button text class="cl-back" :disabled="saving" @click="back"
          ><el-icon><ArrowLeft /></el-icon>返回</el-button
        >
        <div class="cl-title-line">
          <h3 class="page-title">{{ sheet.title }}</h3>
          <el-tag :type="sheet.archived ? 'info' : 'success'">{{
            sheet.archived ? '已归档' : '使用中'
          }}</el-tag
          ><RefreshTicker
            v-if="!sheet.archived"
            :busy="refreshing"
            :paused="
              saving ||
              configVisible ||
              cellVisible ||
              historyVisible ||
              shareVisible
            "
            @refresh="refreshSheet()"
          />
        </div>
        <div class="cl-detail-tools">
          <span
            role="status"
            :class="['cl-save', saveState === '保存失败' && 'cl-failed']"
            >{{ saving ? '保存中…' : saveState }}</span
          >
          <el-button @click="openHistory">历史</el-button>
          <el-button
            :loading="exporting"
            title="导出整张名单，包含筛选隐藏的人员"
            @click="exportExcel"
            >导出</el-button
          >
          <el-dropdown @command="sheetAction" :disabled="saving"
            ><el-button
              >更多<el-icon><ArrowDown /></el-icon></el-button
            ><template #dropdown
              ><el-dropdown-menu>
                <el-dropdown-item command="share">分享</el-dropdown-item>
                <el-dropdown-item command="copy">复制为新名单</el-dropdown-item>
                <el-dropdown-item
                  v-if="sheet.can_configure && !sheet.archived"
                  command="settings"
                  >名单设置</el-dropdown-item
                >
                <el-dropdown-item
                  v-if="sheet.can_configure"
                  command="archive"
                  >{{
                    sheet.archived ? '重新开放' : '归档名单'
                  }}</el-dropdown-item
                >
                <el-dropdown-item
                  v-if="sheet.can_configure"
                  command="delete"
                  divided
                  >永久删除</el-dropdown-item
                >
              </el-dropdown-menu></template
            ></el-dropdown
          >
        </div>
      </div>
      <p v-if="sheet.description" class="cl-sheet-description">
        {{ sheet.description }}
      </p>
      <p class="cl-muted">
        {{ sheet.scope_label }} · {{ sheet.members.length }} 人，{{
          sheet.columns.length
        }}
        项 · 负责人 {{ sheet.creator_name
        }}<template v-if="sheet.managers.length">
          · 共同管理
          {{ sheet.managers.map((m) => m.name).join('、') }}</template
        >
      </p>
      <el-alert
        v-if="!sheet.can_write && !sheet.archived"
        title="只读名单，创建人、共同管理人及管理员可以登记。"
        type="info"
        :closable="false"
      />
      <el-alert
        v-if="sheet.archived"
        title="本名单已归档，只能查看和导出。负责人或管理员可重新开放。"
        type="info"
        :closable="false"
      />
      <el-alert
        v-if="sheetError"
        :title="sheetError"
        type="error"
        :closable="false"
      />
      <div class="cl-toolbar cl-filter">
        <el-input
          v-model="personSearch"
          placeholder="搜索姓名或学号"
          clearable
        />
        <el-select v-model="personState" aria-label="完成状态"
          ><el-option label="全部人员" value="all" /><el-option
            label="未完成"
            value="pending" /><el-option
            label="已完成"
            value="done" /><el-option label="无需办理" value="na"
        /></el-select>
        <el-select
          v-model="filterColumn"
          aria-label="筛选事项"
          clearable
          placeholder="全部事项"
          ><el-option
            v-for="col in sheet.columns"
            :key="col.id"
            :label="col.title"
            :value="col.id"
        /></el-select>
        <el-button text @click="resetFilters">重置</el-button>
        <span class="cl-filter-summary" role="status"
          >{{ filterSummary }} · 显示 {{ visibleMembers.length }} /
          {{ sheet.members.length }} 人</span
        >
      </div>
      <div v-if="sheet.can_write && !sheet.archived" class="cl-bulk">
        <span>已选 {{ selectedVisible.length }} 人</span>
        <el-select v-model="bulkColumn" placeholder="选择批量登记的事项"
          ><el-option
            v-for="col in sheet.columns"
            :key="col.id"
            :label="col.title"
            :value="col.id"
        /></el-select>
        <el-select v-model="bulkStatus"
          ><el-option
            v-for="(label, value) in CHECKLIST_STATES"
            :key="value"
            :label="label"
            :value="value"
        /></el-select>
        <el-button
          :disabled="saving || !bulkColumn || !selectedVisible.length"
          @click="bulkRegister"
          >批量登记</el-button
        >
        <span class="cl-muted">仅影响选中且当前可见的人员，原备注保留</span>
      </div>
      <div class="cl-grid-wrap">
        <table class="cl-grid">
          <thead>
            <tr>
              <th v-if="sheet.can_write && !sheet.archived" class="cl-check">
                <input
                  type="checkbox"
                  aria-label="选择当前显示的全部人员"
                  :checked="
                    visibleMembers.length > 0 &&
                    selectedVisible.length === visibleMembers.length
                  "
                  :disabled="saving || !visibleMembers.length"
                  @change="selectAll($event.target.checked)"
                />
              </th>
              <th class="cl-person">
                学生<span class="cl-muted">按学号排列</span>
              </th>
              <th v-for="col in sheet.columns" :key="col.id">
                <div class="cl-column-title">
                  <span :title="col.title">{{ col.title }}</span>
                  <el-popover
                    v-if="col.description"
                    trigger="click"
                    placement="bottom"
                    :width="220"
                  >
                    <p class="cl-column-description">{{ col.description }}</p>
                    <template #reference>
                      <button
                        type="button"
                        class="cl-column-icon"
                        aria-label="查看事项说明"
                        title="查看事项说明"
                      >
                        <el-icon><InfoFilled /></el-icon>
                      </button>
                    </template>
                  </el-popover>
                </div>
                <div class="cl-column-meta">
                  <span class="cl-col-count"
                    >{{ columnProgress(col.id).label }} 已完成</span
                  >
                  <button
                    type="button"
                    class="cl-column-icon"
                    aria-label="复制未完成名单"
                    title="复制未完成名单"
                    @click="copyPending(col)"
                  >
                    <el-icon><CopyDocument /></el-icon>
                  </button>
                </div>
              </th>
              <th class="cl-progress">完成情况</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="member in visibleMembers" :key="member.id">
              <td v-if="sheet.can_write && !sheet.archived" class="cl-check">
                <input
                  v-model="selected"
                  type="checkbox"
                  :value="member.id"
                  :aria-label="'选择' + member.student_name"
                  :disabled="saving"
                />
              </td>
              <th scope="row" class="cl-person">
                <strong>{{ member.student_name }}</strong
                ><small>{{ member.student_no }}</small>
              </th>
              <td
                v-for="col in sheet.columns"
                :key="col.id"
                :class="['cl-cell', cellOf(member.id, col.id).status]"
              >
                <div class="cl-cell-inner">
                  <button
                    v-if="col.kind === 'text'"
                    class="cl-text-value"
                    :aria-label="cellLabel(member, col)"
                    :disabled="saving"
                    :title="cellTitle(cellOf(member.id, col.id))"
                    @click="editCell(member, col)"
                  >
                    {{
                      cellOf(member.id, col.id).status === 'na'
                        ? '不涉及'
                        : cellOf(member.id, col.id).text ||
                          (sheet.can_write && !sheet.archived
                            ? '填写'
                            : '未填写')
                    }}
                  </button>
                  <button
                    v-else
                    class="cl-mark"
                    :aria-label="cellLabel(member, col)"
                    :disabled="saving || sheet.archived || !sheet.can_write"
                    :title="cellTitle(cellOf(member.id, col.id))"
                    @click="toggleCell(member, col)"
                  >
                    {{
                      { done: '✓', na: '—', pending: '○' }[
                        cellOf(member.id, col.id).status
                      ]
                    }}
                  </button>
                  <button
                    class="cl-cell-menu"
                    :aria-label="
                      member.student_name + '／' + col.title + '详情'
                    "
                    @click="editCell(member, col)"
                  >
                    {{ cellOf(member.id, col.id).note ? '备注' : '···' }}
                  </button>
                </div>
              </td>
              <td class="cl-progress">
                <span
                  :class="{
                    'cl-complete':
                      memberProgress(member.id).total &&
                      !memberProgress(member.id).pending,
                  }"
                  >{{ memberProgress(member.id).label }}</span
                >
              </td>
            </tr>
            <tr v-if="!visibleMembers.length">
              <td :colspan="sheet.columns.length + 3" class="cl-empty">
                没有符合条件的人员
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="cl-legend">
        <span class="cl-complete">✓ 已完成</span><span>○ 未完成</span
        ><span>— 不涉及</span
        ><span
          >勾选事项点击圆圈登记；文字事项填写后即完成；「···」可查看详情和备注。</span
        >
      </p>
    </div>

    <el-dialog
      append-to-body
      v-model="configVisible"
      :title="
        configMode === 'edit'
          ? '名单设置'
          : configMode === 'copy'
            ? '复制为新名单'
            : '新建电子名单'
      "
      width="min(760px, 94vw)"
      :close-on-click-modal="false"
      :close-on-press-escape="!configSaving"
      :show-close="!configSaving"
    >
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="名单标题"
          ><el-input
            v-model="form.title"
            maxlength="120"
            placeholder="如：评奖材料收取"
        /></el-form-item>
        <el-form-item label="说明"
          ><el-input
            v-model="form.description"
            type="textarea"
            :rows="2"
            maxlength="2000"
            placeholder="如：请核对原件后登记，复印件统一收齐"
        /></el-form-item>
        <el-form-item label="登记事项（最多 20 项）">
          <div class="cl-column-editor">
            <div
              v-for="(col, index) in form.columns"
              :key="col.key"
              class="cl-column-row"
            >
              <span>{{ index + 1 }}</span
              ><el-select
                v-model="col.kind"
                :disabled="!!col.id"
                class="cl-kind"
                ><el-option label="勾选" value="check" /><el-option
                  label="文字"
                  value="text" /></el-select
              ><el-input
                v-model="col.title"
                maxlength="80"
                placeholder="事项名称，如：申请表"
              /><el-input
                v-model="col.description"
                maxlength="300"
                placeholder="要求（选填）"
              />
              <el-button
                text
                :disabled="index === 0"
                :aria-label="'上移事项' + (index + 1)"
                @click="moveColumn(index, -1)"
                >↑</el-button
              ><el-button
                text
                :disabled="index === form.columns.length - 1"
                :aria-label="'下移事项' + (index + 1)"
                @click="moveColumn(index, 1)"
                >↓</el-button
              >
              <el-button
                text
                type="danger"
                :disabled="form.columns.length <= 1"
                @click="form.columns.splice(index, 1)"
                >移除</el-button
              >
            </div>
            <el-button
              :disabled="form.columns.length >= 20"
              @click="form.columns.push(blankColumn())"
              >新增事项</el-button
            >
          </div>
        </el-form-item>
        <el-form-item
          :label="'人员范围（已选 ' + form.targets.length + ' 人）'"
        >
          <div class="cl-roster-editor" v-loading="rosterLoading">
            <div class="cl-actions">
              <el-button
                size="small"
                @click="form.targets = roster.map((s) => s.student_no)"
                >全班</el-button
              ><el-button
                size="small"
                @click="
                  form.targets = roster
                    .filter((s) => s.committee)
                    .map((s) => s.student_no)
                "
                >班委</el-button
              ><el-button
                size="small"
                @click="
                  form.targets = roster
                    .filter((s) => s.political_status === '共青团员')
                    .map((s) => s.student_no)
                "
                >团员</el-button
              ><el-button size="small" @click="form.targets = []"
                >全不选</el-button
              >
            </div>
            <el-input
              v-model="batchText"
              type="textarea"
              :rows="2"
              placeholder="每行一个学号或姓名；同名请使用学号"
            /><el-button size="small" @click="applyStudents"
              >解析并替换勾选</el-button
            >
            <p v-if="batchError" class="cl-failed">{{ batchError }}</p>
            <el-checkbox-group v-model="form.targets" class="cl-roster"
              ><el-checkbox
                v-for="person in availableMembers"
                :key="person.student_no"
                :value="person.student_no"
                >{{ person.name }}
                <small>{{ person.student_no }}</small></el-checkbox
              ></el-checkbox-group
            >
          </div>
        </el-form-item>
        <el-form-item label="共同管理人"
          ><el-select
            v-model="form.manager_nos"
            multiple
            placeholder="选择其他班委；管理员始终可管理"
            style="width: 100%"
            ><el-option
              v-for="person in managerOptions"
              :key="person.student_no"
              :value="person.student_no"
              :label="person.name" /></el-select
        ></el-form-item>
        <el-alert
          v-if="configMode === 'edit'"
          title="新增人员或事项默认未完成；移除会删除当前格子，修改历史保留。事项更名会保留原登记，变更材料种类请新增事项。"
          type="warning"
          :closable="false"
        />
        <el-alert
          v-if="configMode === 'copy'"
          title="仅复制标题、说明、事项及仍在校人员，登记全部重置，共同管理人重新指定。"
          type="info"
          :closable="false"
        />
        <el-alert
          v-if="configError"
          :title="configError"
          type="error"
          :closable="false"
        />
      </el-form>
      <template #footer
        ><el-button :disabled="configSaving" @click="configVisible = false"
          >取消</el-button
        ><el-button
          type="primary"
          :loading="configSaving"
          :disabled="rosterLoading"
          @click="saveConfig"
          >{{ configMode === 'edit' ? '保存设置' : '创建名单' }}</el-button
        ></template
      >
    </el-dialog>

    <el-dialog
      append-to-body
      v-model="cellVisible"
      class="checklist-cell-dialog"
      :title="cellHeading"
      width="min(440px, 94vw)"
      :close-on-click-modal="false"
    >
      <div>
        <p v-if="cellDescription" class="cl-muted cl-dialog-description">
          {{ cellDescription }}
        </p>
        <el-form label-position="top">
          <el-form-item
            v-if="cellKind === 'text'"
            label="文字内容（填写后即完成）"
            ><el-input
              v-model="cellForm.text"
              type="textarea"
              :rows="3"
              maxlength="500"
              show-word-limit
              :disabled="sheet?.archived || !sheet?.can_write"
              placeholder="请输入内容"
          /></el-form-item>
          <el-form-item :label="cellKind === 'text' ? '适用情况' : '登记状态'"
            ><el-radio-group
              v-model="cellForm.status"
              :disabled="sheet?.archived || !sheet?.can_write"
              ><template v-if="cellKind === 'text'"
                ><el-radio-button value="pending">需要填写</el-radio-button
                ><el-radio-button value="na" :disabled="!!cellForm.text?.trim()"
                  >不涉及</el-radio-button
                ></template
              ><template v-else
                ><el-radio-button
                  v-for="(label, value) in CHECKLIST_STATES"
                  :key="value"
                  :value="value"
                  >{{ label }}</el-radio-button
                ></template
              ></el-radio-group
            ></el-form-item
          >
          <el-form-item label="备注"
            ><el-input
              v-model="cellForm.note"
              type="textarea"
              :rows="3"
              maxlength="300"
              show-word-limit
              :disabled="sheet?.archived || !sheet?.can_write"
          /></el-form-item>
        </el-form>
        <p class="cl-muted">
          {{
            cellForm.updated_by
              ? '最后修改：' +
                cellForm.updated_by +
                ' ' +
                dateText(cellForm.updated_at)
              : '尚未登记'
          }}
        </p>
      </div>
      <template #footer
        ><div class="cl-dialog-actions">
          <el-button @click="cellVisible = false">关闭</el-button
          ><el-button
            v-if="!sheet?.archived && sheet?.can_write"
            type="primary"
            :loading="saving"
            @click="saveCell"
            >保存</el-button
          >
        </div></template
      >
    </el-dialog>
    <ShareLinkDialog
      v-model="shareVisible"
      :title="sheet?.title || ''"
      :link="shareLink"
      subtitle="登录后进入本名单；班委可查看，管理人可登记。"
    />
    <el-dialog
      append-to-body
      v-model="historyVisible"
      title="历史"
      width="min(760px, 94vw)"
    >
      <p class="cl-muted">
        记录随名单保留，清空系统操作日志不会清除这里的历史。
      </p>
      <el-alert
        v-if="historyError"
        :title="historyError"
        type="error"
        :closable="false"
      />
      <el-table
        :data="history.items"
        v-loading="historyLoading"
        max-height="460"
        empty-text="暂无修改历史"
        ><el-table-column label="时间 / 操作人" width="165"
          ><template #default="{ row } = {}"
            ><template v-if="row"
              >{{ dateText(row.created_at) }}
              <div>{{ row.operator_name }}</div></template
            ></template
          ></el-table-column
        ><el-table-column
          prop="action"
          label="操作"
          width="100" /><el-table-column
          prop="detail"
          label="内容"
          min-width="200"
      /></el-table>
      <el-pagination
        v-if="history.total > 30"
        :total="history.total"
        :page-size="30"
        v-model:current-page="historyPage"
        layout="prev, pager, next"
        @current-change="loadHistory"
      />
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Plus,
  ArrowLeft,
  ArrowDown,
  InfoFilled,
  CopyDocument,
} from '@element-plus/icons-vue'
import ListFeedback from '@/components/ListFeedback.vue'
import { getRoster } from '@/api/vote'
import {
  listChecklists,
  getChecklist,
  getChecklistStatus,
  createChecklist,
  configureChecklist,
  registerChecklist,
  archiveChecklist,
  deleteChecklist,
  checklistHistory,
} from '@/api/checklists'
import ShareLinkDialog from '@/components/ShareLinkDialog.vue'
import RefreshTicker from '@/components/RefreshTicker.vue'
import { copyText } from '@/utils/clipboard'
import {
  CHECKLIST_STATES,
  checklistProgress,
  checklistStudents,
} from '@/utils/checklists'
import { errText } from '@/utils/request'
import { downloadFile, blobErrorDetail } from '@/utils/download'

const route = useRoute(),
  router = useRouter()
const lists = ref([]),
  listTotal = ref(0),
  listPage = ref(1),
  keyword = ref(''),
  listState = ref('all'),
  listLoading = ref(false),
  listError = ref('')
const refreshing = ref(false),
  shareVisible = ref(false)
const shareLink = computed(
  () =>
    `${window.location.origin}${window.location.pathname}#/checklists?id=${sheet.value?.id || ''}`,
)
const sheet = ref(null),
  sheetError = ref(''),
  saving = ref(false),
  saveState = ref(''),
  exporting = ref(false)
const personSearch = ref(''),
  personState = ref('all'),
  filterColumn = ref(null),
  selected = ref([]),
  bulkColumn = ref(null),
  bulkStatus = ref('done')
const cellMap = computed(
  () =>
    new Map(
      (sheet.value?.cells || []).map((c) => [
        `${c.member_id}:${c.column_id}`,
        c,
      ]),
    ),
)
const cellOf = (member, column) => cellMap.value.get(`${member}:${column}`)
const memberCells = (id) => sheet.value.columns.map((c) => cellOf(id, c.id))
const memberProgress = (id) => checklistProgress(memberCells(id))
const columnProgress = (id) =>
  checklistProgress(sheet.value.members.map((m) => cellOf(m.id, id)))
const filterSummary = computed(() => {
  const title = sheet.value?.columns.find(
    (c) => c.id === filterColumn.value,
  )?.title
  const state = {
    all: '全部状态',
    pending: '未完成',
    done: '已完成',
    na: '不涉及',
  }[personState.value]
  return (
    (title ? `「${title}」` : '全部事项') + ' · ' + state + '（选择后立即筛选）'
  )
})
const visibleMembers = computed(() =>
  (sheet.value?.members || []).filter((m) => {
    if (
      personSearch.value &&
      !`${m.student_name} ${m.student_no}`.includes(personSearch.value.trim())
    )
      return false
    const cells = filterColumn.value
      ? [cellOf(m.id, filterColumn.value)]
      : memberCells(m.id)
    const p = checklistProgress(cells)
    return (
      personState.value === 'all' ||
      (personState.value === 'pending' && p.pending > 0) ||
      (personState.value === 'done' && p.total > 0 && !p.pending) ||
      (personState.value === 'na' && !p.total)
    )
  }),
)
const selectedVisible = computed(() =>
  selected.value.filter((id) => visibleMembers.value.some((m) => m.id === id)),
)
watch([personSearch, personState, filterColumn], () => {
  selected.value = []
})
const dateText = (value) => (value ? value.replace('T', ' ').slice(0, 16) : '')
const cellLabel = (m, c) =>
  `${m.student_name}／${c.title}：${CHECKLIST_STATES[cellOf(m.id, c.id).status]}`
const cellTitle = (c) =>
  [
    CHECKLIST_STATES[c.status],
    c.note,
    c.updated_by && `${c.updated_by} ${dateText(c.updated_at)}`,
  ]
    .filter(Boolean)
    .join('；')
let detailRequest = 0,
  listRequest = 0
async function loadList(page = listPage.value) {
  const token = ++listRequest
  listPage.value = page
  listLoading.value = true
  listError.value = ''
  try {
    const data = await listChecklists({
      keyword: keyword.value,
      state: listState.value,
      page,
    })
    if (token === listRequest) {
      lists.value = data.items
      listTotal.value = data.total
    }
  } catch (e) {
    if (token === listRequest) listError.value = errText(e, '读取名单失败')
  } finally {
    if (token === listRequest) listLoading.value = false
  }
}
function resetFilters() {
  selected.value = []
  personSearch.value = ''
  personState.value = 'all'
  filterColumn.value = null
  bulkColumn.value = null
}
async function openSheet(id) {
  const token = ++detailRequest
  sheetError.value = ''
  try {
    const data = await getChecklist(id)
    if (token !== detailRequest) return
    resetFilters()
    sheet.value = data
    saveState.value = ''
    await router.replace({ query: { id } })
  } catch (e) {
    if (token !== detailRequest) return
    ElMessage.error(errText(e, '读取名单失败'))
    if (!sheet.value) await router.replace({ query: {} })
  }
}
async function refreshSheet(quiet = false) {
  if (!sheet.value || saving.value || refreshing.value) return
  const id = sheet.value.id,
    token = ++detailRequest
  refreshing.value = true
  try {
    const data = await getChecklist(id)
    if (token !== detailRequest || sheet.value?.id !== id) return
    sheetError.value = ''
    if (
      data.revision === sheet.value.revision &&
      data.can_write === sheet.value.can_write &&
      data.can_configure === sheet.value.can_configure
    )
      return
    sheet.value = data
    selected.value = selected.value.filter((id) =>
      data.members.some((m) => m.id === id),
    )
    if (!data.columns.some((c) => c.id === filterColumn.value))
      filterColumn.value = null
    if (!data.columns.some((c) => c.id === bulkColumn.value))
      bulkColumn.value = null
  } catch (e) {
    if (token === detailRequest) {
      sheetError.value = errText(e, '读取最新名单失败')
      if (e.response?.status === 404 || e.response?.status === 403) {
        sheet.value = null
        router.replace({ query: {} })
        loadList()
      } else if (!quiet) ElMessage.error(sheetError.value)
    }
  } finally {
    refreshing.value = false
  }
}
function back() {
  ++detailRequest
  sheet.value = null
  router.replace({ query: {} })
  loadList()
}
function selectAll(checked) {
  selected.value = checked ? visibleMembers.value.map((m) => m.id) : []
}
async function saveCells(cells) {
  if (
    saving.value ||
    !sheet.value ||
    sheet.value.archived ||
    !sheet.value.can_write
  )
    return false
  saving.value = true
  ++detailRequest
  const id = sheet.value.id
  try {
    const data = await registerChecklist(id, cells)
    sheet.value = data
    sheetError.value = ''
    saveState.value = '已保存'
    return true
  } catch (e) {
    saveState.value = '保存失败'
    ElMessage.error(errText(e, '保存失败，本次登记未保存'))
    return false
  } finally {
    saving.value = false
    if (saveState.value === '保存失败') await refreshSheet(true)
  }
}
async function toggleCell(member, col) {
  const cell = cellOf(member.id, col.id)
  if (cell.status === 'na') return editCell(member, col)
  await saveCells([
    {
      id: cell.id,
      version: cell.version,
      status: cell.status === 'done' ? 'pending' : 'done',
      note: cell.note,
      text: cell.text,
    },
  ])
}
async function bulkRegister() {
  if (!bulkColumn.value || !selectedVisible.value.length) return
  const column = sheet.value.columns.find((c) => c.id === bulkColumn.value)
  if (!column) return
  if (column.kind === 'text' && bulkStatus.value === 'done')
    return ElMessage.warning('文字事项需逐人填写内容，不能批量设为已完成')
  const cells = selectedVisible.value
    .map((id) => cellOf(id, bulkColumn.value))
    .filter(
      (c) =>
        c.status !== bulkStatus.value || (column.kind === 'text' && c.text),
    )
  if (!cells.length) return ElMessage.info('选中人员已经是这个状态')
  try {
    await ElMessageBox.confirm(
      `将当前选中的 ${cells.length} 人的「${sheet.value.columns.find((c) => c.id === bulkColumn.value).title}」设为${CHECKLIST_STATES[bulkStatus.value]}，备注保留${column.kind === 'text' ? '，已填文字将清空' : ''}。`,
      '批量登记',
      { type: 'warning' },
    )
  } catch {
    return
  }
  await saveCells(
    cells.map((c) => ({
      id: c.id,
      version: c.version,
      status: bulkStatus.value,
      note: c.note,
      text: '',
    })),
  )
}
const cellVisible = ref(false),
  cellHeading = ref(''),
  cellKind = ref('check'),
  cellDescription = ref(''),
  cellForm = reactive({})
function editCell(member, col) {
  Object.assign(cellForm, cellOf(member.id, col.id))
  cellKind.value = col.kind
  cellDescription.value = col.description
  if (col.kind === 'text' && cellForm.status !== 'na')
    cellForm.status = 'pending'
  cellHeading.value = `${member.student_name} · ${col.title}`
  cellVisible.value = true
}
async function saveCell() {
  const ok = await saveCells([
    {
      id: cellForm.id,
      version: cellForm.version,
      status: cellForm.status,
      note: cellForm.note,
      text: cellForm.text,
    },
  ])
  if (ok) cellVisible.value = false
}
const roster = ref([]),
  rosterLoading = ref(false),
  configVisible = ref(false),
  configSaving = ref(false),
  configError = ref(''),
  configMode = ref('create'),
  batchText = ref(''),
  batchError = ref('')
let columnKey = 0
const blankColumn = () => ({
  key: ++columnKey,
  title: '',
  description: '',
  kind: 'check',
})
const form = reactive({
  title: '',
  description: '',
  targets: [],
  columns: [],
  manager_nos: [],
  revision: null,
})
const availableMembers = computed(() => {
  const items = [...roster.value]
  if (configMode.value === 'edit')
    for (const m of sheet.value?.members || [])
      if (!items.some((s) => s.student_no === m.student_no))
        items.push({
          student_no: m.student_no,
          name: m.student_name + '（历史人员）',
        })
  return items
})
const managerOptions = computed(() => {
  const items = roster.value.filter((s) => s.committee)
  for (const m of sheet.value?.managers || [])
    if (!items.some((s) => s.student_no === m.student_no))
      items.push({ student_no: m.student_no, name: m.name + '（请核对权限）' })
  return items
})
async function openConfig(mode) {
  configMode.value = mode
  configError.value = ''
  batchError.value = ''
  batchText.value = ''
  configVisible.value = true
  rosterLoading.value = true
  const source = mode === 'create' ? null : sheet.value
  Object.assign(form, {
    title: source
      ? mode === 'copy'
        ? source.title + '（副本）'
        : source.title
      : '',
    description: source?.description || '',
    targets: source?.members.map((m) => m.student_no) || [],
    columns: source
      ? source.columns.map((c) => ({
          ...c,
          id: mode === 'edit' ? c.id : undefined,
          key: ++columnKey,
        }))
      : [blankColumn()],
    manager_nos: mode === 'edit' ? [...source.manager_nos] : [],
    revision: source?.revision,
  })
  try {
    roster.value = (await getRoster()).items
    if (mode === 'copy')
      form.targets = form.targets.filter((no) =>
        roster.value.some((s) => s.student_no === no),
      )
  } catch (e) {
    configError.value = errText(e, '读取人员名单失败')
  } finally {
    rosterLoading.value = false
  }
}
function moveColumn(index, step) {
  const [item] = form.columns.splice(index, 1)
  form.columns.splice(index + step, 0, item)
}
function applyStudents() {
  const result = checklistStudents(batchText.value, availableMembers.value)
  if (result.values.length) form.targets = result.values
  batchError.value = result.unknown.length
    ? '未匹配：' + result.unknown.join('；')
    : ''
}
async function saveConfig() {
  if (
    !form.title.trim() ||
    !form.targets.length ||
    form.columns.some((c) => !c.title.trim())
  )
    return ElMessage.warning('请填写标题、事项名称，并选择人员')
  if (
    new Set(form.columns.map((c) => c.title.trim())).size !==
    form.columns.length
  )
    return ElMessage.warning('事项名称不能重复')
  if (configMode.value === 'edit') {
    try {
      await ElMessageBox.confirm(
        '保存人员、事项和管理授权调整？移除的登记不能恢复，新事项默认未完成。',
        '保存名单设置',
        { type: 'warning' },
      )
    } catch {
      return
    }
  }
  configSaving.value = true
  configError.value = ''
  ++detailRequest
  const payload = {
    title: form.title,
    description: form.description,
    targets: [...form.targets],
    columns: form.columns.map((c) => ({
      id: c.id,
      title: c.title,
      description: c.description,
      kind: c.kind,
    })),
    manager_nos: [...form.manager_nos],
    revision: form.revision,
  }
  try {
    const data =
      configMode.value === 'edit'
        ? await configureChecklist(sheet.value.id, payload)
        : await createChecklist(payload)
    sheet.value = data
    resetFilters()
    configVisible.value = false
    saveState.value = '已保存'
    await router.replace({ query: { id: data.id } })
    ElMessage.success(
      configMode.value === 'edit' ? '名单设置已保存' : '名单已创建',
    )
  } catch (e) {
    configError.value = errText(e, '保存名单失败')
    if (e.response?.status === 409)
      configError.value += '。关闭设置并刷新后重新调整。'
  } finally {
    configSaving.value = false
  }
}
async function sheetAction(command) {
  if (command === 'share') {
    shareVisible.value = true
    return
  }
  if (command === 'settings') return openConfig('edit')
  if (command === 'copy') return openConfig('copy')
  try {
    if (command === 'archive') {
      const next = !sheet.value.archived
      await ElMessageBox.confirm(
        next
          ? '归档后所有管理人只能查看、导出；之后可重新开放。'
          : '重新开放后管理人可以继续登记。',
        next ? '归档名单' : '重新开放',
      )
      saving.value = true
      ++detailRequest
      sheet.value = await archiveChecklist(sheet.value.id, {
        archived: next,
        revision: sheet.value.revision,
      })
      saveState.value = '已保存'
    } else if (command === 'delete') {
      await ElMessageBox.confirm(
        '将永久删除这张名单、全部登记和名单内修改历史，没有回收站。建议需要留存时选择归档。',
        '永久删除：' + sheet.value.title,
        { type: 'warning', confirmButtonText: '永久删除' },
      )
      saving.value = true
      ++detailRequest
      await deleteChecklist(sheet.value.id, sheet.value.revision)
      back()
      ElMessage.success('名单已永久删除')
    }
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') {
      ElMessage.error(errText(e, '操作失败'))
      saving.value = false
      await refreshSheet(true)
    }
  } finally {
    saving.value = false
  }
}
async function exportExcel() {
  exporting.value = true
  try {
    await downloadFile(
      `/api/checklists/${sheet.value.id}/export`,
      sheet.value.title + '.xlsx',
    )
  } catch (e) {
    ElMessage.error(await blobErrorDetail(e, '导出失败'))
  } finally {
    exporting.value = false
  }
}
const historyVisible = ref(false),
  history = ref({ items: [], total: 0 }),
  historyPage = ref(1),
  historyLoading = ref(false),
  historyError = ref('')
async function openHistory() {
  historyVisible.value = true
  historyPage.value = 1
  await loadHistory()
}
async function loadHistory() {
  historyLoading.value = true
  historyError.value = ''
  try {
    history.value = await checklistHistory(sheet.value.id, historyPage.value)
  } catch (e) {
    historyError.value = errText(e, '读取历史失败')
  } finally {
    historyLoading.value = false
  }
}
function copyPending(col) {
  const members = sheet.value.members.filter(
    (m) => cellOf(m.id, col.id).status === 'pending',
  )
  if (!members.length) return ElMessage.info('该事项已全部完成或不涉及')
  copyText(members.map((m) => m.student_no + ' ' + m.student_name).join('\n'))
}
const ARCHIVE_WATCH_MS = 5000
let archiveTimer = null,
  archiveChecking = false
function stopArchiveWatch() {
  if (archiveTimer) {
    clearInterval(archiveTimer)
    archiveTimer = null
  }
}
async function checkReopened() {
  if (
    archiveChecking ||
    document.hidden ||
    !sheet.value?.archived ||
    saving.value ||
    configVisible.value ||
    cellVisible.value ||
    historyVisible.value ||
    shareVisible.value
  )
    return
  archiveChecking = true
  const id = sheet.value.id
  try {
    const state = await getChecklistStatus(id)
    if (
      sheet.value?.id === id &&
      sheet.value.archived &&
      (!state.archived || state.revision !== sheet.value.revision)
    )
      await refreshSheet(true)
  } catch (e) {
    if (e.response?.status === 404 || e.response?.status === 403)
      await refreshSheet(true)
  } finally {
    archiveChecking = false
  }
}
function startArchiveWatch() {
  stopArchiveWatch()
  if (sheet.value?.archived)
    archiveTimer = setInterval(checkReopened, ARCHIVE_WATCH_MS)
}
watch([() => sheet.value?.id, () => sheet.value?.archived], startArchiveWatch)
function autoRefresh() {
  if (
    document.visibilityState !== 'visible' ||
    !sheet.value ||
    saving.value ||
    configVisible.value ||
    cellVisible.value ||
    historyVisible.value ||
    shareVisible.value
  )
    return
  if (sheet.value.archived) checkReopened()
  else refreshSheet(true)
}
watch(
  () => route.query.id,
  (value) => {
    const id = Number(value)
    if (id > 0 && id !== sheet.value?.id) openSheet(id)
  },
)
onMounted(() => {
  const id = Number(route.query.id)
  if (id > 0) openSheet(id)
  else loadList()
  window.addEventListener('focus', autoRefresh)
})
onBeforeUnmount(() => {
  ++detailRequest
  ++listRequest
  stopArchiveWatch()
  window.removeEventListener('focus', autoRefresh)
})
</script>

<style scoped>
.cl-heading,
.cl-sheet-title,
.cl-actions,
.cl-toolbar,
.cl-bulk {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.cl-heading {
  justify-content: space-between;
  margin-bottom: 18px;
}
.cl-heading .page-title {
  margin: 0;
}
.cl-muted {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.cl-heading p {
  margin: 8px 0 0;
}
.cl-toolbar {
  margin: 16px 0;
}
.cl-toolbar .el-input {
  width: 220px;
}
.cl-toolbar .el-select {
  width: 150px;
}
.cl-description {
  max-width: 500px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.cl-actions .el-button + .el-button {
  margin-left: 0;
}
.cl-save {
  font-size: 12px;
  color: var(--el-color-success);
}
.cl-failed {
  color: var(--el-color-danger);
}
.cl-sheet-description {
  white-space: pre-wrap;
  line-height: 1.7;
}
.cl-filter {
  padding-top: 12px;
  border-top: 1px solid var(--el-border-color-light);
}
.cl-bulk {
  padding: 10px 12px;
  margin-bottom: 14px;
  background: var(--el-fill-color-light);
  border-radius: 6px;
  font-size: 13px;
}
.cl-bulk .el-select {
  width: 180px;
}
.cl-bulk .el-select + .el-select {
  width: 120px;
}
.cl-grid-wrap {
  max-height: 65vh;
  overflow: auto;
  border: 1px solid var(--el-border-color);
  border-radius: 6px;
}
.cl-grid {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  font-size: 14px;
}
.cl-grid th,
.cl-grid td {
  border-right: 1px solid var(--el-border-color-lighter);
  border-bottom: 1px solid var(--el-border-color-lighter);
  text-align: center;
  padding: 10px 12px;
  min-width: 135px;
  background: var(--el-bg-color);
}
.cl-grid thead th {
  position: sticky;
  top: 0;
  z-index: 3;
  background: var(--el-fill-color-light);
  font-weight: 600;
}
.cl-grid th small {
  display: block;
  font-weight: 400;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin: 4px 0;
  max-width: 220px;
}
.cl-col-count {
  display: block;
  font-weight: 400;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.cl-grid .cl-person {
  position: sticky;
  left: 44px;
  z-index: 2;
  text-align: left;
  min-width: 155px;
  box-sizing: border-box;
}
.cl-grid .cl-person small,
.cl-grid .cl-person > .cl-muted {
  display: block;
  margin-top: 4px;
  font-size: 12px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}
.cl-grid .cl-check {
  position: sticky;
  left: 0;
  z-index: 2;
  min-width: 44px;
  width: 44px;
  padding: 8px;
  box-sizing: border-box;
}
.cl-grid .cl-check input {
  width: 16px;
  height: 16px;
  accent-color: var(--el-color-primary);
  cursor: pointer;
}
.cl-grid thead .cl-person,
.cl-grid thead .cl-check {
  z-index: 4;
}
.cl-grid .cl-progress {
  min-width: 105px;
  font-variant-numeric: tabular-nums;
}
.cl-complete {
  color: var(--el-color-success);
  font-weight: 600;
}
.cl-cell-inner {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 4px;
}
.cl-mark {
  border: 1px solid var(--el-border-color);
  background: var(--el-bg-color);
  border-radius: 5px;
  width: 42px;
  height: 36px;
  font-size: 22px;
  line-height: 1;
  cursor: pointer;
  color: var(--el-text-color-placeholder);
}
.cl-cell.done .cl-mark {
  background: var(--el-color-success-light-9);
  border-color: var(--el-color-success-light-5);
  color: var(--el-color-success);
}
.cl-cell.na .cl-mark {
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-light);
}
.cl-mark:disabled {
  cursor: default;
}
.cl-mark:focus-visible,
.cl-cell-menu:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 2px;
}
.cl-cell-menu {
  border: 0;
  background: transparent;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  cursor: pointer;
  min-width: 28px;
  padding: 8px 2px;
}
.cl-empty {
  padding: 40px !important;
  color: var(--el-text-color-secondary);
}
.cl-legend {
  display: flex;
  gap: 18px;
  flex-wrap: wrap;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  margin-bottom: 0;
}
.cl-column-editor,
.cl-roster-editor {
  width: 100%;
}
.cl-column-row {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-bottom: 8px;
}
.cl-column-row > .el-input {
  flex: 1;
}
.cl-column-row > .el-button {
  padding: 4px;
  margin: 0;
}
.cl-roster {
  max-height: 220px;
  overflow: auto;
  margin-top: 12px;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
}
.cl-roster .el-checkbox {
  margin-right: 8px;
  min-width: 0;
}
.cl-roster small {
  color: var(--el-text-color-secondary);
}
.cl-roster-editor > .el-textarea {
  margin: 10px 0;
}
.el-pagination {
  margin-top: 18px;
}
.cl-sheet:has(.cl-legend) .cl-grid:not(:has(.cl-check)) .cl-person {
  left: 0;
}
@media (max-width: 700px) {
  .cl-heading {
    align-items: flex-start;
  }
  .cl-heading > .cl-actions {
    gap: 6px;
  }
  .cl-sheet-title {
    gap: 7px;
  }
  .cl-sheet-title .page-title {
    font-size: 18px;
  }
  .cl-actions > .el-button,
  .cl-actions .el-dropdown > .el-button {
    padding: 8px;
  }
  .cl-toolbar .el-input {
    width: 100%;
  }
  .cl-toolbar .el-select {
    flex: 1;
    min-width: 110px;
  }
  .cl-bulk .el-select {
    flex: 1;
    min-width: 130px;
  }
  .cl-bulk > .cl-muted {
    width: 100%;
  }
  .cl-grid th,
  .cl-grid td {
    padding: 8px;
    min-width: 112px;
  }
  .cl-grid .cl-person {
    min-width: 130px;
  }
  .cl-grid-wrap {
    max-height: 60vh;
  }
  .cl-roster {
    grid-template-columns: repeat(2, 1fr);
  }
  .cl-column-row {
    flex-wrap: wrap;
  }
  .cl-column-row > .el-input {
    flex-basis: 38%;
  }
  .cl-save {
    width: 100%;
  }
}
/* 登记表的标题、操作与筛选各自成行，窄屏保持稳定的阅读顺序。 */
.cl-detail-head {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px 18px;
  margin-bottom: 16px;
}
.cl-back {
  justify-self: start;
  padding-left: 0;
}
.cl-title-line {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex-wrap: wrap;
}
.cl-title-line .page-title {
  margin: 0;
  padding: 0;
  overflow-wrap: anywhere;
}
.cl-title-line .page-title::before {
  display: none;
}
.cl-detail-tools {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
}
.cl-detail-tools .el-button + .el-button {
  margin-left: 0;
}
.cl-detail-tools .cl-save:empty {
  display: none;
}
.cl-description {
  text-align: center;
  margin: 0 auto;
}
.cl-grid .cl-person {
  text-align: center;
}
.cl-grid th small {
  margin: 6px auto;
  text-align: center;
}
.cl-column-title,
.cl-column-meta {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  white-space: nowrap;
}
.cl-column-title > span {
  max-width: 140px;
  overflow: hidden;
  text-overflow: ellipsis;
}
.cl-column-icon {
  display: inline-grid;
  place-items: center;
  width: 26px;
  height: 26px;
  flex: 0 0 26px;
  padding: 0;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--el-text-color-secondary);
  cursor: pointer;
}
.cl-column-icon:hover,
.cl-column-icon:focus-visible {
  color: var(--el-color-primary);
  background: var(--el-fill-color);
}
.cl-column-description {
  margin: 0;
  text-align: left;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.cl-filter-summary {
  display: block;
  flex-basis: 100%;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  line-height: 1.6;
}
.cl-text-value {
  border: 1px solid var(--el-border-color-light);
  border-radius: 5px;
  background: var(--el-bg-color);
  color: var(--el-text-color-primary);
  padding: 8px;
  max-width: 180px;
  min-width: 70px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  cursor: pointer;
}
.cl-cell.pending .cl-text-value {
  color: var(--el-text-color-placeholder);
}
.cl-column-row .cl-kind {
  flex: 0 0 82px;
  width: 82px;
}
.cl-dialog-description,
:global(.checklist-cell-dialog .el-dialog__header) {
  text-align: center;
}
.cl-dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  padding-bottom: env(safe-area-inset-bottom, 0px);
}
.cl-dialog-actions .el-button + .el-button {
  margin-left: 0;
}
@media (max-width: 900px) {
  .cl-detail-head {
    grid-template-columns: auto 1fr;
  }
  .cl-detail-tools {
    grid-column: 1/-1;
    justify-content: flex-end;
    border-top: 1px solid var(--el-border-color-lighter);
    padding-top: 12px;
  }
  .cl-detail-tools .cl-save {
    width: auto;
    margin-right: auto;
  }
  .cl-title-line {
    gap: 8px;
  }
  .cl-title-line .page-title {
    font-size: 19px;
  }
  .cl-detail-tools .el-button {
    padding: 8px 12px;
  }
}
@media (max-width: 480px) {
  .cl-detail-head {
    gap: 10px;
  }
  .cl-back {
    font-size: 13px;
  }
  .cl-title-line .page-title {
    font-size: 18px;
  }
  .cl-title-line .el-tag {
    font-size: 11px;
  }
  .cl-detail-tools {
    gap: 7px;
  }
  .cl-column-row .cl-kind {
    flex-basis: 76px;
  }
}
</style>
