<template>
  <div class="page-card review-page" v-loading="loading">
    <!-- 这里全是同学的家庭地址、邮箱这类信息，盖一层「谁在看」的水印 -->
    <Watermark :text="watermarkText" />
    <!-- 管理员补录请假证明用的隐藏文件框：一次只处理一行人 -->
    <input
      ref="leaveProofInput"
      type="file"
      accept=".pdf,.jpg,.jpeg,.png,.gif,.bmp,.webp"
      style="display: none;"
      @change="handleLeaveProofPicked"
    />
    <!-- 管理员补录证明依据/范本用的隐藏文件框：可多选，一次只处理一行 -->
    <input
      ref="certProofInput"
      type="file"
      accept=".pdf,.jpg,.jpeg,.png,.gif,.bmp,.webp,.doc,.docx,.zip,.rar,.7z"
      multiple
      style="display: none;"
      @change="handleCertProofPicked"
    />

    <div class="page-toolbar page-heading">
      <h3 class="page-title">审核审批</h3>
      <DocketExport v-if="userStore.isAdmin" :kind="activeTab" :filters="appliedExportFilters" :disabled="loading || exportLoading || !!loadError" />
    </div>

    <ListFeedback :error="loadError" :loading="loading" @retry="handleTabChange" />

    <el-tabs v-model="activeTab" @tab-change="handleTabChange">
      <!-- ============ 信息修改申请 ============ -->
      <!-- 标签用 #label 插槽写而不是 label 属性：属性里放不下红点这个元素 -->
      <el-tab-pane name="change">
        <template #label>信息修改申请<span v-if="tabBadge('change')" class="tab-badge">{{ tabBadge('change') }}</span></template>
        <div class="tab-toolbar">
          <ReviewSearch
            v-model:keyword="changeKeyword"
            v-model:range="changeRange"
            @search="fetchChangeList"
          />
          <el-radio-group v-model="changeStatus" size="small" @change="fetchChangeList">
            <el-radio-button value="pending">待审核</el-radio-button>
            <el-radio-button value="approved">已通过</el-radio-button>
            <el-radio-button value="rejected">已驳回</el-radio-button>
            <el-radio-button value="">全部</el-radio-button>
          </el-radio-group>
        </div>

        <el-table v-show="!loadError" :data="changeList" stripe border style="width: 100%; margin-top: 12px;">
          <el-table-column label="申请人" width="150" align="center">
            <template #default="{ row }">
              {{ row.student_name }}
              <div style="font-size: 12px; color: var(--el-text-color-secondary);">{{ row.student_no }}</div>
            </template>
          </el-table-column>
          <el-table-column label="申请时间" width="160" align="center">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </el-table-column>

          <!-- 新旧值对照：左边是学生现在库里的值，右边是申请改成什么 -->
          <el-table-column label="修改内容（原值 → 新值）" min-width="340">
            <template #default="{ row }">
              <div v-for="(next, key) in row.changes" :key="key" class="diff-line">
                <span class="diff-label">{{ FIELD_LABELS[key] || key }}</span>

                <!-- 照片这一项存的是文件名，打出来谁看都没用：待审时并排两张缩略图。
                     处理完之后不再画图 —— 旧图已经删了、新图也归到学生档案名下，
                     这两个地址取到的已经不是「当时那两张」 -->
                <template v-if="key === PHOTO_FIELD.prop">
                  <template v-if="row.status === 'pending'">
                    <img
                      v-if="row.current?.[key]"
                      :src="reviewPhotoUrl(row.id, 'old')"
                      class="diff-photo diff-photo-click"
                      alt="原证件照"
                      title="点击放大预览"
                      @click="openChangePhoto(row, 'old')"
                      @error="onImgError"
                    />
                    <span v-else class="diff-old">（无）</span>
                    <el-icon class="diff-arrow"><Right /></el-icon>
                    <img
                      :src="reviewPhotoUrl(row.id, 'new')"
                      class="diff-photo diff-photo-click"
                      alt="新证件照"
                      title="点击放大预览"
                      @click="openChangePhoto(row, 'new')"
                      @error="onImgError"
                    />
                  </template>
                  <span v-else class="diff-new">已上传新照片</span>
                </template>

                <template v-else>
                  <span class="diff-old">{{ row.current?.[key] || '（空）' }}</span>
                  <el-icon class="diff-arrow"><Right /></el-icon>
                  <span class="diff-new">{{ next || '（清空）' }}</span>
                </template>
              </div>
              <div
                v-if="row.sensitive_hidden"
                class="diff-line"
                style="color: var(--el-text-color-secondary);"
              >
                该申请还包含仅管理员可见的敏感字段，需由管理员处理
              </div>
              <span v-if="!Object.keys(row.changes || {}).length && !row.sensitive_hidden" style="color: var(--el-text-color-disabled);">-</span>
            </template>
          </el-table-column>

          <el-table-column label="状态" width="120" align="center">
            <template #default="{ row }">
              <el-tag :type="STATUS_TYPES[row.status]" size="small">
                {{ STATUS_LABELS[row.status] || row.status }}
              </el-tag>
              <div v-if="row.reviewer_name" style="font-size: 12px; color: var(--el-text-color-secondary); margin-top: 4px;">
                {{ row.reviewer_name }}
                <div>{{ formatDateTime(row.reviewed_at) }}</div>
              </div>
              <div v-if="row.reason" style="font-size: 12px; color: #f56c6c; margin-top: 4px;">
                {{ row.reason }}
              </div>
            </template>
          </el-table-column>

          <el-table-column label="操作" :width="opWidth(150, 120, 90)" class-name="op-cell" fixed="right" align="center">
            <template #default="{ row }">
              <!-- 与后端一致：修改申请班委就能批（change_requests.py 用的是
                   committee_required）。能进这个页面的人本来就都是班委及以上 -->
              <template v-if="row.status === 'pending'">
                <!-- 含敏感字段的申请只有管理员能通过；班委仍可驳回 -->
                <el-button
                  v-if="userStore.isAdmin || !row.sensitive_hidden"
                  type="success"
                  link
                  @click="handleApproveChange(row)"
                >通过</el-button>
                <el-button type="danger" link @click="handleRejectChange(row)">驳回</el-button>
              </template>
              <span v-else style="color: var(--el-text-color-disabled);">已处理</span>
            </template>
          </el-table-column>
        </el-table>

        <el-empty v-if="!loading && !changeList.length" description="没有修改申请" style="margin-top: 20px;" />
      </el-tab-pane>

      <!-- ============ 请假申请 ============ -->
      <el-tab-pane name="leave">
        <template #label>请假申请<span v-if="tabBadge('leave')" class="tab-badge">{{ tabBadge('leave') }}</span></template>
        <div class="tab-toolbar">
          <!-- 搜索与「代理请假」包成一组：工具栏是 space-between，多塞一个子元素
               会把三样东西扯到左中右三处（按钮离搜索一大截、筛选器被挤出视口） -->
          <div class="toolbar-left">
            <ReviewSearch
              v-model:keyword="leaveKeyword"
              v-model:range="leaveRange"
              placeholder="批号 / 代提交人 / 学生姓名或学号"
              @search="fetchLeaveList"
            />
            <!-- 紧跟在「重置」后面、与它同尺寸；筛选器仍在最右原来的位置 -->
            <el-button type="primary" @click="openProxyDialog">代理请假</el-button>
          </div>
          <el-radio-group v-model="leaveStatus" size="small" @change="fetchLeaveList">
            <!-- 四档：待处理（= 待受理 + 已受理，红点数的那一档）/ 待补正 / 已办结（通过 + 驳回）/
                 全部。具体是哪个状态看行上的 tag，不靠筛选按钮一个个摆出来；默认「全部」，
                 进来先看见所有的，要收窄再自己点 -->
            <el-radio-button value="open">待处理</el-radio-button>
            <el-radio-button value="correcting">待补正</el-radio-button>
            <el-radio-button value="closed">已办结</el-radio-button>
            <el-radio-button value="">全部</el-radio-button>
          </el-radio-group>
        </div>

        <el-table v-show="!loadError" :data="leaveList" stripe border style="width: 100%; margin-top: 12px;">
          <!-- 代理批一行代表几个人：申请人写「N人(某某代)」，学号那行改成批号
               （行上的 student_name/student_no 是单人字段，多人拼起来没意义） -->
          <el-table-column label="申请人" width="170" align="center">
            <template #default="{ row }">
              <template v-if="row.batch_no">
                {{ row.count }}人({{ row.proxy_by_name || '班委' }}代)
                <div style="font-size: 12px; color: var(--el-text-color-secondary);">{{ row.batch_no }}</div>
              </template>
              <template v-else>
                {{ row.student_name }}
                <div style="font-size: 12px; color: var(--el-text-color-secondary);">{{ row.student_no }}</div>
              </template>
            </template>
          </el-table-column>
          <el-table-column prop="leave_type" label="类型" width="70" align="center" />
          <el-table-column label="请假时间" width="160" align="center">
            <template #default="{ row }">
              <div>{{ formatDateTime(row.start_at) }}</div>
              <div class="time-sep">至</div>
              <div>{{ formatDateTime(row.end_at) }}</div>
            </template>
          </el-table-column>
          <el-table-column prop="reason" label="事由" min-width="160" show-overflow-tooltip align="left" />
          <el-table-column label="状态" width="110" align="center">
            <template #default="{ row }">
              <el-tag v-if="row.status === 'pending'" type="warning" size="small">待受理</el-tag>
              <el-tag v-else-if="row.status === 'accepted'" type="primary" size="small">已受理</el-tag>
              <el-tag v-else-if="row.status === 'correcting'" type="warning" size="small">待补正</el-tag>
              <el-tag v-else-if="row.status === 'approved'" type="success" size="small">已通过</el-tag>
              <el-tag v-else-if="row.status === 'rejected'" type="danger" size="small">已驳回</el-tag>
              <el-tag v-else-if="row.status === 'revoked'" type="info" size="small">已撤销</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="班导师签字" width="120" align="center">
            <template #default="{ row }">
              <!-- 签字是批准那一步定的，待审核 / 已驳回的单子无所谓签没签 -->
              <span v-if="row.status !== 'approved'" style="color: var(--el-text-color-disabled);">—</span>
              <span v-else-if="row.has_advisor_sign" style="color: #67c23a;">
                {{ row.advisor_sign_name }} 已签
              </span>
              <span v-else style="color: var(--el-text-color-secondary);">暂不签字</span>
            </template>
          </el-table-column>
          <el-table-column label="辅导员签字" width="120" align="center">
            <template #default="{ row }">
              <span v-if="row.status !== 'approved'" style="color: var(--el-text-color-disabled);">—</span>
              <span v-else-if="row.has_college_sign" style="color: #67c23a;">
                {{ row.college_sign_name }} 已签
              </span>
              <span v-else style="color: var(--el-text-color-secondary);">暂不签字</span>
            </template>
          </el-table-column>
          <el-table-column label="申请时间" width="150" align="center">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="操作" :width="opWidth(300, 220)" class-name="op-cell" fixed="right" align="center">
            <template #default="{ row }">
              <el-button size="small" link type="primary" @click="openLeaveDetail(row)">详情</el-button>
              <!-- 代理批：一批一行，审批也只能整批做（后端禁止单条动手） -->
              <template v-if="row.is_batch">
                <el-button
                  v-if="userStore.isAdmin && row.status === 'pending'"
                  size="small"
                  link
                  type="primary"
                  @click="handleAcceptBatch(row)"
                >
                  受理整批
                </el-button>
                <template v-if="userStore.isAdmin && row.status === 'accepted'">
                  <el-button size="small" link type="success" @click="handleApproveBatch(row)">
                    通过整批
                  </el-button>
                  <el-button size="small" link type="danger" @click="handleRejectBatch(row)">
                    驳回整批
                  </el-button>
                </template>
                <el-button
                  v-if="row.status === 'approved' && !row.has_advisor_sign && userStore.isAdmin"
                  size="small"
                  link
                  type="warning"
                  @click="openLeaveDialog('sign', row)"
                >
                  补签字
                </el-button>
                <el-button
                  v-if="row.status === 'approved' && !row.has_college_sign && userStore.isAdmin"
                  size="small"
                  link
                  type="warning"
                  @click="openLeaveDialog('college', row)"
                >
                  补学院意见
                </el-button>
                <el-button
                  v-if="row.status === 'approved'"
                  size="small"
                  link
                  type="success"
                  :loading="isDownloading(`leave-zip-${row.batch_no}`)"
                  @click="downloadBatchZip(row)"
                >
                  {{ isDownloading(`leave-zip-${row.batch_no}`) && downloadPercent
                    ? `${downloadPercent}%` : '打包下载' }}
                </el-button>
                <!-- 整批撤销：一行就是一批，只能整批一起撤 -->
                <el-button
                  v-if="row.status === 'approved' && userStore.isAdmin"
                  size="small"
                  link
                  type="danger"
                  @click="handleRevokeLeave(row)"
                >
                  撤销整批
                </el-button>
                <el-tooltip
                  v-if="row.status === 'rejected' && row.reject_reason"
                  :content="row.reject_reason"
                  placement="top"
                >
                  <span style="font-size: 12px; color: var(--el-text-color-secondary); cursor: help;">
                    驳回理由
                  </span>
                </el-tooltip>
              </template>
              <template v-else>
              <!-- 申请人本人走学生端那个入口，这里只给管理员（班委点了必然 403）。
                   先预览，下载按钮在 FileViewer 里：预览记查看、下载记下载 -->
              <el-button
                v-if="row.status === 'approved' && userStore.isAdmin"
                size="small"
                link
                type="success"
                @click="openLeaveTableViewer(row)"
              >
                查看请假表
              </el-button>
              <!-- 只有「已批准但当初选了暂不签字」才有得补。已签过的后端也会 400 -->
              <el-button
                v-if="row.status === 'approved' && !row.has_advisor_sign && userStore.isAdmin"
                size="small"
                link
                type="warning"
                @click="openLeaveDialog('sign', row)"
              >
                补签字
              </el-button>
              <el-button
                v-if="row.status === 'approved' && !row.has_college_sign && userStore.isAdmin"
                size="small"
                link
                type="warning"
                @click="openLeaveDialog('college', row)"
              >
                补学院意见
              </el-button>
              <!-- 撤销是终态：撤了就不再提供请假表、不能编辑。二次确认在 handler 里 -->
              <el-button
                v-if="row.status === 'approved' && userStore.isAdmin"
                size="small"
                link
                type="danger"
                @click="handleRevokeLeave(row)"
              >
                撤销
              </el-button>
              <!-- 受理 = 管理员看过这份材料了。打开「证明材料」预览也会自动受理一次，这个按钮是兜底 -->
              <el-button
                v-if="userStore.isAdmin && row.status === 'pending'"
                size="small"
                link
                type="primary"
                @click="handleAcceptLeave(row)"
              >
                受理
              </el-button>
              <!-- 受理点错了的回头路；退回补正是「材料不对，打回让申请人补齐」 -->
              <template v-if="userStore.isAdmin && row.status === 'accepted'">
                <el-button size="small" link type="warning" @click="handleUnacceptLeave(row)">撤回受理</el-button>
                <el-button size="small" link type="warning" @click="handleCorrectLeave(row)">退回补正</el-button>
              </template>
              <!-- 待受理时按钮亮着但点不动，逼着人先看过材料 -->
              <template v-if="row.status === 'pending' || row.status === 'accepted'">
                <el-button
                  v-if="userStore.isAdmin"
                  size="small"
                  link
                  type="success"
                  :disabled="row.status === 'pending'"
                  @click="openLeaveDialog('approve', row)"
                >
                  通过
                </el-button>
                <el-button
                  v-if="userStore.isAdmin"
                  size="small"
                  link
                  type="danger"
                  :disabled="row.status === 'pending'"
                  @click="handleRejectLeave(row)"
                >
                  驳回
                </el-button>
                <span v-if="userStore.isAdmin && row.status === 'pending'" style="color: var(--el-text-color-secondary); font-size: 12px;">需先受理</span>
                <span v-if="!userStore.isAdmin" style="color: var(--el-text-color-secondary); font-size: 12px;">需管理员审批</span>
              </template>
              <!-- 驳回理由班委及以上都能看：整张表本来就只对班委开放 -->
              <el-tooltip v-if="row.status === 'rejected' && row.reject_reason" :content="row.reject_reason" placement="top">
                <span style="font-size: 12px; color: var(--el-text-color-secondary); cursor: help;">驳回理由</span>
              </el-tooltip>
              </template>
            </template>
          </el-table-column>
        </el-table>

        <el-empty v-if="!loading && !leaveList.length" description="没有请假申请" style="margin-top: 20px;" />
      </el-tab-pane>

      <!-- ============ 电动车通行证 ============ -->
      <el-tab-pane name="evpass">
        <template #label>电动车通行证<span v-if="tabBadge('evpass')" class="tab-badge">{{ tabBadge('evpass') }}</span></template>
        <div class="tab-toolbar">
          <ReviewSearch
            v-model:keyword="evPassKeyword"
            v-model:range="evPassRange"
            @search="fetchEvPassList"
          />
          <el-radio-group v-model="evPassStatus" size="small" @change="fetchEvPassList">
            <el-radio-button value="open">待处理</el-radio-button>
            <el-radio-button value="correcting">待补正</el-radio-button>
            <el-radio-button value="closed">已办结</el-radio-button>
            <el-radio-button value="">全部</el-radio-button>
          </el-radio-group>
        </div>

        <el-table v-show="!loadError" :data="evPassList" stripe border style="width: 100%; margin-top: 12px;">
          <el-table-column label="申请人" min-width="140" align="center">
            <template #default="{ row }">
              {{ row.student_name }}
              <div style="font-size: 12px; color: var(--el-text-color-secondary);">{{ row.student_no }}</div>
            </template>
          </el-table-column>
          <el-table-column prop="brand" label="品牌" min-width="120" align="center" />
          <el-table-column prop="plate_number" label="牌照号" min-width="140" align="center" />
          <el-table-column label="申请时间" min-width="160" align="center">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="状态" min-width="100" align="center">
            <template #default="{ row }">
              <el-tag v-if="row.status === 'pending'" type="warning" size="small">待受理</el-tag>
              <el-tag v-else-if="row.status === 'accepted'" type="primary" size="small">已受理</el-tag>
              <el-tag v-else-if="row.status === 'correcting'" type="warning" size="small">待补正</el-tag>
              <el-tag v-else-if="row.status === 'approved'" type="success" size="small">已通过</el-tag>
              <el-tag v-else-if="row.status === 'rejected'" type="danger" size="small">已驳回</el-tag>
              <el-tag v-else-if="row.status === 'revoked'" type="info" size="small">已撤销</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="经办班委签字" min-width="130" align="center">
            <template #default="{ row }">
              <!-- 签字是批准那一步定的，待审核 / 已驳回的单子无所谓签没签 -->
              <span v-if="row.status !== 'approved'" style="color: var(--el-text-color-disabled);">—</span>
              <span v-else-if="row.has_sign" style="color: #67c23a;">{{ row.sign_name }} 已签</span>
              <span v-else style="color: var(--el-text-color-secondary);">暂不签署</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" :width="opWidth(320, 240)" class-name="op-cell" fixed="right" align="center">
            <template #default="{ row }">
              <el-button size="small" link type="primary" @click="openEvDetail(row)">详情</el-button>
              <!-- 生成的文档：班委和管理员都能看（留档、报学院盖章用）。
                   后端 _pdf_target 只在「本人或班委及以上」放行，且要已通过；
                   点击先预览，下载按钮在 FileViewer 里 -->
              <template v-if="row.status === 'approved'">
                <el-button
                  size="small"
                  link
                  type="success"
                  @click="openEvPassDocViewer(row, 'pass')"
                >
                  申请表
                </el-button>
                <el-button
                  size="small"
                  link
                  type="success"
                  @click="openEvPassDocViewer(row, 'promise')"
                >
                  承诺书
                </el-button>
              </template>
              <!-- 只有「已批准但当初选了暂不签署」才有得补。已签过的后端也会 400 -->
              <el-button
                v-if="row.status === 'approved' && !row.has_sign && userStore.isAdmin"
                size="small"
                link
                type="warning"
                @click="openEvPassDialog('sign', row)"
              >
                补签字
              </el-button>
              <!-- 撤销是终态：撤了就不再提供申请表和承诺书、不能编辑。二次确认在 handler 里 -->
              <el-button
                v-if="row.status === 'approved' && userStore.isAdmin"
                size="small"
                link
                type="danger"
                @click="handleRevokeEvPass(row)"
              >
                撤销
              </el-button>
              <!-- 受理 = 管理员看过这份材料了。打开「行驶证」预览也会自动受理一次，这个按钮是兜底 -->
              <el-button
                v-if="userStore.isAdmin && row.status === 'pending'"
                size="small"
                link
                type="primary"
                @click="handleAcceptEvPass(row)"
              >
                受理
              </el-button>
              <template v-if="userStore.isAdmin && row.status === 'accepted'">
                <el-button size="small" link type="warning" @click="handleUnacceptEvPass(row)">撤回受理</el-button>
                <el-button size="small" link type="warning" @click="handleCorrectEvPass(row)">退回补正</el-button>
              </template>
              <!-- 审批仅管理员；班委只读。待受理时按钮置灰，逼着人先看过材料 -->
              <template v-if="userStore.isAdmin && (row.status === 'pending' || row.status === 'accepted')">
                <el-button
                  size="small"
                  link
                  type="success"
                  :disabled="row.status === 'pending'"
                  @click="openEvPassDialog('approve', row)"
                >通过</el-button>
                <el-button
                  size="small"
                  link
                  type="danger"
                  :disabled="row.status === 'pending'"
                  @click="handleRejectEvPass(row)"
                >驳回</el-button>
                <!-- 灰按钮得说一句为什么点不动（与请假那边同一句话） -->
                <span v-if="row.status === 'pending'" style="color: var(--el-text-color-secondary); font-size: 12px;">需先受理</span>
              </template>
              <!-- 驳回理由班委及以上都能看 -->
              <el-tooltip v-if="row.status === 'rejected' && row.reject_reason" :content="row.reject_reason" placement="top">
                <span style="font-size: 12px; color: var(--el-text-color-secondary); cursor: help;">驳回理由</span>
              </el-tooltip>
            </template>
          </el-table-column>
        </el-table>

        <el-empty v-if="!loading && !evPassList.length" description="暂无申请" style="margin-top: 20px;" />
      </el-tab-pane>

      <!-- ============ 证明开具 ============ -->
      <el-tab-pane v-for="documentTab in documentTabs" :key="documentTab.kind" :name="documentTab.kind" lazy>
        <template #label>{{ documentTab.name }}<span v-if="tabBadge(documentTab.kind)" class="tab-badge">{{ tabBadge(documentTab.kind) }}</span></template>
        <div class="tab-toolbar">
          <ReviewSearch
            v-model:keyword="certificateKeyword"
            v-model:range="certificateRange"
            @search="fetchCertificateList"
          />
          <el-radio-group v-model="certificateStatus" size="small" @change="fetchCertificateList">
            <el-radio-button value="open">待处理</el-radio-button>
            <el-radio-button value="correcting">待补正</el-radio-button>
            <el-radio-button value="closed">已办结</el-radio-button>
            <el-radio-button value="">全部</el-radio-button>
          </el-radio-group>
        </div>

        <el-table v-show="!loadError" :data="certificateList" stripe border style="width: 100%; margin-top: 12px;">
          <el-table-column label="申请人" width="140" align="center">
            <template #default="{ row }">
              {{ row.student_name }}
              <div style="font-size: 12px; color: var(--el-text-color-secondary);">{{ row.student_no }}</div>
            </template>
          </el-table-column>
          <!-- 班委看别人的申请时，标题与收文单位由接口打码成「首＊＊尾」；
               自己交的单子回来的就是原文，这里不再按角色二次判断 -->
          <el-table-column :label="documentTab.title" min-width="160" show-overflow-tooltip align="left">
            <template #default="{ row }">{{ row.title }}</template>
          </el-table-column>
          <el-table-column :label="documentTab.recipient" min-width="140" show-overflow-tooltip align="left">
            <template #default="{ row }">{{ row.recipient }}</template>
          </el-table-column>
          <el-table-column label="申请时间" width="160" align="center">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="状态" width="100" align="center">
            <template #default="{ row }">
              <el-tag v-if="row.status === 'pending'" type="warning" size="small">待受理</el-tag>
              <el-tag v-else-if="row.status === 'accepted'" type="primary" size="small">已受理</el-tag>
              <el-tag v-else-if="row.status === 'correcting'" type="warning" size="small">待补正</el-tag>
              <el-tag v-else-if="row.status === 'approved'" type="success" size="small">已通过</el-tag>
              <el-tag v-else-if="row.status === 'rejected'" type="danger" size="small">已驳回</el-tag>
              <el-tag v-else-if="row.status === 'revoked'" type="info" size="small">已撤销</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" :width="opWidth(280, 220)" class-name="op-cell" fixed="right" align="center">
            <template #default="{ row }">
              <!-- 正文与「其他要求」决定要开什么内容，只有开证明的管理员需要看；
                   班委只看标题和收文单位（还是打码的），点开详情接口也不会给他 -->
              <el-button
                v-if="userStore.isAdmin"
                size="small"
                link
                type="primary"
                @click="openCertDetail(row)"
              >
                详情
              </el-button>
              <!-- 依据/范本的查看、下载都收进「详情」弹窗了，行上只留能直接改状态的按钮。
                   附件、成品、受理、审批全归管理员；班委在这张表上什么都不能做，
                   连「看」都不给，只留一句说明，免得他以为按钮只是没显示出来 -->
              <span
                v-if="!userStore.isAdmin"
                style="color: var(--el-text-color-disabled); font-size: 12px;"
              >
                仅管理员可操作
              </span>
              <!-- 学生可以不带依据提交，缺的由管理员补；已撤销的单子不给补 -->
              <el-button
                v-if="userStore.isAdmin && row.status !== 'revoked' && (row.attachments?.length || 0) < CERT_MAX_FILES"
                size="small"
                link
                type="warning"
                :loading="certProofUploading === row.id"
                @click="pickCertProof(row)"
              >
                {{ row.attachments?.length ? documentTab.appendAttachment : documentTab.addAttachment }}
              </el-button>
              <!-- 成品：仅管理员可见，班委不能下。先预览，下载按钮在 FileViewer 里；
                   压缩包不能预览，点开直接下载；多份时也能整包带走 -->
              <template v-if="row.status === 'approved'">
                <el-button
                  v-if="userStore.isAdmin && row.results?.length === 1"
                  size="small"
                  link
                  type="success"
                  @click="openCertResultViewer(row, 0)"
                >
                  查看成品
                </el-button>
                <el-dropdown
                  v-else-if="userStore.isAdmin && row.results?.length > 1"
                  trigger="click"
                >
                  <el-button size="small" link type="success">
                    成品（{{ row.results.length }}）
                  </el-button>
                  <template #dropdown>
                    <el-dropdown-menu>
                      <el-dropdown-item
                        v-for="item in row.results"
                        :key="item.index"
                        @click="openCertResultViewer(row, item.index)"
                      >
                        {{ item.name }}
                      </el-dropdown-item>
                      <el-dropdown-item divided @click="downloadCertResultsZip(row)">
                        打包下载
                      </el-dropdown-item>
                    </el-dropdown-menu>
                  </template>
                </el-dropdown>
                <el-button v-if="userStore.isAdmin" size="small" link type="warning" @click="openCertResultUpload(row)">
                  {{ row.results?.length ? '管理成品' : '上传成品' }}
                </el-button>
              </template>
              <!-- 撤销是终态：撤了就再也不提供成品、不能编辑。二次确认在 handler 里 -->
              <el-button
                v-if="row.status === 'approved' && userStore.isAdmin"
                size="small"
                link
                type="danger"
                @click="handleRevokeCertificate(row)"
              >
                撤销
              </el-button>
              <!-- 受理 = 管理员看过这份材料了。证明的附件是可选的，没有附件的单子
                   只能靠这个按钮受理，所以它不是装饰 -->
              <el-button
                v-if="userStore.isAdmin && row.status === 'pending'"
                size="small"
                link
                type="primary"
                @click="handleAcceptCertificate(row)"
              >
                受理
              </el-button>
              <template v-if="userStore.isAdmin && row.status === 'accepted'">
                <el-button size="small" link type="warning" @click="handleUnacceptCertificate(row)">撤回受理</el-button>
                <el-button size="small" link type="warning" @click="handleCorrectCertificate(row)">退回补正</el-button>
              </template>
              <!-- 审批仅管理员；班委只读。待受理时按钮置灰，逼着人先看过材料 -->
              <template v-if="userStore.isAdmin && (row.status === 'pending' || row.status === 'accepted')">
                <el-button
                  size="small"
                  link
                  type="success"
                  :disabled="row.status === 'pending'"
                  @click="handleApproveCertificate(row)"
                >通过</el-button>
                <el-button
                  size="small"
                  link
                  type="danger"
                  :disabled="row.status === 'pending'"
                  @click="handleRejectCertificate(row)"
                >驳回</el-button>
                <!-- 灰按钮得说一句为什么点不动（与请假那边同一句话） -->
                <span v-if="row.status === 'pending'" style="color: var(--el-text-color-secondary); font-size: 12px;">需先受理</span>
              </template>
              <!-- 驳回理由班委及以上都能看：标题正文打了码，但驳回理由本身就是给班委看进度的 -->
              <el-tooltip v-if="row.status === 'rejected' && row.reject_reason" :content="row.reject_reason" placement="top">
                <span style="font-size: 12px; color: var(--el-text-color-secondary); cursor: help;">驳回理由</span>
              </el-tooltip>
            </template>
          </el-table-column>
        </el-table>

        <el-empty v-if="!loading && !certificateList.length" description="暂无申请" style="margin-top: 20px;" />
      </el-tab-pane>

      <!-- ============ 签字查看申请（仅管理员）============ -->
      <!-- 整个 tab 只给管理员：别的几个 tab 班委进来至少还能看列表，
           签字这条的列表接口本身是 admin_required —— 让班委点进来看一个红叉更糟 -->
      <el-tab-pane v-if="userStore.isAdmin" name="signphoto">
        <template #label>签字查看申请<span v-if="tabBadge('signphoto')" class="tab-badge">{{ tabBadge('signphoto') }}</span></template>
        <div class="tab-toolbar">
          <ReviewSearch
            v-model:keyword="signKeyword"
            v-model:range="signRange"
            @search="fetchSignList"
          />
          <el-radio-group v-model="signStatus" size="small" @change="fetchSignList">
            <el-radio-button value="pending">待审核</el-radio-button>
            <el-radio-button value="approved">已通过</el-radio-button>
            <el-radio-button value="rejected">已驳回</el-radio-button>
            <el-radio-button value="">全部</el-radio-button>
          </el-radio-group>
        </div>

        <el-table v-show="!loadError" :data="signList" stripe border style="width: 100%; margin-top: 12px;">
          <el-table-column label="申请人" width="140" align="center">
            <template #default="{ row }">
              {{ row.applicant_name }}
              <div style="font-size: 12px; color: var(--el-text-color-secondary);">{{ row.applicant_no }}</div>
            </template>
          </el-table-column>
          <el-table-column label="被查看学生" width="140" align="center">
            <template #default="{ row }">
              {{ row.student_name }}
              <div style="font-size: 12px; color: var(--el-text-color-secondary);">{{ row.student_no }}</div>
            </template>
          </el-table-column>
          <el-table-column label="申请时间" width="160" align="center">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="状态" width="100" align="center">
            <template #default="{ row }">
              <el-tag v-if="row.status === 'pending'" type="warning" size="small">待审核</el-tag>
              <el-tag v-else-if="row.status === 'approved'" type="success" size="small">已通过</el-tag>
              <el-tag v-else-if="row.status === 'rejected'" type="danger" size="small">已驳回</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="审批人 / 驳回理由" min-width="160" show-overflow-tooltip align="left">
            <template #default="{ row }">
              {{ row.status === 'rejected' ? (row.reason || '') : (row.reviewer_name || '-') }}
            </template>
          </el-table-column>
          <el-table-column label="操作" :width="opWidth(190, 150)" class-name="op-cell" fixed="right" align="center">
            <template #default="{ row }">
              <!-- 签字图本身也在这里给管理员看一眼：批之前总得知道批的是什么。
                   管理员看签字不受审批限制（取图接口直接放行） -->
              <el-button size="small" link type="primary" @click="viewSignImage(row)">查看签字</el-button>
              <template v-if="row.status === 'pending'">
                <el-button size="small" link type="success" @click="handleApproveSign(row)">通过</el-button>
                <el-button size="small" link type="danger" @click="handleRejectSign(row)">驳回</el-button>
              </template>
            </template>
          </el-table-column>
        </el-table>

        <el-empty v-if="!loading && !signList.length" description="暂无申请" style="margin-top: 20px;" />
      </el-tab-pane>

      <!-- ============ 完整档案查看申请（仅管理员）============ -->
      <el-tab-pane v-if="userStore.isAdmin" name="archive">
        <template #label>档案查看申请<span v-if="tabBadge('archive')" class="tab-badge">{{ tabBadge('archive') }}</span></template>
        <div class="tab-toolbar">
          <ReviewSearch
            v-model:keyword="archiveKeyword"
            v-model:range="archiveRange"
            @search="fetchArchiveList"
          />
          <el-radio-group v-model="archiveStatus" size="small" @change="fetchArchiveList">
            <el-radio-button value="pending">待审核</el-radio-button>
            <el-radio-button value="approved">已通过</el-radio-button>
            <el-radio-button value="rejected">已驳回</el-radio-button>
            <el-radio-button value="">全部</el-radio-button>
          </el-radio-group>
        </div>

        <el-table v-show="!loadError" :data="archiveList" stripe border style="width: 100%; margin-top: 12px;">
          <el-table-column label="申请人" width="140" align="center">
            <template #default="{ row }">
              {{ row.applicant_name }}
              <div style="font-size: 12px; color: var(--el-text-color-secondary);">{{ row.applicant_no }}</div>
            </template>
          </el-table-column>
          <el-table-column label="被查看学生" width="140" align="center">
            <template #default="{ row }">
              {{ row.student_name }}
              <div style="font-size: 12px; color: var(--el-text-color-secondary);">{{ row.student_no }}</div>
            </template>
          </el-table-column>
          <el-table-column label="申请时间" width="160" align="center">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="状态" width="100" align="center">
            <template #default="{ row }">
              <el-tag v-if="row.status === 'pending'" type="warning" size="small">待审核</el-tag>
              <el-tag v-else-if="row.status === 'approved'" type="success" size="small">已通过</el-tag>
              <el-tag v-else-if="row.status === 'rejected'" type="danger" size="small">已驳回</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="审批人 / 驳回理由" min-width="160" show-overflow-tooltip align="left">
            <template #default="{ row }">
              {{ row.status === 'rejected' ? (row.reason || '') : (row.reviewer_name || '-') }}
            </template>
          </el-table-column>
          <el-table-column label="操作" :width="opWidth(140, 110, 90)" class-name="op-cell" fixed="right" align="center">
            <template #default="{ row }">
              <template v-if="row.status === 'pending'">
                <el-button size="small" link type="success" @click="handleApproveArchive(row)">通过</el-button>
                <el-button size="small" link type="danger" @click="handleRejectArchive(row)">驳回</el-button>
              </template>
            </template>
          </el-table-column>
        </el-table>

        <el-empty v-if="!loading && !archiveList.length" description="暂无申请" style="margin-top: 20px;" />
      </el-tab-pane>

      <!-- ============ 导出申请 ============ -->
      <el-tab-pane name="export">
        <template #label>导出申请<span v-if="tabBadge('export')" class="tab-badge">{{ tabBadge('export') }}</span></template>
        <div class="tab-toolbar">
          <ReviewSearch
            v-model:keyword="exportKeyword"
            v-model:range="exportRange"
            @search="fetchExportList"
          />
          <el-radio-group v-model="exportStatus" size="small" @change="fetchExportList">
            <el-radio-button value="pending">待审核</el-radio-button>
            <el-radio-button value="generated">已通过</el-radio-button>
            <el-radio-button value="rejected">已驳回</el-radio-button>
            <el-radio-button value="failed">生成失败</el-radio-button>
            <el-radio-button value="">全部</el-radio-button>
          </el-radio-group>
        </div>

        <el-table v-show="!loadError" :data="exportList" v-loading="exportLoading" stripe border style="width: 100%; margin-top: 12px;">
          <el-table-column label="申请人" min-width="150" align="center">
            <template #default="{ row }">
              {{ row.student_name }}
              <div style="font-size: 12px; color: var(--el-text-color-secondary);">{{ row.student_no }}</div>
            </template>
          </el-table-column>
          <el-table-column label="类型" min-width="140" align="center">
            <template #default="{ row }">
              <el-tag
                size="small"
                :type="row.export_type === 'excel_list' ? '' : row.export_type === 'photo_zip' ? 'warning' : 'primary'"
              >
                {{ exportTypeLabel(row.export_type) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="范围" min-width="120" align="center">
            <template #default="{ row }">{{ scopeLabel(row.scope_type) }}</template>
          </el-table-column>
          <!-- 事由：审批的第一依据。悬停看全文，不挤占其他列 -->
          <el-table-column label="事由" min-width="180" show-overflow-tooltip>
            <template #default="{ row }">
              <span v-if="row.reason">{{ row.reason }}</span>
              <span v-else style="color: var(--el-text-color-disabled);">未填</span>
            </template>
          </el-table-column>
          <el-table-column label="字段数" min-width="90" align="center">
            <template #default="{ row }">
              <template v-if="row.export_type === 'excel_list'">
                {{ row.fields?.length || 0 }}
              </template>
              <template v-else-if="row.export_type === 'photo_zip'">
                {{ (row.photo_types || row.fields || []).length }} 种
              </template>
              <template v-else>全部</template>
            </template>
          </el-table-column>
          <!-- 个人信息表附带哪几栏：审批人要点这里看清「这份表里有没有考勤、成绩」 -->
          <el-table-column
            v-if="exportList.some((r) => r.export_type === 'pdf_individual')"
            label="附带"
            min-width="150"
            align="center"
          >
            <template #default="{ row }">
              <template v-if="row.export_type === 'pdf_individual'">
                <span v-if="row.pdf_section_labels?.length">
                  {{ row.pdf_section_labels.join('、') }}
                </span>
                <span v-else style="color: var(--el-text-color-secondary);">仅登记信息</span>
              </template>
              <span v-else style="color: var(--el-text-color-disabled);">-</span>
            </template>
          </el-table-column>
          <el-table-column label="状态" min-width="110" align="center">
            <template #default="{ row }">
              <el-tag :type="row.is_expired ? 'info' : exportStatusTag(row.status)" size="small">
                {{ row.is_expired ? '已过期' : exportStatusLabel(row.status) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="申请时间" min-width="160" align="center">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="操作" :width="opWidth(280, 220)" class-name="op-cell" fixed="right" align="center">
            <template #default="{ row }">
              <el-button v-if="userStore.isAdmin" size="small" link type="primary" @click="openExportDetail(row)">
                详情
              </el-button>
              <template v-if="(row.status === 'generated' || row.status === 'approved') && !row.is_expired && (userStore.isAdmin || row.student_no === userStore.userInfo?.student_no)">
                <el-button
                  size="small"
                  link
                  type="success"
                  :loading="exportDownloadingId === row.id"
                  @click="handleDownloadExport(row)"
                >
                  {{ exportDownloadingId === row.id && exportDownloadPercent
                      ? exportDownloadPercent + '%' : '下载' }}
                </el-button>
              </template>
              <template v-if="row.status === 'failed'">
                <el-tooltip :content="row.error_msg" placement="top">
                  <span style="font-size: 12px; color: var(--el-text-color-secondary); cursor: help;">失败原因</span>
                </el-tooltip>
              </template>
              <template v-if="row.status === 'rejected'">
                <el-tooltip :content="row.reject_reason" placement="top">
                  <span style="font-size: 12px; color: var(--el-text-color-secondary); cursor: help;">驳回理由</span>
                </el-tooltip>
              </template>
              <template v-if="row.status === 'pending' && userStore.isAdmin">
                <el-button size="small" link type="success" @click="handleApproveExport(row)">
                  通过
                </el-button>
                <el-button size="small" link type="danger" @click="handleRejectExport(row)">
                  驳回
                </el-button>
              </template>
              <!-- 详情和审批都归管理员，班委这行只剩自己申请的「下载」，
                   用一句灰字说明兜住，口径跟证明开具那张表一致 -->
              <span
                v-if="!userStore.isAdmin"
                style="color: var(--el-text-color-disabled); font-size: 12px;"
              >
                仅管理员可操作
              </span>
            </template>
          </el-table-column>
        </el-table>

        <el-empty v-if="!exportLoading && !exportList.length" description="暂无导出申请" style="margin-top: 20px;" />
      </el-tab-pane>

      <!-- ============ 意见反馈 ============ -->
      <el-tab-pane name="feedback">
        <template #label>意见反馈<span v-if="tabBadge('feedback')" class="tab-badge">{{ tabBadge('feedback') }}</span></template>
        <div class="tab-toolbar">
          <ReviewSearch
            v-model:keyword="feedbackKeyword"
            v-model:range="feedbackRange"
            @search="fetchFeedbackList"
          />
          <el-radio-group v-model="feedbackStatus" size="small" @change="fetchFeedbackList">
            <el-radio-button value="unread">未读</el-radio-button>
            <el-radio-button value="read">已读</el-radio-button>
            <el-radio-button value="replied">已回复</el-radio-button>
            <el-radio-button value="">全部</el-radio-button>
          </el-radio-group>
        </div>

        <el-table v-show="!loadError" :data="feedbackList" stripe border style="width: 100%; margin-top: 12px;">
          <el-table-column label="提交人" width="140" align="center">
            <template #default="{ row }">
              {{ row.student_name }}
              <div style="font-size: 12px; color: var(--el-text-color-secondary);">{{ row.student_no }}</div>
            </template>
          </el-table-column>
          <el-table-column prop="title" label="标题" min-width="180" show-overflow-tooltip align="left" />
          <el-table-column label="状态" width="90" align="center">
            <template #default="{ row }">
              <el-tag v-if="row.status === 'unread'" type="info" size="small">未读</el-tag>
              <el-tag v-else-if="row.status === 'read'" type="warning" size="small">已读</el-tag>
              <el-tag v-else-if="row.status === 'replied'" type="success" size="small">已回复</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="提交时间" width="160" align="center">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="操作" :width="opWidth(180, 140)" class-name="op-cell" fixed="right" align="center">
            <template #default="{ row }">
              <el-button size="small" link type="primary" @click="viewFeedback(row)">
                查看
              </el-button>
              <el-button
                v-if="row.status === 'unread'"
                size="small"
                link
                type="warning"
                @click="handleMarkRead(row)"
              >
                标为已读
              </el-button>
            </template>
          </el-table-column>
        </el-table>

        <el-empty v-if="!loading && !feedbackList.length" description="暂无反馈" style="margin-top: 20px;" />
      </el-tab-pane>
    </el-tabs>

    <!-- 反馈详情弹窗 -->
    <el-dialog append-to-body v-model="feedbackDetailVisible" title="反馈详情" width="600px">
      <div v-if="currentFeedback" class="detail-content">
        <div class="detail-header">
          <h4>{{ currentFeedback.title }}</h4>
          <div class="detail-meta">
            <span>{{ currentFeedback.student_name }}（{{ currentFeedback.student_no }}）</span>
            <span class="detail-time">{{ formatDateTime(currentFeedback.created_at) }}</span>
          </div>
        </div>
        <div class="detail-body">{{ currentFeedback.content }}</div>

        <div v-if="currentFeedback.attachments?.length" class="attachment-block">
          <div class="attachment-title">附件</div>
          <div v-for="item in currentFeedback.attachments" :key="item.index" class="attachment-item">
            <el-icon><Paperclip /></el-icon>
            <span class="attachment-name" @click="openFeedbackAttachment(item)">
              {{ item.name }}
            </span>
            <span class="attachment-size">{{ formatFileSize(item.size) }}</span>
          </div>
        </div>

        <!-- 回复区 -->
        <div v-if="currentFeedback.status === 'replied'" class="reply-block">
          <div class="reply-title">
            <el-icon><ChatDotRound /></el-icon>
            <span>已回复</span>
          </div>
          <div class="reply-meta">
            {{ currentFeedback.reply_name }}（{{ currentFeedback.reply_no }}） ·
            {{ formatDateTime(currentFeedback.reply_at) }}
          </div>
          <div class="reply-content">{{ currentFeedback.reply_content }}</div>
        </div>

        <div v-if="currentFeedback.status !== 'replied'" class="reply-form">
          <el-divider>回复</el-divider>
          <el-input
            v-model="replyContent"
            type="textarea"
            :rows="4"
            placeholder="请输入回复内容"
            maxlength="2000"
            show-word-limit
          />
          <div style="margin-top: 12px; text-align: right;">
            <el-button type="primary" :loading="replying" @click="handleReply">
              提交回复
            </el-button>
          </div>
        </div>
      </div>
    </el-dialog>

    <!-- 信息修改申请里的证件照：点缩略图放大看原图 / 新图 -->
    <FileViewer
      v-model="changePhotoViewerVisible"
      :file-url="changePhotoUrl"
      :file-name="changePhotoFileName"
      :download-name="changePhotoDownloadName"
      :title="changePhotoTitle"
    />

    <!-- 请假证明材料预览弹框：预览记「查看」，弹窗里的下载带 download=1 再记一笔 -->
    <FileViewer
      v-model="proofViewerVisible"
      :file-url="proofFileUrl"
      :download-url="proofDownloadUrl"
      :file-name="proofFileName"
      :download-name="proofDownloadName"
      :download-items="proofDownloadItems"
      title="请假证明材料"
    />

    <!-- 电动车行驶证预览弹框：预览记「查看」，下载带 download=1 记「下载」 -->
    <FileViewer
      v-model="evLicenseViewerVisible"
      :file-url="evLicenseFileUrl"
      :download-url="evLicenseFileUrl + '?download=1'"
      :file-name="evLicenseFileName"
      :download-name="evLicenseDownloadName"
      :download-items="evLicenseDownloadItems"
      title="电动车行驶证"
    />

    <!-- 行驶证复印件预览弹框：后端现生成，管理员在这里看并点下载 -->
    <FileViewer
      v-model="evCopyViewerVisible"
      :file-url="evCopyFileUrl"
      :file-name="evCopyFileName"
      :download-name="evCopyFileName"
      title="电动车行驶证复印件"
    />

    <!-- 证明申请附件预览弹框：预览记「查看」，下载带 download=1 记「下载」 -->
    <FileViewer
      v-model="certAttachViewerVisible"
      :file-url="certAttachFileUrl"
      :download-url="certAttachFileUrl + '?download=1'"
      :file-name="certAttachFileName"
      :download-name="certAttachDownloadName"
      :download-items="certAttachDownloadItems"
      title="依据/范本附件"
    />

    <!-- 签字图预览弹框（管理员在审批页直接看，不需申请） -->
    <FileViewer
      v-model="signViewerVisible"
      :file-url="signFileUrl"
      :file-name="signFileName"
      :download-name="signFileName"
      title="学生签字"
    />

    <!-- 请假审批表预览：预览记「查看」，弹窗里的下载带 download=1 记「下载」 -->
    <FileViewer
      v-model="leaveTableViewer.visible"
      :file-url="leaveTableViewer.url"
      :download-url="leaveTableViewer.downloadUrl"
      :file-name="leaveTableViewer.fileName"
      :download-name="leaveTableViewer.fileName"
      title="请假审批表"
    />

    <!-- 电动车申请表 / 承诺书预览：预览记「查看」，下载带 download=1 记「下载」 -->
    <FileViewer
      v-model="evDocViewer.visible"
      :file-url="evDocViewer.url"
      :download-url="evDocViewer.downloadUrl"
      :file-name="evDocViewer.fileName"
      :download-name="evDocViewer.fileName"
      :title="evDocViewer.title"
    />

    <!-- 成品证明预览：预览记「查看」，下载带 download=1 记「下载」 -->
    <FileViewer
      v-model="certResultViewer.visible"
      :file-url="certResultViewer.url"
      :download-url="certResultViewer.downloadUrl"
      :file-name="certResultViewer.fileName"
      :download-name="certResultViewer.fileName"
      :title="certResultViewer.title"
    />

    <!-- 反馈附件预览：支持预览的在线看，不支持的在组件里下载 -->
    <FileViewer
      v-model="feedbackViewer.visible"
      :file-url="feedbackViewer.url"
      :download-url="feedbackViewer.downloadUrl"
      :file-name="feedbackViewer.fileName"
      title="反馈附件"
    />

    <!-- 导出申请详情：审批前核对被导出人和字段，和操作日志里的口径一致 -->
    <el-dialog
      v-model="exportDetailVisible"
      title="导出详情"
      width="720px"
      append-to-body
    >
      <div v-loading="exportDetailLoading" class="dialog-wm" style="min-height: 120px;">
        <!-- 这份详情是批量名单，截出去最容易被当成通讯录传，水印得压在内容上 -->
        <Watermark :text="watermarkText" />
        <template v-if="exportDetail">
          <div class="export-detail-head">
            <div>
              <strong>{{ exportDetail.request.student_name }}</strong>
              <span>{{ exportDetail.request.student_no }}</span>
            </div>
            <el-tag size="small">
              {{ exportTypeLabel(exportDetail.request.export_type) }}
            </el-tag>
          </div>
          <!-- 事由放在最前面：审批时先看「为什么导」，再看「导了哪些」 -->
          <div v-if="exportDetail.request.reason" class="export-detail-reason">
            <span class="export-detail-reason-label">事由</span>
            <span>{{ exportDetail.request.reason }}</span>
          </div>
          <div class="export-detail-meta">
            <span>范围：{{ scopeLabel(exportDetail.request.scope_type) }}</span>
            <span>人数：{{ exportDetail.total }}</span>
            <span>字段：{{ exportDetail.field_summary }}</span>
          </div>
          <!-- 个人信息表勾了哪几栏：和「字段」分开列，因为它决定的是「多了哪些表」 -->
          <div
            v-if="exportDetail.request.export_type === 'pdf_individual'"
            class="export-detail-meta"
          >
            <span>
              附带：
              <template v-if="exportDetail.pdf_sections?.length">
                {{ exportDetail.pdf_sections.map((s) => s.label).join('、') }}
              </template>
              <template v-else>仅登记信息</template>
            </span>
          </div>
          <!-- 有敏感字段才提示。判的是 notice 本身而不是字段清单：
               签字图样对管理员不算「越权字段」，但同样要提示 -->
          <el-alert
            v-if="exportDetail.sensitive_notice"
            type="warning"
            :closable="false"
            show-icon
            title="敏感提示"
            class="export-detail-sensitive"
          >
            {{ exportDetail.sensitive_notice }}
          </el-alert>
          <el-table :data="exportDetail.students" size="small" border max-height="320">
            <el-table-column prop="student_no" label="学号" width="150" />
            <el-table-column prop="name" label="姓名" />
          </el-table>
        </template>
      </div>
      <template #footer>
        <el-button @click="exportDetailVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <!-- 请假与通行证材料统一从详情进入，预览仍复用原有 FileViewer。 -->
    <el-dialog append-to-body v-model="leaveDetailVisible" title="请假申请详情" width="min(640px, 94vw)">
      <div v-if="leaveDetail" class="detail-content dialog-wm">
        <Watermark :text="watermarkText" />
        <div class="detail-header">
          <h4>{{ leaveDetail.is_batch ? `${leaveDetail.count} 人批量代请` : `${leaveDetail.student_name}（${leaveDetail.student_no}）` }}</h4>
          <div v-if="leaveDetail.batch_no" class="detail-meta">
            {{ leaveDetail.proxy_by_name || '班委' }}代请 · {{ leaveDetail.batch_no }}
          </div>
        </div>
        <div v-for="field in leaveDetailFields" :key="field.label" class="detail-field">
          <div class="detail-label">{{ field.label }}</div>
          <div class="detail-value">{{ field.value || '未填写' }}</div>
        </div>
        <section class="attachment-block">
          <div class="attachment-title">证明材料</div>
          <div class="detail-material-actions">
            <el-button v-if="leaveDetail.has_proof || leaveDetail.proof_original_name"
              type="primary" link @click="viewLeaveProof(leaveDetail)">
              {{ leaveDetail.proof_original_name || '查看证明材料' }}
            </el-button>
            <template v-else>
              <span class="attachment-empty">未上传证明</span>
              <el-button v-if="userStore.isAdmin && leaveDetail.status !== 'rejected'"
                type="warning" link :loading="leaveProofUploading === leaveDetail.id" @click="pickLeaveProof(leaveDetail)">
                补证明
              </el-button>
            </template>
          </div>
        </section>
        <section v-if="leaveDetail.is_batch" class="attachment-block">
          <div class="attachment-title">成员详情（{{ leaveDetail.count }} 人）</div>
          <div class="batch-member-grid">
            <div v-for="(member, i) in leaveDetail.members" :key="member.student_no" class="batch-member">
              <span class="batch-member-index">{{ i + 1 }}</span>
              <span class="batch-member-name">{{ member.student_name }}</span>
              <span class="batch-member-no">{{ member.student_no }}</span>
            </div>
          </div>
        </section>
      </div>
      <template #footer><el-button @click="leaveDetailVisible = false">关闭</el-button></template>
    </el-dialog>

    <el-dialog append-to-body v-model="evDetailVisible" title="电动车通行证申请详情" width="min(640px, 94vw)">
      <div v-if="evDetail" class="detail-content dialog-wm">
        <Watermark :text="watermarkText" />
        <div class="detail-header"><h4>{{ evDetail.student_name }}（{{ evDetail.student_no }}）</h4></div>
        <div v-for="field in evDetailFields" :key="field.label" class="detail-field">
          <div class="detail-label">{{ field.label }}</div>
          <div class="detail-value">{{ field.value || '未填写' }}</div>
        </div>
        <section class="attachment-block">
          <div class="attachment-title">行驶证与复印件</div>
          <div class="detail-material-actions">
              <el-button size="small" link type="primary" @click="viewEvLicense(evDetail)">行驶证</el-button>
              <!-- 管理员打印用的行驶证复印件：有扫描处理图时先选拿哪张生成，
                   学生只交了原图（没有单独留存原图）就直接拿那张生成 -->
              <el-dropdown
                v-if="userStore.isAdmin && canCopyLicense(evDetail) && evDetail.license_raw_name"
                trigger="click"
                @command="source => openEvCopy(evDetail, source)"
              >
                <el-button size="small" link type="primary">复印件</el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="processed">扫描处理图</el-dropdown-item>
                    <el-dropdown-item command="original">原图</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
              <el-button
                v-else-if="userStore.isAdmin && canCopyLicense(evDetail)"
                size="small"
                link
                type="primary"
                @click="openEvCopy(evDetail, 'original')"
              >复印件</el-button>
          </div>
        </section>
      </div>
      <template #footer><el-button @click="evDetailVisible = false">关闭</el-button></template>
    </el-dialog>

    <!-- 证明申请详情：学生在办件中心填的标题、收文单位、正文、其他要求全在这里，
         依据/范本的查看与下载也收进来了。班委看不到这个按钮，列表接口也不给他正文 -->
    <el-dialog append-to-body v-model="certDetailVisible" :title="certDetailType.detailTitle" width="640px">
      <div v-if="certDetail" class="detail-content dialog-wm">
        <!-- 正文与附件是学生写的私事，谁看的这份就盖谁的水印 -->
        <Watermark :text="watermarkText" />
        <div class="detail-header">
          <h4>{{ certDetail.student_name }}（{{ certDetail.student_no }}）</h4>
          <div class="detail-meta">
            <span>申请于 {{ formatDateTime(certDetail.created_at) }}</span>
          </div>
        </div>

        <div class="detail-field">
          <div class="detail-field-head">
            <span class="detail-label">{{ certDetailType.title }}</span>
            <el-button size="small" link type="primary" @click="copyText(certDetail.title)">
              复制
            </el-button>
          </div>
          <div class="detail-value">{{ certDetail.title }}</div>
        </div>

        <div class="detail-field">
          <div class="detail-field-head">
            <span class="detail-label">{{ certDetailType.recipient }}</span>
            <el-button size="small" link type="primary" @click="copyText(certDetail.recipient)">
              复制
            </el-button>
          </div>
          <div class="detail-value">{{ certDetail.recipient }}</div>
        </div>

        <div class="detail-field">
          <div class="detail-field-head">
            <span class="detail-label">{{ certDetailType.content }}</span>
            <el-button size="small" link type="primary" @click="copyText(certDetail.content)">
              复制
            </el-button>
          </div>
          <div class="detail-value">{{ certDetail.content }}</div>
        </div>

        <div class="detail-field">
          <div class="detail-field-head">
            <span class="detail-label">{{ certDetailType.extra }}</span>
            <el-button
              v-if="certDetail.extra_request"
              size="small"
              link
              type="primary"
              @click="copyText(certDetail.extra_request)"
            >
              复制
            </el-button>
          </div>
          <div class="detail-value">{{ certDetail.extra_request || '未填写' }}</div>
        </div>

        <div class="attachment-block">
          <div class="attachment-title">
            <span>依据/范本{{ certDetail.attachments?.length ? `（${certDetail.attachments.length}）` : '' }}</span>
            <!-- 多附件时逐个另存太费事，一次打成一个 zip 带走 -->
            <el-button
              v-if="certDetail.attachments?.length > 1"
              size="small"
              link
              type="primary"
              :loading="isDownloading(`cert-zip-${certDetail.id}`)"
              @click="downloadCertAttachmentsZip(certDetail)"
            >
              打包下载
            </el-button>
          </div>
          <div v-if="!certDetail.attachments?.length" class="attachment-empty">未上传依据/范本</div>
          <div
            v-for="(item, i) in certDetail.attachments || []"
            :key="i"
            class="attachment-item"
          >
            <el-icon><Paperclip /></el-icon>
            <span class="attachment-name" @click="viewCertAttachment(certDetail, i)">
              {{ item.name }}
            </span>
            <span class="attachment-size">{{ formatFileSize(item.size) }}</span>
            <el-dropdown v-if="item.raw_name" trigger="click">
              <el-button size="small" link type="primary">下载 <el-icon><ArrowDown /></el-icon></el-button>
              <template #dropdown><el-dropdown-menu>
                <el-dropdown-item @click="downloadCertAttachmentFile(certDetail, i)">{{ item.name }}</el-dropdown-item>
                <el-dropdown-item @click="downloadCertAttachmentFile(certDetail, i, true)">{{ item.raw_name }}</el-dropdown-item>
              </el-dropdown-menu></template>
            </el-dropdown>
            <el-button v-else
              size="small"
              link
              type="primary"
              @click="downloadCertAttachmentFile(certDetail, i)"
            >
              下载
            </el-button>
          </div>
        </div>
      </div>
      <template #footer>
        <el-button @click="certDetailVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <!-- 批准 / 补签字弹框：同一套表单，两个入口
         「通过」走 approve（顺带填意见、选签字），「补签字」走 advisor-sign（只补这两样） -->
    <!-- 宽度用 min()：手机上 560px 会把弹窗顶出屏幕，两端都露不出来 -->
    <el-dialog append-to-body v-model="leaveDialogVisible" :title="leaveDialogTitle" width="min(560px, 92vw)">
      <div v-if="leaveDialogRow" class="leave-dialog-summary">
        <div class="leave-dialog-line">
          <strong>
            {{ leaveDialogRow.is_batch
              ? `这一批 ${leaveDialogRow.count} 人` : leaveDialogRow.student_name }}
          </strong>
          <span class="leave-dialog-meta">
            {{ leaveDialogRow.leave_type }}，{{ formatDateTime(leaveDialogRow.start_at) }}
            至 {{ formatDateTime(leaveDialogRow.end_at) }}
          </span>
        </div>
        <!-- 代理批走同一个弹窗：签字是批准这一步的一部分，不能因为「人多」就静默跳过 -->
        <div v-if="leaveDialogRow.is_batch" class="leave-dialog-note">
          整批一起处理，意见和签字对每一份都生效。
        </div>
      </div>
      <el-form label-width="92px">
        <template v-if="leaveDialogMode !== 'college'">
          <el-form-item label="班导师意见">
            <el-input
              v-model="leaveDialogForm.advisor_opinion"
              type="textarea"
              :rows="3"
              maxlength="200"
              show-word-limit
              placeholder="选填"
            />
          </el-form-item>
          <el-form-item label="班导师签字">
            <el-select
              v-model="leaveDialogForm.advisor_sign_no"
              style="width: 100%;"
              placeholder="暂不签字，之后可以补"
            >
              <el-option label="暂不签字" value="" />
              <el-option
                v-for="s in advisorSigners"
                :key="s.student_no"
                :label="s.is_external ? `${s.name}（域外账号）` : s.name"
                :value="s.student_no"
              />
            </el-select>
            <div style="font-size: 12px; color: var(--el-text-color-secondary); line-height: 1.5;">
              签的是批准当时这张图，之后换图也不会改动已生成的表。
            </div>
          </el-form-item>
        </template>
        <template v-if="leaveDialogMode !== 'sign'">
          <el-divider content-position="left">学院意见</el-divider>
          <el-form-item label="学院意见">
            <el-input
              v-model="leaveDialogForm.college_opinion"
              type="textarea"
              :rows="3"
              maxlength="200"
              show-word-limit
              placeholder="选填；填写后会在这张表上写上日期"
            />
          </el-form-item>
          <el-form-item label="辅导员签字">
            <el-select
              v-model="leaveDialogForm.college_sign_no"
              style="width: 100%;"
              placeholder="暂不签字，之后可以补"
            >
              <el-option label="暂不签字" value="" />
              <el-option
                v-for="s in advisorSigners"
                :key="s.student_no"
                :label="s.is_external ? `${s.name}（域外账号）` : s.name"
                :value="s.student_no"
              />
            </el-select>
            <div style="font-size: 12px; color: var(--el-text-color-secondary); line-height: 1.5;">
              和班导师签字一样，保存的是批准当时的签字图快照。
            </div>
          </el-form-item>
        </template>
      </el-form>
      <template #footer>
        <el-button @click="leaveDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="leaveDialogSubmitting" @click="doLeaveDialog">
          {{ leaveDialogSubmitText }}
        </el-button>
      </template>
    </el-dialog>

    <!-- 电动车：批准 / 补签字弹框。和请假那套同一个套路，只是少一个意见输入框
         —— 这份表上没有意见栏，落款处只有一行「经办班委：签字」 -->
    <el-dialog append-to-body v-model="evPassDialogVisible" :title="evPassDialogTitle" width="520px">
      <div v-if="evPassDialogRow" style="margin-bottom: 12px;">
        <strong>{{ evPassDialogRow.student_name }}</strong>
        <span style="color: var(--el-text-color-regular);">
          （{{ evPassDialogRow.brand }}，{{ evPassDialogRow.plate_number }}）
        </span>
      </div>
      <el-form label-width="110px">
        <el-form-item label="经办班委签字">
          <el-select v-model="evPassDialogForm.sign_no" style="width: 100%;">
            <el-option label="暂不签署" value="" />
            <el-option
              v-for="s in evPassSigners"
              :key="s.student_no"
              :label="s.is_external ? `${s.name}（域外账号）` : s.name"
              :value="s.student_no"
            />
          </el-select>
          <div style="font-size: 12px; color: var(--el-text-color-secondary); line-height: 1.5;">
            签的是批准当时这张图，之后换图也不会改动已生成的表。
            选「暂不签署」的话，申请表落款处不会出现「经办班委」这一行。
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="evPassDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="evPassDialogSubmitting" @click="doEvPassDialog">
          {{ evPassDialogMode === 'sign' ? '补签字' : '通过' }}
        </el-button>
      </template>
    </el-dialog>

    <!-- 上传成品 PDF 弹框 -->
    <el-dialog append-to-body v-model="certResultUploadVisible" :title="certResultType.uploadTitle" width="520px">
      <div v-if="certResultUploadRow">
        <div style="margin-bottom: 8px;">
          <strong>{{ certResultUploadRow.student_name }}</strong>（{{ certResultUploadRow.student_no }}）
        </div>
        <div style="margin-bottom: 16px; color: var(--el-text-color-regular);">
          {{ certResultType.title }}：{{ certResultUploadRow.title }}
        </div>
        <!-- 已经传过的可以逐份撤掉：传错了不用整单重来 -->
        <div v-if="certResultUploadRow.results?.length" class="cert-result-list">
          <div
            v-for="item in certResultUploadRow.results"
            :key="item.index"
            class="cert-result-item"
          >
            <span class="cert-result-name">{{ item.name }}</span>
            <el-button link type="danger" size="small" @click="removeCertResult(item.index)">
              删除
            </el-button>
          </div>
        </div>
        <el-upload
          v-if="certResultSlots > 0"
          :key="certResultUploadKey"
          :auto-upload="false"
          :limit="certResultSlots"
          :on-change="handleCertResultFileChange"
          :on-preview="previewUploadFile"
          :on-remove="handleCertResultRemove"
          :on-exceed="handleCertResultExceed"
          accept=".pdf,.zip,.rar,.7z"
          multiple
          drag
        >
          <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
          <div class="el-upload__text">将成品拖到此处，或<em>点击选择</em></div>
          <template #tip>
            <div class="el-upload__tip">
              PDF 或压缩包，单个不超过 50MB；一份申请最多 {{ MAX_CERT_RESULTS }} 份成品，
              这里还能传 {{ certResultSlots }} 份
            </div>
          </template>
        </el-upload>
        <p v-else class="el-upload__tip">已有 {{ MAX_CERT_RESULTS }} 份成品，删除后可继续上传。</p>
      </div>
      <template #footer>
        <el-button @click="certResultUploadVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="certResultUploading"
          :disabled="!certResultFiles.length"
          @click="doUploadCertResult"
        >
          上传{{ certResultUploading && certResultUploadProgress ? ` ${certResultUploadProgress}%` : '' }}
        </el-button>
      </template>
    </el-dialog>
    <!-- 代理请假：班委替多名同学提，一批共用一套时间、事由与证明材料 -->
    <el-dialog
      v-model="proxyDialog.visible"
      append-to-body
      title="代理请假"
      :width="isMobile ? '94%' : '640px'"
    >
      <el-form :label-width="isMobile ? '72px' : '90px'">
        <el-form-item label="同学">
          <el-select
            v-model="proxyDialog.nos"
            multiple
            filterable
            collapse-tags
            collapse-tags-tooltip
            placeholder="按姓名或学号搜索，可多选"
            style="width: 100%;"
          >
            <el-option
              v-for="item in students"
              :key="item.student_no"
              :label="`${item.name}（${item.student_no}）`"
              :value="item.student_no"
            />
          </el-select>
          <div class="proxy-quick">
            <span>快捷：</span>
            <el-button
              v-for="group in QUICK_GROUPS"
              :key="group.key"
              size="small"
              @click="pickQuick(group)"
            >
              {{ group.label }}
            </el-button>
            <el-button size="small" @click="proxyDialog.nos = []">清空</el-button>
          </div>
          <!-- 选了谁要看得见：一键选一群之后，总得能核对、能去掉不合适的那几个 -->
          <div v-if="proxyDialog.nos.length" class="proxy-picked">
            <el-tag
              v-for="no in proxyDialog.nos"
              :key="no"
              size="small"
              closable
              @close="removeProxyNo(no)"
            >
              {{ nameOf(no) }}
            </el-tag>
            <span class="proxy-count">已选 {{ proxyDialog.nos.length }} 人</span>
          </div>
        </el-form-item>
        <el-form-item label="类型">
          <el-select v-model="proxyDialog.leave_type" style="width: 120px;">
            <el-option label="病假" value="病假" />
            <el-option label="事假" value="事假" />
            <el-option label="公假" value="公假" />
          </el-select>
        </el-form-item>
        <!-- 和单人请假一个口径：只到「时」。value-format 里的 00 是字面量，
             选完分钟会落到整点，后端也不收带分钟的时间 -->
        <el-form-item label="请假时间" class="proxy-time">
          <el-date-picker
            v-model="proxyDialog.start_at"
            type="datetime"
            format="YYYY-MM-DD HH:00"
            value-format="YYYY-MM-DD HH:00"
            placeholder="开始"
            class="proxy-time-picker"
          />
          <span class="proxy-time-sep">至</span>
          <el-date-picker
            v-model="proxyDialog.end_at"
            type="datetime"
            format="YYYY-MM-DD HH:00"
            value-format="YYYY-MM-DD HH:00"
            placeholder="结束"
            class="proxy-time-picker"
          />
        </el-form-item>
        <el-form-item label="事由">
          <el-input
            v-model="proxyDialog.reason"
            type="textarea"
            :rows="3"
            maxlength="200"
            show-word-limit
            placeholder="这一批人共同的事由"
          />
        </el-form-item>
        <el-form-item label="证明材料">
          <el-upload
            :file-list="proxyFiles"
            :auto-upload="false"
            :limit="1"
            :on-change="onProxyProofChange"
            :on-preview="previewUploadFile"
            :on-remove="onProxyProofRemove"
            accept=".pdf,.jpg,.jpeg,.png,.gif,.bmp,.webp"
          >
            <el-button>选择文件</el-button>
            <template #tip>
              <div class="el-upload__tip">
                选填，可后由管理员补录；一批共用这一份
              </div>
            </template>
          </el-upload>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="proxyDialog.visible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="proxyDialog.submitting"
          @click="submitProxy"
        >
          提交（{{ proxyDialog.nos.length }} 人）
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { previewUploadFile } from '@/utils/uploadPreview'
import ListFeedback from '@/components/ListFeedback.vue'
import { useLatestRequest } from '@/composables/useLatestRequest'
import { useIsMobile } from '@/composables/useIsMobile'
import { usePageState } from '@/composables/usePageState'
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { blobErrorDetail, canPreviewFile, saveBlob, downloadFile, isPdfFile } from '@/utils/download'
import { Right, ChatDotRound, Paperclip, UploadFilled } from '@element-plus/icons-vue'
import {
  getChangeRequests,
  approveChangeRequest,
  rejectChangeRequest
} from '@/api/changeRequest'
import {
  getAdvisorSigners,
  getLeaveList,
  getLeaveBatches,
  submitProxyBatch,
  acceptLeaveBatch,
  approveLeaveBatch,
  rejectLeaveBatch,
  downloadLeaveBatchZip,
  acceptLeave,
  unacceptLeave,
  correctLeave,
  approveLeave,
  advisorSign,
  collegeSign,
  rejectLeave,
  revokeLeave,
  revokeLeaveBatch,
  downloadLeaveProof,
  uploadLeaveProof
} from '@/api/leave'
import { getStudentList } from '@/api/student'
import {
  getFeedbackList,
  getFeedbackDetail,
  markFeedbackRead,
  replyFeedback
} from '@/api/feedback'
import {
  getEvPassList,
  acceptEvPass,
  unacceptEvPass,
  correctEvPass,
  approveEvPass,
  signEvPass,
  getEvPassSigners,
  rejectEvPass,
  revokeEvPass
} from '@/api/evPass'
import { FIELD_LABELS, PHOTO_FIELD, STATUS_LABELS, STATUS_TYPES } from '@/utils/changeFields'
import { formatDate, formatDateTime, formatFileSize } from '@/utils/format'
import { copyText } from '@/utils/clipboard'
import Watermark from '@/components/Watermark.vue'
import FileViewer from '@/components/FileViewer.vue'
import ReviewSearch from '@/components/ReviewSearch.vue'
import DocketExport from '@/components/DocketExport.vue'
import { useWatermark } from '@/composables/useWatermark'
import { useDownloadProgress } from '@/composables/useDownloadProgress'
import { useUserStore } from '@/store/user'
import { useBadgeStore } from '@/store/badge'
import {
  getExportRequests,
  getExportRequestDetail,
  approveExportRequest,
  rejectExportRequest,
  downloadExportFile
} from '@/api/export'
import { createDocumentApi } from '@/api/certificate'
import { DOCUMENT_TYPES } from '@/utils/documentRequest'
import {
  getSignRequests,
  getSignStatus,
  signImageUrl,
  approveSignRequest,
  rejectSignRequest
} from '@/api/signPhoto'
import {
  getArchiveRequests,
  approveArchiveRequest,
  rejectArchiveRequest
} from '@/api/archiveView'

const userStore = useUserStore()
// 办件里各下载入口的进度：key 里带材料类型和行 id，同一时间只跑一个
const { percent: downloadPercent, isDownloading, run: runDownload } = useDownloadProgress()
const badgeStore = useBadgeStore()
const watermarkText = useWatermark()

const route = useRoute()

const loading = ref(false)
const loadError = ref('')
const reviewRequest = useLatestRequest()
const isMobile = useIsMobile()
const isTablet = useIsMobile(1024)

/** 操作列宽度：桌面 / iPad / 手机三档，避免 iPad 上还按桌面宽度吃满 */
function opWidth(desktop, tablet, mobile = 100) {
  if (isMobile.value) return mobile
  return isTablet.value ? tablet : desktop
}

// 从推送点进来时带着 ?tab=leave 之类的参数，直接落到对应分类；
// 不带参数（正常从菜单进）就还是老样子，停在信息修改申请
const TABS = ['change', 'leave', 'evpass', 'certificate', 'submission', 'signphoto', 'archive', 'export', 'feedback']
const activeTab = ref(TABS.includes(route.query.tab) ? route.query.tab : 'change')

/**
 * tab 上的待办红点数字，0 返回空串（不渲染红点）
 *
 * 数量取自 /api/badges 的 review_tabs，和侧边菜单的红点同一个接口、同一个口径。
 * 超过 99 收成 99+，同 App.vue 侧边菜单的做法。
 */
function tabBadge(tab) {
  const count = badgeStore.counts.review_tabs?.[tab] || 0
  if (!count) return ''
  return count > 99 ? '99+' : String(count)
}

/**
 * 审核列表的公共查询参数：状态 + 提交人（姓名/学号）+ 提交日期
 *
 * 空值一律不传，后端把「没传」理解为不过滤。日期是 YYYY-MM-DD，后端按自然日算。
 */
const appliedExportFilters = ref({})
function reviewParams(status, keyword, range) {
  const params = {}
  if (status) params.status = status
  const kw = (keyword || '').trim()
  if (kw) params.keyword = kw
  if (range?.length === 2) {
    params.start = range[0]
    params.end = range[1]
  }
  appliedExportFilters.value = { ...params }
  return params
}

// —— 信息修改申请 ——
const changeList = ref([])
const changeStatus = ref('')
const changeKeyword = ref('')
const changeRange = ref(null)

/**
 * 待审照片的对照图。old = 学生现在档案里那张，new = 这条申请里传的那张。
 *
 * 走专门的接口而不是 GET /api/students/{id}/photo：新照片在通过之前还没写进学生表，
 * 那条路两个方向都只会取到旧图。
 */
function reviewPhotoUrl(id, side) {
  return `/api/change-requests/${id}/photo?side=${side}`
}

// 证件照预览：缩略图太小看不清脸，点开走通用预览框，能缩放、旋转
const changePhotoViewerVisible = ref(false)
const changePhotoUrl = ref('')
const changePhotoFileName = ref('')
const changePhotoTitle = ref('')
const changePhotoDownloadName = ref('')

/**
 * 打开待审申请里的证件照。old = 学生档案里现在那张，new = 申请里新传的自备证件照
 *
 * 文件名要从 current / changes 里取：取图地址上只有 side 参数、没有后缀，
 * 而 FileViewer 靠文件名后缀判断该按图片还是 PDF 渲染。
 * 下载名换成「姓名_自备证件照_原/新照片.ext」，免得班委存下一个 uuid 名。
 */
function openChangePhoto(row, side) {
  const stored = side === 'old' ? row.current?.id_photo : row.changes?.id_photo
  const ext = (stored || '').match(/\.[^.]+$/)?.[0] || '.jpg'
  const sideLabel = side === 'old' ? '原照片' : '新照片'
  changePhotoUrl.value = reviewPhotoUrl(row.id, side)
  changePhotoFileName.value = stored || `id-photo${ext}`
  changePhotoTitle.value = `${row.student_name} 的自备证件照（${sideLabel}）`
  changePhotoDownloadName.value = `${row.student_name}_自备证件照_${sideLabel}${ext}`
  changePhotoViewerVisible.value = true
}

/** 图挂了就藏起来：历史申请的照片文件可能已经被清掉，别给班委一个碎图图标 */
function onImgError(e) {
  e.target.style.display = 'none'
}

async function fetchChangeList() {
  const requestId = reviewRequest.start()
  loadError.value = ''
  loading.value = true
  exportLoading.value = false
  try {
    const data = await getChangeRequests(
      reviewParams(changeStatus.value, changeKeyword.value, changeRange.value)
    )
    if (!reviewRequest.isCurrent(requestId)) return
    changeList.value = data
  } catch (e) {
    if (reviewRequest.isCurrent(requestId)) loadError.value = '申请列表加载失败'
  } finally {
    if (reviewRequest.isCurrent(requestId)) {
      loading.value = false
      exportLoading.value = false
      badgeStore.refresh()
    }
  }
}

// 同一行的同一个动作只允许一次在飞：连点/弱网重复点击直接丢掉，动作结束立刻放开。
// 只锁「这一次动作」，隔一会儿再审批、换一行、驳回后通过都不受影响
const acting = new Set()
/** 占位成功返回释放函数；已经有一次在飞就返回 null */
function beginActing(key) {
  if (acting.has(key)) return null
  acting.add(key)
  return () => acting.delete(key)
}

async function handleApproveChange(row) {
  const done = beginActing(`change-approve-${row.id}`)
  if (!done) return
  try {
    try {
      await ElMessageBox.confirm(
        `确定通过「${row.student_name}」的修改申请吗？通过后立即写入其学生信息。`,
        '审核确认',
        { type: 'warning', confirmButtonText: '通过', cancelButtonText: '取消' }
      )
    } catch (e) {
      return // 取消
    }
    await approveChangeRequest(row.id)
    ElMessage.success('已通过，修改已生效')
    fetchChangeList()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '操作失败')
  } finally {
    done()
  }
}

async function handleRejectChange(row) {
  const done = beginActing(`change-reject-${row.id}`)
  if (!done) return
  try {
    let reason
    try {
      const res = await ElMessageBox.prompt('请填写驳回理由，会展示给申请人', '驳回申请', {
        inputPlaceholder: '如：请填写真实邮箱',
        inputValidator: (v) => (v && v.trim() ? true : '请填写驳回理由'),
        confirmButtonText: '驳回',
        cancelButtonText: '取消'
      })
      reason = res.value.trim()
    } catch (e) {
      return // 取消
    }
    await rejectChangeRequest(row.id, reason)
    ElMessage.success('已驳回')
    fetchChangeList()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '操作失败')
  } finally {
    done()
  }
}

// 受理三件套。三个办件的动作逐字一样（受理、撤回受理、退回补正），
// 差别只在「调哪个接口」「刷新哪个列表」，所以收成一份，免得三处各写一遍再各自漂移。
// keyPrefix 区分请假/通行证/证明，免得不同实体的同号行互相挡
function makeReviewActions({ accept, unaccept, correct, reload, keyPrefix }) {
  const run = async (fn, okText) => {
    try {
      await fn()
      ElMessage.success(okText)
      reload()
    } catch (e) {
      ElMessage.error(e?.response?.data?.detail || '操作失败')
    }
  }
  return {
    accept: (row) => {
      const done = beginActing(`${keyPrefix}-accept-${row.id}`)
      if (!done) return
      run(() => accept(row.id, row), '已受理').finally(done)
    },
    unaccept: (row) => {
      const done = beginActing(`${keyPrefix}-unaccept-${row.id}`)
      if (!done) return
      ElMessageBox.confirm(
        '撤回后回到「待受理」。已经发出的审批结果不受影响。',
        '撤回受理',
        { confirmButtonText: '撤回受理', cancelButtonText: '取消', type: 'warning' }
      ).then(() => run(() => unaccept(row.id, row), '已撤回受理')).catch(() => {}).finally(done)
    },
    // 理由必填（会通知申请人），跟驳回同一个写法
    correct: (row) => {
      const done = beginActing(`${keyPrefix}-correct-${row.id}`)
      if (!done) return
      ElMessageBox.prompt('请写清楚要补什么，会通知申请人', '退回补正', {
        inputPlaceholder: '如：证明材料上的日期看不清，麻烦重传一张',
        inputValidator: (v) => (v && v.trim() ? true : '请写清楚要补什么'),
        confirmButtonText: '退回补正',
        cancelButtonText: '取消'
      }).then(({ value }) => run(() => correct(row.id, value.trim(), row), '已退回补正')).catch(() => {}).finally(done)
    }
  }
}

// —— 请假申请 ——
const leaveList = ref([])
const leaveDetailVisible = ref(false)
const leaveDetail = ref(null)
const leaveDetailFields = computed(() => {
  const row = leaveDetail.value
  return row ? [
    { label: '请假类型', value: row.leave_type },
    { label: '请假时间', value: `${formatDateTime(row.start_at)} 至 ${formatDateTime(row.end_at)}` },
    { label: '请假事由', value: row.reason },
    { label: '申请时间', value: formatDateTime(row.created_at) }
  ] : []
})
function openLeaveDetail(row) {
  leaveDetail.value = row
  leaveDetailVisible.value = true
}
// 默认「全部」（空串）：进来先看见所有的。上面那排按钮的四档见模板里的注释
const leaveStatus = ref('')
const leaveKeyword = ref('')
const leaveRange = ref(null)

/** 批次行 → 表格行。单人那行与老结构一致，批次行多带 is_batch / members */
function toLeaveRow(item) {
  const single = item.count === 1
  const first = (item.members && item.members[0]) || {}
  return {
    ...item,
    id: single ? first.id : (item.ids && item.ids[0]),
    is_batch: !single,
    count: item.count,
    members: item.members || [],
    // 批次行把成员名并成一句：一行里放不下十个名字，看明细点「成员」
    student_name: single
      ? first.student_name
      : `${first.student_name || '（多人）'} 等 ${item.count} 人`,
    student_no: single ? first.student_no || '' : ''
  }
}

// ---------- 代理请假 ----------
// 快捷按钮的判定全用学生表里现成的字段：班级职务 / 政治面貌 / 团学职务 / 性别
const QUICK_GROUPS = [
  { key: 'committee', label: '班委' },
  { key: 'league', label: '团员' },
  { key: 'union', label: '团学' },
  { key: 'male', label: '男生' },
  { key: 'female', label: '女生' }
]

const students = ref([])
const proxyDialog = reactive({
  visible: false,
  submitting: false,
  nos: [],
  leave_type: '事假',
  start_at: '',
  end_at: '',
  reason: '',
  proof: null
})

/** 职务类字段：空、「无」都算「没有职务」 */
function nameOf(no) {
  const hit = students.value.find((item) => item.student_no === no)
  return hit ? hit.name : no
}

function removeProxyNo(no) {
  proxyDialog.nos = proxyDialog.nos.filter((item) => item !== no)
}

function hasPosition(value) {
  const text = String(value || '').trim()
  return text !== '' && text !== '无'
}

function pickQuick(group) {
  const hit = students.value
    .filter((item) => {
      // 「无」在库里有值但不是职务：不排除它，点一下「班委」就是全班
      if (group.key === 'committee') return hasPosition(item.class_position)
      if (group.key === 'league') return item.political_status === '共青团员'
      if (group.key === 'union') return hasPosition(item.league_position)
      if (group.key === 'male') return item.gender === '男'
      if (group.key === 'female') return item.gender === '女'
      return false
    })
    .map((item) => item.student_no)
  if (!hit.length) return
  // 已经全选着就再点一次取消这一组：一键选一群之后总得有条反悔的路
  const allIn = hit.every((no) => proxyDialog.nos.includes(no))
  if (allIn) {
    proxyDialog.nos = proxyDialog.nos.filter((no) => !hit.includes(no))
    return
  }
  // 否则取并集：先点「团员」再点「男生」，要的是两类人
  proxyDialog.nos = Array.from(new Set([...proxyDialog.nos, ...hit]))
}

async function openProxyDialog() {
  proxyDialog.visible = true
  proxyDialog.nos = []
  proxyDialog.reason = ''
  proxyDialog.proof = null
  proxyFiles.value = []
  proxyDialog.start_at = ''
  proxyDialog.end_at = ''
  if (!students.value.length) {
    try {
      // 这个接口是分页的：返回 {items, total}，默认一页 20 条 —— 直接当数组用
      // 会拿不到人（下拉里全是 undefined）。代理请假要把全班摆出来，一次取满
      const res = await getStudentList({ page: 1, page_size: 500 })
      students.value = res.items || []
    } catch (e) {
      ElMessage.error(e?.response?.data?.detail || '学生列表加载失败')
    }
  }
}

const proxyFiles = ref([])

function onProxyProofChange(file, files) {
  proxyDialog.proof = file?.raw || null
  proxyFiles.value = files || []
}

function onProxyProofRemove() {
  proxyDialog.proof = null
  proxyFiles.value = []
}

async function submitProxy() {
  if (!proxyDialog.nos.length) return ElMessage.warning('请至少选择一名同学')
  if (!proxyDialog.start_at || !proxyDialog.end_at) return ElMessage.warning('请选择请假时间')
  if (!proxyDialog.reason.trim()) return ElMessage.warning('请填写请假事由')

  const form = new FormData()
  form.append('student_nos', JSON.stringify(proxyDialog.nos))
  form.append('leave_type', proxyDialog.leave_type)
  form.append('start_at', proxyDialog.start_at)
  form.append('end_at', proxyDialog.end_at)
  form.append('reason', proxyDialog.reason.trim())
  if (proxyDialog.proof) form.append('proof', proxyDialog.proof)

  proxyDialog.submitting = true
  try {
    const data = await submitProxyBatch(form)
    ElMessage.success(`已替 ${data.count} 名同学提交，等待管理员审核`)
    proxyDialog.visible = false
    fetchLeaveList()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '提交失败')
  } finally {
    proxyDialog.submitting = false
  }
}

// ---------- 批次审批 ----------
async function handleAcceptBatch(row) {
  try {
    const data = await acceptLeaveBatch(row.batch_no)
    ElMessage.success(data.message || '已受理')
    fetchLeaveList()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '受理失败')
  }
}

/**
 * 整批通过：和单人走同一个「意见 + 签字」弹窗
 *
 * 以前这里是一个纯文本二次确认，点确定就整批通过、班导师签字一律留空。
 * 但签字是批准这一步决定的，不是后续补的补丁 —— 直接跳过，打印出来的表
 * 落款就是空的，还得回头逐条补。所以批次也开弹窗，让签字在批准那一刻选，
 * 只是弹窗里提示一句「对每一份都生效」。
 */
function handleApproveBatch(row) {
  openLeaveDialog('approve', row)
}

async function handleRejectBatch(row) {
  let reason = ''
  try {
    const result = await ElMessageBox.prompt(
      `这 ${row.count} 人的请假一起驳回，理由对每个人都一样。`, '整批驳回',
      { type: 'warning', inputPlaceholder: '理由，如：时间与考试冲突' }
    )
    reason = (result.value || '').trim()
  } catch {
    return
  }
  if (!reason) return ElMessage.warning('请填写驳回理由')
  try {
    const data = await rejectLeaveBatch(row.batch_no, reason)
    ElMessage.success(data.message || '已驳回')
    fetchLeaveList()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '驳回失败')
  }
}

async function downloadBatchZip(row) {
  try {
    await runDownload(`leave-zip-${row.batch_no}`, async (onProgress) => {
      const blob = await downloadLeaveBatchZip(row.batch_no, onProgress)
      saveBlob(blob, `请假审批表_${row.count}人.zip`)
    })
  } catch (e) {
    ElMessage.error(await blobErrorDetail(e, '打包下载失败'))
  }
}

async function fetchLeaveList() {
  const requestId = reviewRequest.start()
  loadError.value = ''
  loading.value = true
  exportLoading.value = false
  try {
    const data = await getLeaveBatches(
      reviewParams(leaveStatus.value, leaveKeyword.value, leaveRange.value)
    )
    if (!reviewRequest.isCurrent(requestId)) return
    // 一批一行：单人申请也各占一行（count=1），字段摊平成表格认的形状
    leaveList.value = (data.items || []).map(toLeaveRow)
    const current = leaveList.value.find(row => row.id === leaveDetail.value?.id)
    if (current) leaveDetail.value = current
  } catch (e) {
    if (reviewRequest.isCurrent(requestId)) loadError.value = '请假列表加载失败'
  } finally {
    if (reviewRequest.isCurrent(requestId)) {
      loading.value = false
      exportLoading.value = false
      badgeStore.refresh()
    }
  }
}

const {
  accept: handleAcceptLeave,
  unaccept: handleUnacceptLeave,
  correct: handleCorrectLeave
} = makeReviewActions({
  accept: acceptLeave, unaccept: unacceptLeave, correct: correctLeave, reload: fetchLeaveList,
  keyPrefix: 'leave'
})

/**
 * 管理员撤销已通过的单子。三个办件的后果一样：变成「已撤销」终态、不再提供下载、
 * 不能再编辑也不能恢复，只有「不能再下载什么」这句文案不同
 *
 * *revoke* 收的是行本身，不是 id：请假那边一行可能是一批（行上没有 id，只有
 * batch_no 和 ids），由调用方决定是按批撤还是按条撤。
 */
function handleRevoke(row, label, revoke, reload, key) {
  const done = beginActing(`${key}-revoke-${row.id}`)
  if (!done) return
  ElMessageBox.confirm(
    `撤销后这条申请会变成「已撤销」，${label}不再提供下载，也不能再编辑。撤销后不能恢复，确定撤销吗？`,
    '撤销申请',
    { type: 'warning', confirmButtonText: '撤销', cancelButtonText: '取消' }
  ).then(async () => {
    try {
      await revoke(row)
      ElMessage.success('已撤销')
      reload()
    } catch (e) {
      ElMessage.error(e?.response?.data?.detail || '操作失败')
    }
  }).catch(() => {}).finally(done)
}

function handleRevokeLeave(row) {
  // 审核页的请假列表行**没有 id 字段**：一行要么是一批（batch_no + ids），
  // 要么是一条单人申请（ids 里只有它自己）。所以按批撤还是按条撤，得看 batch_no
  const isBatch = !!row.batch_no
  const label = isBatch ? `这一批 ${row.count} 份请假审批表` : '请假审批表'
  handleRevoke(
    isBatch ? { ...row, id: row.batch_no } : { ...row, id: row.ids?.[0] },
    label,
    isBatch
      ? () => revokeLeaveBatch(row.batch_no)
      : (target) => revokeLeave(target.id),
    fetchLeaveList,
    'leave'
  )
}

// 请假证明预览
const proofViewerVisible = ref(false)
const proofFileUrl = ref('')
const proofDownloadUrl = ref('')
const proofFileName = ref('')
const proofDownloadName = ref('')
const proofDownloadItems = ref([])
// 管理员补录证明：选中的行和正在上传的行（同一时间只允许一个）
const leaveProofInput = ref(null)
const leaveProofRow = ref(null)
const leaveProofUploading = ref(null)

function pickLeaveProof(row) {
  leaveProofRow.value = row
  if (!leaveProofInput.value) return
  leaveProofInput.value.value = ''
  leaveProofInput.value.click()
}

async function handleLeaveProofPicked(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  const row = leaveProofRow.value
  leaveProofRow.value = null
  if (!file || !row) return
  if (file.size > 50 * 1024 * 1024) {
    return ElMessage.warning('证明文件不能超过 50MB')
  }
  leaveProofUploading.value = row.id
  try {
    await uploadLeaveProof(row.id, file)
    ElMessage.success('证明已补录')
    fetchLeaveList()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '上传失败')
  } finally {
    leaveProofUploading.value = null
  }
}

// 管理员补录依据/范本：与请假补证明同一套路，区别是能补多个（累计最多 5 个）
// 份数上限与后端 certificates.MAX_ATTACHMENTS 对齐
const CERT_MAX_FILES = 5
const certProofInput = ref(null)
const certProofRow = ref(null)
const certProofUploading = ref(null)

function pickCertProof(row) {
  certProofRow.value = row
  if (!certProofInput.value) return
  certProofInput.value.value = ''
  certProofInput.value.click()
}

async function handleCertProofPicked(event) {
  const files = [...(event.target.files || [])]
  event.target.value = ''
  const row = certProofRow.value
  certProofRow.value = null
  if (!files.length || !row) return
  const tooBig = files.find((f) => f.size > 50 * 1024 * 1024)
  if (tooBig) return ElMessage.warning(`「${tooBig.name}」超过 50MB`)
  const room = CERT_MAX_FILES - (row.attachments?.length || 0)
  if (files.length > room) return ElMessage.warning(`最多还能补 ${room} 个`)
  certProofUploading.value = row.id
  try {
    await documentApiFor(row).uploadCertificateAttachment(row.id, files)
    ElMessage.success(files.length > 1 ? `已补 ${files.length} 个依据` : '依据已补录')
    fetchCertificateList()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '上传失败')
  } finally {
    certProofUploading.value = null
  }
}

function viewLeaveProof(row) {
  // 打开材料即受理。不 await：别让网络拖慢预览；出错也静默，管理员只是想看眼材料，
  // 不该因为已被别人审掉之类的缘故弹红条（显式的「受理」按钮是兜底）
  if (userStore.isAdmin) acceptLeave(row.id).then(fetchLeaveList).catch(() => {})
  // 预览用的文件路径（后端接口）。预览不带参数（记「查看」），
  // 弹窗里的下载按钮带 download=1（另记一笔「下载」）
  const proofBase = `/api/leaves/${row.id}/proof/admin`
  proofFileUrl.value = proofBase
  proofDownloadUrl.value = `${proofBase}?download=1`
  proofFileName.value = row.proof_original_name || '证明材料'
  // 下载命名规则：姓名_请假证明_开始日期YYYYMMDD.扩展名
  // 沿用请假审批表的命名模式，保持一致
  const ext = (row.proof_original_name || '').match(/\.[^.]+$/)?.[0] || ''
  const dateStr = formatDate(row.start_at).replace(/-/g, '')
  proofDownloadName.value = `${row.student_name}_请假证明_${dateStr}${ext}`
  proofDownloadItems.value = userStore.isAdmin && row.proof_raw_name
    ? [{name: proofDownloadName.value, url: proofFileUrl.value + '?download=1'},
       {name: row.proof_raw_name, url: proofFileUrl.value + '?download=1&original=1'}] : []
  proofViewerVisible.value = true
}

// 批准 / 补签字共用一套弹窗：'approve' 走通过接口，'sign' 走补签字接口
const leaveDialogVisible = ref(false)
const leaveDialogMode = ref('approve')
const leaveDialogRow = ref(null)
const leaveDialogSubmitting = ref(false)
const leaveDialogForm = ref({
  advisor_opinion: '',
  advisor_sign_no: '',
  college_opinion: '',
  college_sign_no: ''
})
// 能当签字人的管理员列表，第一次打开弹窗时拉一次就够了
const advisorSigners = ref([])

const leaveDialogTitle = computed(() => {
  const row = leaveDialogRow.value
  // 批次行标题带上人数：弹窗里选一次签字，动的是二十几份表，得让人一眼看见
  const suffix = row && row.is_batch ? `（整批 ${row.count} 人）` : ''
  if (leaveDialogMode.value === 'sign') return `补班导师签字${suffix}`
  if (leaveDialogMode.value === 'college') return `补学院意见 / 辅导员签字${suffix}`
  return `通过请假申请${suffix}`
})

// 按钮文案要说清这次动作的范围：批次是「通过 28 条」，不是含糊的「通过」
const leaveDialogSubmitText = computed(() => {
  const row = leaveDialogRow.value
  const count = row && row.is_batch ? row.count : 0
  if (leaveDialogMode.value === 'sign') return count ? `给 ${count} 人补签字` : '补签字'
  if (leaveDialogMode.value === 'college') return count ? `更新 ${count} 条学院意见` : '保存'
  return count ? `通过 ${count} 条` : '通过'
})

async function openLeaveDialog(mode, row) {
  leaveDialogMode.value = mode
  leaveDialogRow.value = row
  // 补签字时把当初填过的意见带出来，方便接着改；批准时是空白
  leaveDialogForm.value = {
    advisor_opinion: (mode === 'sign' && row.advisor_opinion) || '',
    advisor_sign_no: '',
    college_opinion: (mode === 'college' && row.college_opinion) || '',
    college_sign_no: ''
  }
  leaveDialogVisible.value = true
  if (!advisorSigners.value.length) {
    try {
      advisorSigners.value = await getAdvisorSigners()
    } catch (e) {
      ElMessage.error('签字人列表加载失败')
    }
  }
}

async function doLeaveDialog() {
  const row = leaveDialogRow.value
  if (!row) return
  leaveDialogSubmitting.value = true
  try {
    const payload = {
      advisor_opinion: leaveDialogForm.value.advisor_opinion,
      advisor_sign_no: leaveDialogForm.value.advisor_sign_no,
      college_opinion: leaveDialogForm.value.college_opinion,
      college_sign_no: leaveDialogForm.value.college_sign_no
    }
    if (leaveDialogMode.value === 'sign') {
      await advisorSign(row.id, {
        advisor_opinion: payload.advisor_opinion,
        advisor_sign_no: payload.advisor_sign_no
      })
      ElMessage.success(row.is_batch ? `已为这一批 ${row.count} 人补签字` : '已补签字')
    } else if (leaveDialogMode.value === 'college') {
      await collegeSign(row.id, {
        college_opinion: payload.college_opinion,
        college_sign_no: payload.college_sign_no
      })
      ElMessage.success(
        row.is_batch ? `这一批 ${row.count} 人的学院意见已更新` : '学院意见已更新'
      )
    } else if (row.is_batch) {
      // 批次走整批接口：一批一起过，签字和意见对每份都生效（后端同一个函数写）
      const data = await approveLeaveBatch(row.batch_no, payload)
      ElMessage.success(data.message || `已通过 ${row.count} 条`)
    } else {
      await approveLeave(row.id, payload)
      ElMessage.success('已通过')
    }
    leaveDialogVisible.value = false
    fetchLeaveList()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '操作失败')
  } finally {
    leaveDialogSubmitting.value = false
  }
}

function handleRejectLeave(row) {
  const done = beginActing(`leave-reject-${row.id}`)
  if (!done) return
  ElMessageBox.prompt('请填写驳回理由，会展示给申请人', '驳回申请', {
    inputPlaceholder: '如：证明材料不完整',
    inputValidator: (v) => (v && v.trim() ? true : '请填写驳回理由'),
    confirmButtonText: '驳回',
    cancelButtonText: '取消'
  }).then(async ({ value }) => {
    try {
      await rejectLeave(row.id, value.trim())
      ElMessage.success('已驳回')
      fetchLeaveList()
    } catch (e) {
      ElMessage.error(e?.response?.data?.detail || '操作失败')
    }
  }).catch(() => {}).finally(done)
}

// 请假审批表预览：预览走 inline（记「查看」），弹窗里的下载带 download=1（记「下载」）
const leaveTableViewer = reactive({
  visible: false,
  url: '',
  downloadUrl: '',
  fileName: ''
})

function openLeaveTableViewer(row) {
  const base = `/api/leaves/${row.id}/pdf`
  leaveTableViewer.url = base
  leaveTableViewer.downloadUrl = `${base}?download=1`
  leaveTableViewer.fileName =
    `${row.student_name}_请假审批表_${formatDate(row.start_at).replace(/-/g, '')}.pdf`
  leaveTableViewer.visible = true
}

// —— 电动车通行证 ——
// 班委能看列表、看行驶证、下载已通过的申请表和承诺书（留档用），
// 但通过/驳回只有管理员能点 —— 和后端 ev_passes.py 里
// committee_required / admin_required / _pdf_target 的划分一致
const evPassList = ref([])
const evDetailVisible = ref(false)
const evDetail = ref(null)
const evDetailFields = computed(() => {
  const row = evDetail.value
  return row ? [
    { label: '车辆品牌', value: row.brand },
    { label: '牌照号', value: row.plate_number },
    { label: '申请时间', value: formatDateTime(row.created_at) }
  ] : []
})
function openEvDetail(row) {
  evDetail.value = row
  evDetailVisible.value = true
}
const evPassStatus = ref('')
const evPassKeyword = ref('')
const evPassRange = ref(null)

async function fetchEvPassList() {
  const requestId = reviewRequest.start()
  loadError.value = ''
  loading.value = true
  exportLoading.value = false
  try {
    const data = await getEvPassList(
      reviewParams(evPassStatus.value, evPassKeyword.value, evPassRange.value)
    )
    if (!reviewRequest.isCurrent(requestId)) return
    evPassList.value = data
    const current = evPassList.value.find(row => row.id === evDetail.value?.id)
    if (current) evDetail.value = current
  } catch (e) {
    if (reviewRequest.isCurrent(requestId)) loadError.value = '通行证申请列表加载失败'
  } finally {
    if (reviewRequest.isCurrent(requestId)) {
      loading.value = false
      exportLoading.value = false
      badgeStore.refresh()
    }
  }
}

const {
  accept: handleAcceptEvPass,
  unaccept: handleUnacceptEvPass,
  correct: handleCorrectEvPass
} = makeReviewActions({
  accept: acceptEvPass, unaccept: unacceptEvPass, correct: correctEvPass, reload: fetchEvPassList,
  keyPrefix: 'evpass'
})

// 行驶证预览（班委和管理员走 /license/admin 这个口）
const evLicenseViewerVisible = ref(false)
const evLicenseFileUrl = ref('')
const evLicenseFileName = ref('')
const evLicenseDownloadName = ref('')
const evLicenseDownloadItems = ref([])

function viewEvLicense(row) {
  // 打开行驶证即受理（不 await、出错静默，理由同请假那边）
  if (userStore.isAdmin) acceptEvPass(row.id).then(fetchEvPassList).catch(() => {})
  evLicenseFileUrl.value = `/api/ev-passes/${row.id}/license/admin`
  evLicenseFileName.value = row.license_original_name || '行驶证'
  // 下载命名沿用请假证明的模式：姓名_材料名_日期
  const ext = (row.license_original_name || '').match(/\.[^.]+$/)?.[0] || ''
  const dateStr = formatDate(row.created_at).replace(/-/g, '')
  evLicenseDownloadName.value = `${row.student_name}_电动车行驶证_${dateStr}${ext}`
  evLicenseDownloadItems.value = userStore.isAdmin && row.license_raw_name
    ? [{name: evLicenseDownloadName.value, url: evLicenseFileUrl.value + '?download=1'},
       {name: row.license_raw_name, url: evLicenseFileUrl.value + '?download=1&original=1'}] : []
  evLicenseViewerVisible.value = true
}

// 行驶证复印件（管理员打印用）：后端按申请和所选图片来源现生成 PDF
const evCopyViewerVisible = ref(false)
const evCopyFileUrl = ref('')
const evCopyFileName = ref('')

// 学生上传的行驶证是 PDF 的不提供复印件（原件本身就是打印件，再生成没意义）
function canCopyLicense(row) {
  return Boolean(row.license_original_name) && !/\.pdf$/i.test(row.license_original_name)
}

function openEvCopy(row, source = 'original') {
  const dateStr = formatDate(row.created_at).replace(/-/g, '')
  evCopyFileUrl.value = `/api/ev-passes/${row.id}/copy-pdf?source=${source}`
  evCopyFileName.value = `${row.student_name}_电动车行驶证复印件_${dateStr}.pdf`
  evCopyViewerVisible.value = true
}

// 申请表 / 承诺书预览：两类文档处理完全一样，只是地址和名字不同
const evDocViewer = reactive({
  visible: false,
  url: '',
  downloadUrl: '',
  fileName: '',
  title: ''
})

function openEvPassDocViewer(row, kind) {
  const isPass = kind === 'pass'
  const label = isPass ? '电动车通行证申请表' : '电动车承诺书'
  const base = `/api/ev-passes/${row.id}/${isPass ? 'pass-pdf' : 'promise-pdf'}`
  evDocViewer.url = base
  evDocViewer.downloadUrl = `${base}?download=1`
  evDocViewer.fileName =
    `${row.student_name}_${label}_${formatDate(row.created_at).replace(/-/g, '')}.pdf`
  evDocViewer.title = label
  evDocViewer.visible = true
}

// 批准 / 补签字共用一套弹窗：'approve' 走通过接口，'sign' 走补签字接口
const evPassDialogVisible = ref(false)
const evPassDialogMode = ref('approve')
const evPassDialogRow = ref(null)
const evPassDialogSubmitting = ref(false)
const evPassDialogForm = ref({ sign_no: '' })
// 能当经办班委签字人的账号（班委及以上、签字图在盘上），第一次打开弹窗时拉一次
const evPassSigners = ref([])

const evPassDialogTitle = computed(
  () => (evPassDialogMode.value === 'sign' ? '补经办班委签字' : '通过电动车通行证申请')
)

async function openEvPassDialog(mode, row) {
  evPassDialogMode.value = mode
  evPassDialogRow.value = row
  evPassDialogForm.value = { sign_no: '' }
  evPassDialogVisible.value = true
  if (!evPassSigners.value.length) {
    try {
      evPassSigners.value = await getEvPassSigners()
    } catch (e) {
      ElMessage.error('签字人列表加载失败')
    }
  }
}

async function doEvPassDialog() {
  const row = evPassDialogRow.value
  if (!row) return
  const payload = { sign_no: evPassDialogForm.value.sign_no }
  // 补签字就是要补一个签字，选「暂不签署」等于什么都没做 —— 后端也会 400，
  // 在前端拦一下，省一次「点了没反应」的往返
  if (evPassDialogMode.value === 'sign' && !payload.sign_no) {
    ElMessage.warning('请选择签字人')
    return
  }
  evPassDialogSubmitting.value = true
  try {
    if (evPassDialogMode.value === 'sign') {
      await signEvPass(row.id, payload)
      ElMessage.success('已补签字')
    } else {
      await approveEvPass(row.id, payload)
      ElMessage.success('已通过，申请人现在可以下载申请表和承诺书')
    }
    evPassDialogVisible.value = false
    fetchEvPassList()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '操作失败')
  } finally {
    evPassDialogSubmitting.value = false
  }
}

function handleRejectEvPass(row) {
  const done = beginActing(`evpass-reject-${row.id}`)
  if (!done) return
  ElMessageBox.prompt('请填写驳回理由，会展示给申请人', '驳回申请', {
    inputPlaceholder: '如：行驶证照片不清晰',
    inputValidator: (v) => (v && v.trim() ? true : '请填写驳回理由'),
    confirmButtonText: '驳回',
    cancelButtonText: '取消'
  }).then(async ({ value }) => {
    try {
      await rejectEvPass(row.id, value.trim())
      ElMessage.success('已驳回')
      fetchEvPassList()
    } catch (e) {
      ElMessage.error(e?.response?.data?.detail || '操作失败')
    }
  }).catch(() => {}).finally(done)
}

function handleRevokeEvPass(row) {
  handleRevoke(row, '申请表和承诺书', (target) => revokeEvPass(target.id), fetchEvPassList, 'evpass')
}

// —— 证明开具 ——
// 班委只能看到列表（标题与收文单位脱敏）；附件、成品、受理、审批全部归管理员
const certificateList = ref([])
const documentTabs = Object.entries(DOCUMENT_TYPES).map(([kind, value]) => ({ kind, ...value }))
const documentKind = computed(() => activeTab.value === 'submission' ? 'submission' : 'certificate')
const documentFilters = reactive({
  certificate: { status: '', keyword: '', range: null },
  submission: { status: '', keyword: '', range: null }
})
const documentField = key => computed({
  get: () => documentFilters[documentKind.value][key],
  set: value => { documentFilters[documentKind.value][key] = value }
})
const certificateStatus = documentField('status')
const certificateKeyword = documentField('keyword')
const certificateRange = documentField('range')
const documentApis = Object.fromEntries(documentTabs.map(type => [type.kind, createDocumentApi(type.api)]))
const documentTypeFor = row => DOCUMENT_TYPES[row?.kind || documentKind.value]
const documentApiFor = row => documentApis[row?.kind || documentKind.value]


async function fetchCertificateList() {
  const kind = documentKind.value
  const requestId = reviewRequest.start()
  loadError.value = ''
  loading.value = true
  exportLoading.value = false
  try {
    const data = await documentApis[kind].getCertificateList(
      reviewParams(certificateStatus.value, certificateKeyword.value, certificateRange.value)
    )
    if (!reviewRequest.isCurrent(requestId)) return
    certificateList.value = data
  } catch (e) {
    if (reviewRequest.isCurrent(requestId)) loadError.value = `${DOCUMENT_TYPES[kind].name}申请列表加载失败`
  } finally {
    if (reviewRequest.isCurrent(requestId)) {
      loading.value = false
      exportLoading.value = false
      badgeStore.refresh()
    }
  }
}

// 证明详情：列表对管理员本来就带着正文和其他要求，直接拿当前行渲染，不再多打一次接口
const certDetailVisible = ref(false)
const certDetail = ref(null)
const certDetailType = computed(() => documentTypeFor(certDetail.value))

function openCertDetail(row) {
  certDetail.value = row
  certDetailVisible.value = true
}

const {
  accept: handleAcceptCertificate,
  unaccept: handleUnacceptCertificate,
  correct: handleCorrectCertificate
} = makeReviewActions({
  accept: (id, row) => documentApiFor(row).acceptCertificate(id),
  unaccept: (id, row) => documentApiFor(row).unacceptCertificate(id),
  correct: (id, reason, row) => documentApiFor(row).correctCertificate(id, reason),
  reload: fetchCertificateList,
  keyPrefix: 'certificate'
})

// 证明附件预览
const certAttachViewerVisible = ref(false)
const certAttachFileUrl = ref('')
const certAttachFileName = ref('')
const certAttachDownloadName = ref('')
const certAttachDownloadItems = ref([])

function viewCertAttachment(row, index = 0) {
  if (!row.attachments?.length) return
  // 打开附件即受理（不 await、出错静默，理由同请假那边）
  if (userStore.isAdmin) documentApiFor(row).acceptCertificate(row.id).then(fetchCertificateList).catch(() => {})
  const item = row.attachments[index] || row.attachments[0]
  // 附件只有管理员看得到，走 admin 路径（班委在列表里连按钮都没有）
  certAttachFileUrl.value = `/api${documentTypeFor(row).api}/${row.id}/attachment/${index}/admin`
  certAttachFileName.value = item.name
  const ext = (item.name || '').match(/\.[^.]+$/)?.[0] || ''
  const dateStr = formatDate(row.created_at).replace(/-/g, '')
  const certPart = row.attachments.length > 1 ? `_${index + 1}` : ''
  certAttachDownloadName.value = `${row.student_name}_${documentTypeFor(row).noun}依据${certPart}_${dateStr}${ext}`
  certAttachDownloadItems.value = userStore.isAdmin && item.raw_name
    ? [{name: certAttachDownloadName.value, url: certAttachFileUrl.value + '?download=1'},
       {name: item.raw_name, url: certAttachFileUrl.value + '?download=1&original=1'}] : []
  certAttachViewerVisible.value = true
}

// 多附件时打包成一个 zip 下载（逐个另存太费事）
async function downloadCertAttachmentsZip(row) {
  if ((row.attachments?.length || 0) < 2) return
  try {
    await runDownload(`cert-zip-${row.id}`, async (onProgress) => {
      const blob = await documentApiFor(row).downloadCertificateAttachmentsZip(row.id, onProgress)
      const dateStr = formatDate(row.created_at).replace(/-/g, '')
      saveBlob(blob, `${row.student_name}_${documentTypeFor(row).noun}依据_${dateStr}.zip`)
    })
  } catch (e) {
    ElMessage.error(await blobErrorDetail(e, '打包下载失败'))
  }
}

// 详情弹窗里下载单个附件：文件名口径和预览时另存的一致
async function downloadCertAttachmentFile(row, index, original = false) {
  const item = row.attachments?.[index]
  if (!item) return
  try {
    await runDownload(`cert-att-${row.id}-${index}`, async () => {
      if (original) {
        await downloadFile(`/api${documentTypeFor(row).api}/${row.id}/attachment/${index}/admin?download=1&original=1`, item.raw_name)
        return
      }
      const ext = (item.name || '').match(/\.[^.]+$/)?.[0] || ''
      const dateStr = formatDate(row.created_at).replace(/-/g, '')
      const certPart = row.attachments.length > 1 ? `_${index + 1}` : ''
      const name = `${row.student_name}_${documentTypeFor(row).noun}依据${certPart}_${dateStr}${ext}`
      if (isPdfFile(name)) {
        await downloadFile(`/api${documentTypeFor(row).api}/${row.id}/attachment/${index}/admin?download=1`, name)
        return
      }
      const blob = await documentApiFor(row).downloadCertificateAttachment(row.id, index, true)
      saveBlob(blob, name)
    })
  } catch (e) {
    ElMessage.error(await blobErrorDetail(e, '下载失败'))
  }
}

// 成品证明预览：能预览的先看再在弹窗里下载；压缩包等不能预览的直接走下载
const certResultViewer = reactive({
  visible: false,
  url: '',
  downloadUrl: '',
  fileName: '',
  title: '成品证明'
})

function openCertResultViewer(row, index = 0) {
  const item = row.results?.[index]
  const name = item?.name || `${row.student_name}_${documentTypeFor(row).noun}.pdf`
  if (!canPreviewFile(name)) {
    downloadCertResult(row, index)
    return
  }
  const base = `/api${documentTypeFor(row).api}/${row.id}/result/${index}`
  certResultViewer.url = base
  certResultViewer.downloadUrl = `${base}?download=1`
  certResultViewer.fileName = name
  certResultViewer.title = documentTypeFor(row).resultTitle
  certResultViewer.visible = true
}

// 成品直接下载（管理员用，压缩包等不可预览时走这里）
async function downloadCertResult(row, index = 0) {
  const item = row.results?.[index]
  const name = item?.name || `${row.student_name}_${documentTypeFor(row).noun}.pdf`
  try {
    await runDownload(`cert-${row.id}`, async (onProgress) => {
      if (isPdfFile(name)) {
        await downloadFile(`/api${documentTypeFor(row).api}/${row.id}/result/${index}?download=1`, name)
        return
      }
      const blob = await documentApiFor(row).downloadCertificateResult(row.id, index, onProgress)
      saveBlob(blob, name)
    })
  } catch (e) {
    ElMessage.error(await blobErrorDetail(e, '下载失败'))
  }
}

async function downloadCertResultsZip(row) {
  try {
    await runDownload(`cert-zip-${row.id}`, async (onProgress) => {
      const blob = await documentApiFor(row).downloadCertificateResultsZip(row.id, onProgress)
      saveBlob(blob, `${row.student_name}_${documentTypeFor(row).noun}成品.zip`)
    })
  } catch (e) {
    ElMessage.error(await blobErrorDetail(e, '下载失败'))
  }
}

function handleApproveCertificate(row) {
  const done = beginActing(`certificate-approve-${row.id}`)
  if (!done) return
  ElMessageBox.confirm(
    `确定通过「${row.student_name}」的${documentTypeFor(row).name}申请吗？\n` +
    `${documentTypeFor(row).title}：${row.title}\n${documentTypeFor(row).recipient}：${row.recipient}`,
    '审批确认',
    { type: 'warning', confirmButtonText: '通过', cancelButtonText: '取消' }
  ).then(async () => {
    try {
      await documentApiFor(row).approveCertificate(row.id)
      ElMessage.success('已通过，请上传成品')
      fetchCertificateList()
      // 通过后直接弹上传成品的对话框
      openCertResultUpload({ ...row, status: 'approved' })
    } catch (e) {
      ElMessage.error(e?.response?.data?.detail || '操作失败')
    }
  }).catch(() => {}).finally(done)
}

function handleRejectCertificate(row) {
  const done = beginActing(`certificate-reject-${row.id}`)
  if (!done) return
  ElMessageBox.prompt('请填写驳回理由，会展示给申请人', '驳回申请', {
    inputPlaceholder: '如：材料不完整',
    inputValidator: (v) => (v && v.trim() ? true : '请填写驳回理由'),
    confirmButtonText: '驳回',
    cancelButtonText: '取消'
  }).then(async ({ value }) => {
    try {
      await documentApiFor(row).rejectCertificate(row.id, value.trim())
      ElMessage.success('已驳回')
      fetchCertificateList()
    } catch (e) {
      ElMessage.error(e?.response?.data?.detail || '操作失败')
    }
  }).catch(() => {}).finally(done)
}

function handleRevokeCertificate(row) {
  handleRevoke(row, `${documentTypeFor(row).noun}成品`, (target) => documentApiFor(target).revokeCertificate(target.id), fetchCertificateList, 'certificate')
}

// —— 签字查看申请（仅管理员审批）——
const signList = ref([])
const signStatus = ref('')
const signKeyword = ref('')
const signRange = ref(null)
const signViewerVisible = ref(false)
const signFileUrl = ref('')
const signFileName = ref('')

async function fetchSignList() {
  const requestId = reviewRequest.start()
  loadError.value = ''
  loading.value = true
  exportLoading.value = false
  try {
    const res = await getSignRequests(
      reviewParams(signStatus.value, signKeyword.value, signRange.value)
    )
    if (!reviewRequest.isCurrent(requestId)) return
    signList.value = res.items || []
  } catch (e) {
    if (reviewRequest.isCurrent(requestId)) loadError.value = '签字申请列表加载失败'
  } finally {
    if (reviewRequest.isCurrent(requestId)) {
      loading.value = false
      exportLoading.value = false
      badgeStore.refresh()
    }
  }
}

/** 管理员看一眼这条申请要看的那张签字图。取图不受审批限制，但**文件名得现问** ——
 *  列表里只有学号姓名，而预览组件靠文件名后缀判类型，库里那个 uuid 名不能给前端 */
async function viewSignImage(row) {
  try {
    const s = await getSignStatus(row.student_id)
    if (!s.download_name) {
      ElMessage.warning('该学生现在没有签字图片')
      return
    }
    signFileUrl.value = signImageUrl(row.student_id, s.download_name)
    signFileName.value = s.download_name
    signViewerVisible.value = true
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '加载失败')
  }
}

function handleApproveSign(row) {
  const done = beginActing(`sign-approve-${row.id}`)
  if (!done) return
  ElMessageBox.confirm(
    `确定通过「${row.applicant_name}」查看「${row.student_name}」签字的申请吗？\n` +
    '通过后他可以在 1 小时内查看，过期要重新申请。',
    '审批确认',
    { type: 'warning', confirmButtonText: '通过', cancelButtonText: '取消' }
  ).then(async () => {
    try {
      await approveSignRequest(row.id)
      ElMessage.success('已通过')
      fetchSignList()
    } catch (e) {
      ElMessage.error(e?.response?.data?.detail || '操作失败')
    }
  }).catch(() => {}).finally(done)
}

function handleRejectSign(row) {
  const done = beginActing(`sign-reject-${row.id}`)
  if (!done) return
  ElMessageBox.prompt('请填写驳回理由，会展示给申请人', '驳回申请', {
    inputPlaceholder: '如：用途不明确',
    inputValidator: (v) => (v && v.trim() ? true : '请填写驳回理由'),
    confirmButtonText: '驳回',
    cancelButtonText: '取消'
  }).then(async ({ value }) => {
    try {
      await rejectSignRequest(row.id, value.trim())
      ElMessage.success('已驳回')
      fetchSignList()
    } catch (e) {
      ElMessage.error(e?.response?.data?.detail || '操作失败')
    }
  }).catch(() => {}).finally(done)
}

// —— 完整档案查看申请（仅管理员审批）——
const archiveList = ref([])
const archiveStatus = ref('')
const archiveKeyword = ref('')
const archiveRange = ref(null)

async function fetchArchiveList() {
  const requestId = reviewRequest.start()
  loadError.value = ''
  loading.value = true
  exportLoading.value = false
  try {
    const res = await getArchiveRequests(
      reviewParams(archiveStatus.value, archiveKeyword.value, archiveRange.value)
    )
    if (!reviewRequest.isCurrent(requestId)) return
    archiveList.value = res.items || []
  } catch (e) {
    if (reviewRequest.isCurrent(requestId)) loadError.value = '档案申请列表加载失败'
  } finally {
    if (reviewRequest.isCurrent(requestId)) {
      loading.value = false
      exportLoading.value = false
      badgeStore.refresh()
    }
  }
}

function handleApproveArchive(row) {
  const done = beginActing(`archive-approve-${row.id}`)
  if (!done) return
  ElMessageBox.confirm(
    `确定通过「${row.applicant_name}」查看「${row.student_name}」完整档案的申请吗？\n` +
    '通过后他可以在 1 小时内查看，过期要重新申请。',
    '审批确认',
    { type: 'warning', confirmButtonText: '通过', cancelButtonText: '取消' }
  ).then(async () => {
    try {
      await approveArchiveRequest(row.id)
      ElMessage.success('已通过')
      fetchArchiveList()
    } catch (e) {
      ElMessage.error(e?.response?.data?.detail || '操作失败')
    }
  }).catch(() => {}).finally(done)
}

function handleRejectArchive(row) {
  const done = beginActing(`archive-reject-${row.id}`)
  if (!done) return
  ElMessageBox.prompt('请填写驳回理由，会展示给申请人', '驳回申请', {
    inputPlaceholder: '如：用途不明确',
    inputValidator: (v) => (v && v.trim() ? true : '请填写驳回理由'),
    confirmButtonText: '驳回',
    cancelButtonText: '取消'
  }).then(async ({ value }) => {
    try {
      await rejectArchiveRequest(row.id, value.trim())
      ElMessage.success('已驳回')
      fetchArchiveList()
    } catch (e) {
      ElMessage.error(e?.response?.data?.detail || '操作失败')
    }
  }).catch(() => {}).finally(done)
}

// 上传成品 PDF
const certResultUploadVisible = ref(false)
const certResultUploadKey = ref(0)
function openCertResultUpload(row) {
  if (certResultUploading.value) return
  certResultUploadRow.value = row
  certResultFiles.value = []
  certResultUploadProgress.value = 0
  certResultUploadKey.value++
  certResultUploadVisible.value = true
}
const certResultUploadRow = ref(null)
const certResultType = computed(() => documentTypeFor(certResultUploadRow.value))
const certResultFiles = ref([])
const certResultUploading = ref(false)
const certResultUploadProgress = ref(0)
/** 一份证明最多几份成品，和后端 MAX_RESULTS 对齐 */
const MAX_CERT_RESULTS = 5
/** 这次还能传几份：已有的成品占坑 */
const certResultSlots = computed(() =>
  Math.max(MAX_CERT_RESULTS - (certResultUploadRow.value?.results?.length || 0), 0)
)

function handleCertResultFileChange(file, files) {
  // 一次多选：on-change 每次只给一个 file，但能拿到这一批的全部
  const raws = (files || []).map((item) => item.raw).filter(Boolean)
  const ok = raws.filter((raw) => raw.size <= 50 * 1024 * 1024)
  if (ok.length !== raws.length) {
    ElMessage.error('单个成品不超过 50MB，超限的那份已略过')
  }
  certResultFiles.value = ok
}

function handleCertResultRemove(file, files) {
  certResultFiles.value = (files || []).map((item) => item.raw).filter(Boolean)
}

function handleCertResultExceed() {
  ElMessage.warning(`一份申请最多 ${MAX_CERT_RESULTS} 份成品`)
}

/** 撤掉已经传上去的一份（传错了不用整单重来） */
async function removeCertResult(index) {
  const row = certResultUploadRow.value
  if (!row) return
  try {
    await ElMessageBox.confirm('删除这一份成品？申请人那边会看不到它。', '删除成品', {
      type: 'warning'
    })
  } catch {
    return
  }
  try {
    const res = await documentApiFor(row).deleteCertificateResult(row.id, index)
    certResultUploadRow.value = { ...row, results: res.results || [] }
    fetchCertificateList()
    ElMessage.success('已删除')
  } catch (e) {
    ElMessage.error('删除失败：' + (e.response?.data?.detail || e.message))
  }
}

async function doUploadCertResult() {
  if (!certResultFiles.value.length || !certResultUploadRow.value) return
  certResultUploading.value = true
  certResultUploadProgress.value = 0
  try {
    await documentApiFor(certResultUploadRow.value).uploadCertificateResults(
      certResultUploadRow.value.id,
      certResultFiles.value,
      (loaded, total) => {
        certResultUploadProgress.value = total ? Math.round((loaded / total) * 100) : 0
      }
    )
    ElMessage.success('成品上传成功')
    certResultUploadVisible.value = false
    fetchCertificateList()
  } catch (e) {
    ElMessage.error('上传失败：' + (e.response?.data?.detail || e.message))
  } finally {
    certResultUploading.value = false
  }
}

// —— 导出申请 ——
const exportList = ref([])
const exportStatus = ref('')
const exportKeyword = ref('')
const exportRange = ref(null)
const exportLoading = ref(false)
// 正在下载的那条申请：按钮转圈 + 显示百分比
const exportDownloadingId = ref(null)
const exportDownloadPercent = ref(0)
const exportDetailVisible = ref(false)
const exportDetailLoading = ref(false)
const exportDetail = ref(null)

async function fetchExportList() {
  const requestId = reviewRequest.start()
  loadError.value = ''
  loading.value = true
  exportLoading.value = true
  try {
    const res = await getExportRequests({
      ...reviewParams(exportStatus.value, exportKeyword.value, exportRange.value),
      page: 1,
      page_size: 100
    })
    if (!reviewRequest.isCurrent(requestId)) return
    exportList.value = res.items || []
  } catch (e) {
    if (reviewRequest.isCurrent(requestId)) loadError.value = '加载导出申请列表失败'
    console.error(e)
  } finally {
    if (reviewRequest.isCurrent(requestId)) {
      loading.value = false
      exportLoading.value = false
      // 顺手刷一下红点，原因同 fetchFeedbackList 里的说明
      badgeStore.refresh()
    }
  }
}

async function openExportDetail(row) {
  exportDetailVisible.value = true
  exportDetailLoading.value = true
  exportDetail.value = null
  try {
    exportDetail.value = await getExportRequestDetail(row.id)
  } catch (e) {
    exportDetailVisible.value = false
    ElMessage.error(e?.response?.data?.detail || '读取导出详情失败')
  } finally {
    exportDetailLoading.value = false
  }
}

function scopeLabel(type) {
  return {
    all: '全部学生',
    filtered: '筛选结果',
    selected: '手动勾选',
    id_range: '学号范围'
  }[type] || type
}

function exportTypeLabel(type) {
  return {
    excel_list: '名单 Excel',
    pdf_individual: '个人信息表 PDF',
    photo_zip: '学生照片 zip'
  }[type] || type
}

function exportStatusTag(status) {
  return {
    pending: 'warning',
    approved: 'success',
    generated: 'success',
    rejected: 'danger',
    failed: 'info'
  }[status] || 'info'
}

function exportStatusLabel(status) {
  return {
    pending: '待审核',
    approved: '已通过',
    generated: '已生成',
    rejected: '已驳回',
    failed: '生成失败'
  }[status] || status
}

async function handleApproveExport(row) {
  const done = beginActing(`export-approve-${row.id}`)
  if (!done) return
  ElMessageBox.confirm(
    `确定通过 ${row.student_name} 的导出申请？\n通过后会自动生成文件。`,
    '通过申请',
    { type: 'success', confirmButtonText: '通过', cancelButtonText: '取消' }
  ).then(async () => {
    try {
      await approveExportRequest(row.id)
      ElMessage.success('已通过，文件生成中…')
      fetchExportList()
    } catch (e) {
      ElMessage.error(e?.response?.data?.detail || '操作失败')
    }
  }).catch(() => {}).finally(done)
}

async function handleRejectExport(row) {
  const done = beginActing(`export-reject-${row.id}`)
  if (!done) return
  ElMessageBox.prompt('请输入驳回理由', '驳回申请', {
    confirmButtonText: '驳回',
    cancelButtonText: '取消',
    type: 'warning',
    inputPattern: /.+/,
    inputErrorMessage: '请填写驳回理由'
  }).then(async ({ value }) => {
    try {
      await rejectExportRequest(row.id, value)
      ElMessage.success('已驳回')
      fetchExportList()
    } catch (e) {
      ElMessage.error(e?.response?.data?.detail || '操作失败')
    }
  }).catch(() => {}).finally(done)
}

async function handleDownloadExport(row) {
  // 导出的 zip 可能几十 MB，按钮上显示百分比（同「资料下载」的做法）
  exportDownloadingId.value = row.id
  exportDownloadPercent.value = 0
  try {
    const blob = await downloadExportFile(row.id, (loaded, total) => {
      exportDownloadPercent.value = total ? Math.round((loaded / total) * 100) : 0
    })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = row.file_original_name || '学生信息导出'
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
    ElMessage.success('下载完成')
  } catch (e) {
    // 响应是 blob，后端的 detail 也被包成了 Blob，得专门解一下
    ElMessage.error(await blobErrorDetail(e, '下载失败'))
  } finally {
    exportDownloadingId.value = null
  }
}

// —— 意见反馈 ——
const feedbackList = ref([])
const feedbackStatus = ref('')
const feedbackKeyword = ref('')
const feedbackRange = ref(null)
const feedbackDetailVisible = ref(false)
const currentFeedback = ref(null)
const feedbackViewer = reactive({ visible: false, url: '', downloadUrl: '', fileName: '' })
const replyContent = ref('')
const replying = ref(false)

async function fetchFeedbackList() {
  const requestId = reviewRequest.start()
  loadError.value = ''
  loading.value = true
  exportLoading.value = false
  try {
    const data = await getFeedbackList(
      reviewParams(feedbackStatus.value, feedbackKeyword.value, feedbackRange.value)
    )
    if (!reviewRequest.isCurrent(requestId)) return
    feedbackList.value = data
  } catch (e) {
    if (reviewRequest.isCurrent(requestId)) loadError.value = '反馈列表加载失败'
  } finally {
    if (reviewRequest.isCurrent(requestId)) {
      loading.value = false
      exportLoading.value = false
      // 红点刷新统一挂在各列表的 finally 里：每个审核操作成功之后本来就都会重拉列表，
      // 这样将来新增操作时漏掉刷新的概率是零（红点里的数字会跟着立刻减下去）。
      // 代价是切 tab 会多发一次请求，可以接受
      badgeStore.refresh()
    }
  }
}

async function viewFeedback(row) {
  try {
    currentFeedback.value = await getFeedbackDetail(row.id)
    replyContent.value = currentFeedback.value.reply_content || ''
    feedbackDetailVisible.value = true
    // 查看后刷新列表（状态可能从 unread 变 read）
    fetchFeedbackList()
  } catch (e) {
    ElMessage.error('加载失败')
  }
}

/** index 用后端给的，不靠数组下标猜；点击进 FileViewer 预览再由组件下载 */
function openFeedbackAttachment(item) {
  if (!currentFeedback.value?.id) return
  const base = `/api/feedback/${currentFeedback.value.id}/attachments/${item.index}`
  feedbackViewer.url = base
  feedbackViewer.downloadUrl = base
  feedbackViewer.fileName = item.name
  feedbackViewer.visible = true
}

async function handleMarkRead(row) {
  try {
    await markFeedbackRead(row.id)
    ElMessage.success('已标记为已读')
    fetchFeedbackList()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '操作失败')
  }
}

async function handleReply() {
  if (!replyContent.value.trim()) return ElMessage.warning('请输入回复内容')
  if (!currentFeedback.value) return
  replying.value = true
  try {
    const updated = await replyFeedback(currentFeedback.value.id, replyContent.value.trim())
    currentFeedback.value = updated
    ElMessage.success('回复已发送')
    fetchFeedbackList()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '回复失败')
  } finally {
    replying.value = false
  }
}

function handleTabChange() {
  if (activeTab.value === 'change') {
    fetchChangeList()
  } else if (activeTab.value === 'leave') {
    fetchLeaveList()
  } else if (activeTab.value === 'evpass') {
    fetchEvPassList()
  } else if (['certificate', 'submission'].includes(activeTab.value)) {
    certificateList.value = []
    fetchCertificateList()
  } else if (activeTab.value === 'signphoto' && userStore.isAdmin) {
    // 带上 isAdmin：通知里的 ?tab=signphoto 谁都可能点进来，班委拉这个列表是 403
    fetchSignList()
  } else if (activeTab.value === 'archive' && userStore.isAdmin) {
    fetchArchiveList()
  } else if (activeTab.value === 'export') {
    fetchExportList()
  } else if (activeTab.value === 'feedback') {
    fetchFeedbackList()
  }
}

// 按当前 tab 拉数据（而不是固定拉修改申请），这样 ?tab=leave 进来才是对的
usePageState('Review', {
  activeTab, changeStatus, changeKeyword,
  changeRange, leaveStatus, leaveKeyword,
  leaveRange, evPassStatus, evPassKeyword,
  evPassRange, documentFilters, signStatus, signKeyword,
  signRange, archiveStatus, archiveKeyword,
  archiveRange, exportStatus, exportKeyword,
  exportRange, feedbackStatus, feedbackKeyword,
  feedbackRange
}, loading)
if (TABS.includes(route.query.tab)) activeTab.value = route.query.tab
watch(() => route.query.tab, (tab) => {
  if (TABS.includes(tab)) activeTab.value = tab
})
onMounted(handleTabChange)
</script>

<style scoped>
/* 已选名单：标签铺开、人多时自动换行，右边挂个总人数 */
.proxy-picked {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}

.proxy-count {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

/* 签字弹窗顶部摘要：谁 / 这一批几个人，以及「对每份都生效」这句提醒。
   原来是弹窗里一行裸文字，和一整屏表单糊在一起，看不出重点 */
.leave-dialog-summary {
  margin-bottom: 14px;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--el-fill-color-lighter);
}

.leave-dialog-line {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 2px 8px;
  font-size: 14px;
}

.leave-dialog-meta {
  font-size: 13px;
  color: var(--el-text-color-regular);
}

.leave-dialog-note {
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}

/* 批次成员名单：两列卡片，姓名在前、学号退成等宽灰字。
   原来是 <br> 拼出来的纯文本，人多时一堵字墙，横着对不齐 */
.batch-member-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 4px 8px;
  max-height: 56vh;
  overflow: auto;
}

.batch-member {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
  padding: 6px 10px;
  border-radius: 8px;
  background: var(--el-fill-color-lighter);
  font-size: 13px;
}

.batch-member-index {
  flex: 0 0 auto;
  min-width: 18px;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  text-align: right;
  color: var(--el-text-color-placeholder);
}

.batch-member-name {
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.batch-member-no {
  flex: 0 0 auto;
  margin-left: auto;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  color: var(--el-text-color-secondary);
}

/* 手机上弹窗只剩一条窄带，两列会把学号挤掉，改一列 */
@media (max-width: 600px) {
  .batch-member-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

/* 代理请假的快捷选择：窄屏也不折行 —— 折行会把「清空」挤到下一行，
   和「快捷」两个字断开，看着像两个东西。放不下就横向滚 */
.proxy-quick {
  display: flex;
  align-items: center;
  flex-wrap: nowrap;
  overflow-x: auto;
  gap: 6px;
  margin-top: 6px;
  padding-bottom: 2px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.proxy-quick > span {
  flex: none;
}

/* 起止时间两个选择器平分剩余宽度，不换行 */
.proxy-time :deep(.el-form-item__content) {
  flex-wrap: nowrap;
}

.proxy-time-picker {
  flex: 1 1 0;
  min-width: 0;
  width: auto !important;
}

.proxy-time-sep {
  flex: none;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

/* 已上传的成品：一行一份，右边能撤掉 */
.cert-result-list {
  margin-bottom: 12px;
  padding: 8px 10px;
  border-radius: 4px;
  background: var(--el-fill-color-light);
}
.cert-result-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 2px 0;
}
.cert-result-name {
  font-size: 13px;
  color: var(--el-text-color-regular);
  word-break: break-all;
}

.export-detail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 8px;
}
.export-detail-head span {
  margin-left: 8px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.export-detail-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  margin-bottom: 12px;
  color: var(--el-text-color-regular);
  font-size: 13px;
}
/* 事由：申请人自己写的一句话，单独一行、给一点底色，别混在「范围/人数」里 */
.export-detail-reason {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
  padding: 8px 12px;
  border-radius: 6px;
  background: var(--el-fill-color-light);
  font-size: 13px;
  line-height: 1.6;
  color: var(--el-text-color-regular);
  overflow-wrap: anywhere;
}
.export-detail-reason-label {
  flex: 0 0 auto;
  color: var(--el-text-color-secondary);
}
.export-detail-sensitive {
  margin-bottom: 12px;
}

@media (max-width: 768px) {
  .tab-toolbar :deep(.el-radio-group) { display: flex; flex-wrap: wrap; row-gap: 6px; }
  /* 窄屏要跟按钮挤进同一行：收一点内边距和字号，高度仍留 34px 好点 */
  .tab-toolbar :deep(.el-radio-button__inner) {
    min-height: 34px;
    padding: 0 9px;
    font-size: 12px;
    display: flex;
    align-items: center;
  }
  :deep(.el-table__fixed-right .cell), :deep(.el-table-fixed-column--right .cell) { padding: 6px; }
  :deep(.el-table .cell > .el-button) { min-height: 30px; margin: 0 5px; }
  :deep(.el-tabs__item) { min-height: 44px; }
}

.page-card {
  /* 水印的定位基准 */
  position: relative;
}

/* 操作列可能同时出现受理/撤回/补正/撤销等很多按钮：允许换行，别把列撑爆 */
:deep(.op-cell .cell) {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 2px 6px;
}

:deep(.op-cell .cell > .el-button) {
  margin-left: 0;
}

:deep(.op-cell .cell > span) {
  flex-basis: 100%;
}

/* tab 标签上的待办红点。手写一个 span 而不用 el-badge：
   el-badge 会多套一层绝对定位的节点，位置不好控（同 App.vue 侧边菜单的做法） */
.tab-badge {
  display: inline-block;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  margin-left: 5px;
  box-sizing: border-box;
  border-radius: 8px;
  background: #f56c6c;
  color: #fff;
  font-size: 11px;
  line-height: 16px;
  text-align: center;
  /* 红点比标签文字矮一点，抬 1px 让它跟文字的中线对齐 */
  vertical-align: 1px;
}

/* 左边是搜索（提交人 / 提交日期），右边是状态筛选；窄屏时换行而不是挤在一起 */
.toolbar-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.tab-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 8px;
}

/* 窄屏的工具栏覆盖必须写在这两条基础规则**之后**：同特异性的媒体查询写在前面，
   会被下面的 display: flex / space-between 覆盖掉，改了等于没改。 */
@media (max-width: 768px) {
  .tab-toolbar {
    align-items: stretch;
    gap: 8px 12px;
    /* 左对齐：按钮和筛选器挨着，而不是被 space-between 扯到两端 */
    justify-content: flex-start;
  }

  /* 请假 tab 比别的 tab 多一个「代理请假」按钮。按钮包在 .toolbar-left 里，
     这一层整行占掉之后按钮只好自己另起一行，孤零零地离筛选器老远。
     窄屏把盒子拆掉（display: contents），搜索 / 按钮 / 筛选器就都成了工具栏的
     直接 flex 项：搜索本来整行，按钮于是自然落到筛选器旁边、同一行。
     选择器多带一层 .tab-toolbar，特异性压过上面的 .toolbar-left { display: flex }。 */
  .tab-toolbar > .toolbar-left { display: contents; }
}

/* 起止时间竖排两行 */
.time-sep {
  font-size: 12px;
  color: var(--el-text-color-disabled);
  line-height: 1.4;
}

.diff-line {
  display: flex;
  align-items: center;
  gap: 8px;
  line-height: 1.9;
  font-size: 13px;
}

.diff-label {
  width: 84px;
  color: var(--el-text-color-secondary);
  flex-shrink: 0;
}

.diff-old {
  color: var(--el-text-color-secondary);
  text-decoration: line-through;
}

.diff-arrow {
  color: var(--el-text-color-disabled);
}

.diff-new {
  color: var(--el-text-color-primary);
  font-weight: 500;
}

/* 待审照片的缩略图：按证件照的竖版比例，别把表格行撑得太高 */
.diff-photo {
  width: 42px;
  height: 56px;
  object-fit: cover;
  border-radius: 4px;
  border: 1px solid var(--el-border-color-lighter);
  vertical-align: middle;
}

/* 缩略图能点开预览：手型光标 + 悬停描边，让人看得出这不是一张死图 */
.diff-photo-click {
  cursor: zoom-in;
  transition: border-color 0.2s;
}

.diff-photo-click:hover {
  border-color: var(--el-color-primary);
}

/* 手机上「原值 → 新值」一条可能折行，改成上下排列不容易串行 */
@media (max-width: 768px) {
  .diff-line {
    display: block;
    line-height: 1.7;
    margin-bottom: 4px;
  }

  .diff-label {
    width: auto;
    margin-right: 6px;
  }

  .diff-arrow {
    display: none;
  }

  .diff-new::before {
    content: '→ ';
    color: var(--el-text-color-disabled);
  }
}

/* 反馈详情弹窗里的样式 */
.detail-header {
  padding-bottom: 12px;
  border-bottom: 1px solid var(--el-border-color-lighter);
  margin-bottom: 16px;
}

.detail-header h4 {
  margin: 0 0 8px 0;
  font-size: 16px;
}

.detail-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.detail-time {
  margin-left: auto;
}

.detail-body {
  line-height: 1.8;
  color: var(--el-text-color-primary);
  white-space: pre-wrap;
  word-break: break-word;
}

/* 弹窗里盖水印的容器：Watermark 是 absolute inset 0，父级得先定位 */
.dialog-wm {
  position: relative;
}

/* 详情内材料入口在窄屏换行，成员与正文仍受同一层水印保护。 */
.detail-material-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 16px; }
.detail-material-actions .el-button + .el-button { margin-left: 0; }

/* 证明详情里「证明正文 / 其他要求」的小标题 */
.detail-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-regular);
  margin-bottom: 6px;
}

/* 证明详情逐条展示，每条右上角一个复制 */
.detail-field {
  margin-bottom: 16px;
}

.detail-field-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 4px;
}

.detail-value {
  line-height: 1.8;
  color: var(--el-text-color-primary);
  white-space: pre-wrap;
  word-break: break-word;
}

.attachment-empty {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.attachment-block {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.attachment-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-regular);
  margin-bottom: 8px;
}

.attachment-item {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
  padding: 4px 0;
}

/* 长文件名要能断行，否则会把大小挤出去、撑破弹窗 */
.attachment-name {
  color: #409eff;
  cursor: pointer;
  word-break: break-all;
}

.attachment-name:hover {
  text-decoration: underline;
}

.attachment-size {
  margin-left: auto;
  flex-shrink: 0;
}

.reply-block {
  margin-top: 20px;
  padding: 16px;
  background: var(--el-color-success-light-9);
  border-radius: 8px;
  border-left: 4px solid #67c23a;
}

.reply-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  color: #67c23a;
  margin-bottom: 8px;
}

.reply-meta {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-bottom: 10px;
}

.reply-content {
  line-height: 1.8;
  white-space: pre-wrap;
  word-break: break-word;
}

.reply-form {
  margin-top: 16px;
}
</style>
