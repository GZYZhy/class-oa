<template>
  <div class="page-card">
    <h3 class="page-title">系统管理</h3>

    <el-tabs v-model="activeTab" @tab-change="handleTabChange">
      <!-- ============ 账号管理 ============ -->
      <el-tab-pane label="账号管理" name="users">
        <el-form :inline="true">
          <el-form-item label="搜索">
            <el-input
              v-model="userKeyword"
              placeholder="姓名或学号"
              clearable
              style="width: 200px"
            />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" @click="openCreateExternal">
              <el-icon><Plus /></el-icon>新建域外账号
            </el-button>
          </el-form-item>
        </el-form>

        <el-table :data="filteredUsers" v-loading="loadingUsers" stripe border style="width: 100%;">
          <el-table-column prop="student_no" label="学号" min-width="130" align="center" />
          <el-table-column prop="name" label="姓名" min-width="130" align="center">
            <template #default="{ row }">
              {{ row.name }}
              <!-- 冻结是能拦住登录的状态，必须一眼看得见，不能只藏在操作按钮的文字里 -->
              <el-tag v-if="row.is_frozen" type="danger" size="small">已冻结</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="类型" min-width="90" align="center">
            <template #default="{ row }">
              <el-tag v-if="row.is_external" type="warning" size="small">域外</el-tag>
              <el-tag v-else type="info" size="small">学生</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="角色" min-width="160" align="center">
            <template #default="{ row }">
              <el-select
                :model-value="row.role"
                size="small"
                style="width: 130px"
                @change="(val) => handleRoleChange(row, val)"
              >
                <el-option
                  v-for="(label, value) in ROLE_LABELS"
                  :key="value"
                  :label="label"
                  :value="value"
                />
              </el-select>
            </template>
          </el-table-column>
          <el-table-column label="密码状态" min-width="150" align="center">
            <template #default="{ row }">
              <el-tag v-if="row.must_change_password" type="warning" size="small">待改密</el-tag>
              <el-tag v-else type="success" size="small">已设置</el-tag>
            </template>
          </el-table-column>
          <!-- 每次登录成功都会刷新，点表头可排序，方便看出谁最近还没登过 -->
          <el-table-column prop="last_login_at" label="最近登录时间" min-width="170" align="center" sortable>
            <template #default="{ row }">
              <span v-if="row.last_login_at">{{ formatDateTime(row.last_login_at) }}</span>
              <span v-else style="color: var(--el-text-color-disabled);">从未登录</span>
            </template>
          </el-table-column>
          <el-table-column prop="last_login_ip" label="最近登录IP" min-width="150" align="center">
            <template #default="{ row }">
              <span v-if="row.last_login_ip" style="font-family: monospace; font-size: 12px;">
                {{ row.last_login_ip }}
              </span>
              <span v-else style="color: var(--el-text-color-disabled);">-</span>
            </template>
          </el-table-column>
          <el-table-column label="身份证号" min-width="100" align="center">
            <template #default="{ row }">
              <!-- 域外账号没有身份证号这一说 -->
              <span v-if="row.is_external" style="color: var(--el-text-color-disabled);">-</span>
              <el-tag v-else-if="row.has_id_card" type="info" size="small">已录入</el-tag>
              <el-tag v-else type="danger" size="small">缺失</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" :width="compactOps ? 175 : 265" align="center">
            <template #default="{ row }">
              <!-- 5 个按钮在手机上排不下，平板竖屏（810/820/834）同样摆不开：
                   两者都只直显 MOBILE_PRIMARY，其余收进「更多」下拉 -->
              <template v-if="compactOps">
                <el-button link type="primary" size="small" @click="primaryAction(row).run()">
                  {{ MOBILE_PRIMARY }}
                </el-button>
                <el-dropdown trigger="click" @command="(action) => action.run()">
                  <el-button link type="primary" size="small">
                    更多<el-icon><ArrowDown /></el-icon>
                  </el-button>
                  <template #dropdown>
                    <el-dropdown-menu>
                      <!-- command 绑的是 action 对象本身，不是下标：过滤之后
                           下标和原数组对不上，会点「日志」执行「删除」 -->
                      <el-dropdown-item
                        v-for="action in restActions(row)"
                        :key="action.label"
                        :command="action"
                      >
                        {{ action.label }}
                      </el-dropdown-item>
                    </el-dropdown-menu>
                  </template>
                </el-dropdown>
              </template>
              <template v-else>
                <el-button
                  v-for="action in rowActions(row)"
                  :key="action.label"
                  link
                  :type="action.type"
                  size="small"
                  @click="action.run()"
                >
                  {{ action.label }}
                </el-button>
              </template>
            </template>
          </el-table-column>
        </el-table>
        <div class="tip">
          共 {{ filteredUsers.length }} 个账号。域外账号不出现在学生名单、点名和各类统计里。
        </div>
      </el-tab-pane>

      <!-- ============ 操作日志 ============ -->
      <el-tab-pane label="操作日志" name="logs">
        <el-form :inline="true">
          <el-form-item label="操作人">
            <el-input v-model="logFilter.operator" placeholder="姓名或学号" clearable style="width: 160px" />
          </el-form-item>
          <el-form-item label="动作">
            <el-input v-model="logFilter.action" placeholder="如：发布通知" clearable style="width: 160px" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" @click="handleLogSearch">查询</el-button>
            <el-button @click="handleLogReset">重置</el-button>
            <el-button type="danger" plain :loading="clearingLogs" @click="handleClearLogs">
              清空日志
            </el-button>
          </el-form-item>
        </el-form>

        <el-table :data="logs" v-loading="loadingLogs" stripe border style="width: 100%;">
          <el-table-column label="时间" width="160" align="center">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="操作人" width="140" align="center">
            <template #default="{ row }">
              {{ row.operator_name || '-' }}
              <div style="font-size: 12px; color: var(--el-text-color-secondary);">{{ row.operator_no }}</div>
            </template>
          </el-table-column>
          <el-table-column prop="action" label="动作" width="130" align="center" />
          <el-table-column prop="ip" label="操作IP" width="140" align="center">
            <template #default="{ row }">
              <span v-if="row.ip" style="font-family: monospace; font-size: 12px;">{{ row.ip }}</span>
              <span v-else style="color: var(--el-text-color-disabled);">-</span>
            </template>
          </el-table-column>
          <el-table-column prop="target" label="对象" min-width="180" show-overflow-tooltip align="left" />
          <el-table-column prop="detail" label="详情" min-width="240" show-overflow-tooltip align="left" />
        </el-table>

        <div class="pagination-wrap">
          <el-pagination
            v-model:current-page="logPage"
            v-model:page-size="logPageSize"
            :page-sizes="[20, 50, 100, 200]"
            :total="logTotal"
            layout="total, sizes, prev, pager, next"
            background
            @size-change="fetchLogs"
            @current-change="fetchLogs"
          />
        </div>
      </el-tab-pane>

      <!-- ============ 文件访问日志 ============ -->
      <el-tab-pane label="文件访问日志" name="file-access">
        <el-form :inline="true">
          <el-form-item label="访问人">
            <el-input v-model="fileAccessFilter.user" placeholder="姓名或学号" clearable style="width: 160px" />
          </el-form-item>
          <el-form-item label="文件">
            <el-input v-model="fileAccessFilter.file" placeholder="按标题搜索" clearable style="width: 180px" />
          </el-form-item>
          <el-form-item label="动作">
            <el-select v-model="fileAccessFilter.action" placeholder="全部" clearable style="width: 120px">
              <el-option label="查看" value="view" />
              <el-option label="下载" value="download" />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-button type="primary" @click="handleFileAccessSearch">查询</el-button>
            <el-button @click="handleFileAccessReset">重置</el-button>
          </el-form-item>
        </el-form>

        <!-- 水印提取工具 -->
        <div class="watermark-extract-box">
          <span class="extract-label">水印溯源：</span>
          <input
            ref="watermarkFileInput"
            type="file"
            accept=".pdf,application/pdf"
            class="extract-file-input"
            @change="handleWatermarkExtract"
          />
          <!-- 要溯源的 PDF 可能几十 MB，慢网络下传好几分钟：
               没有进度的话，管理员只会以为点了没反应，然后重复上传 -->
          <span v-if="extractingWatermark" class="extract-progress">
            <el-icon class="is-loading"><Loading /></el-icon>
            正在上传 {{ extractLabel }}
          </span>
          <div v-if="watermarkResult" class="extract-result" :class="watermarkResult.found ? 'found' : 'not-found'">
            <template v-if="watermarkResult.found">
              <!-- 签名没过就不往下看了：令牌可能是抄来的、改过号的，或者来自别的实例。
                   这时候还显示「谁于何时下载」等于在冤枉人，所以这一支排在最前面 -->
              <template v-if="watermarkResult.verify_error">
                <el-icon style="color: var(--el-color-danger)"><Warning /></el-icon>
                <strong>水印不可信：{{ watermarkResult.verify_error }}</strong>
                <div class="extract-hint">{{ watermarkResult.message }}</div>
              </template>

              <!-- 导出文件也写下发行了，所以这里和请假审批表同一套：核上了就写
                   「谁、何时、从哪个 IP 取的」，核不上只说清核不上（老文件、
                   或别的实例签发的），别让管理员以为日志丢了 -->
              <template v-else-if="watermarkResult.source_type === 'export'">
                <el-icon><CircleCheck /></el-icon>
                检测到水印：导出文件「{{ watermarkResult.file_title }}」
                <el-tag size="small" type="primary">{{ exportTypeText(watermarkResult.export_type) }}</el-tag>
                <el-tag size="small" type="info">{{ exportStatusText(watermarkResult.export_status) }}</el-tag>
                <div class="extract-hint">
                  申请人 <strong>{{ watermarkResult.user_name || watermarkResult.user_no }}</strong>
                  于 <strong>{{ formatDateTime(watermarkResult.accessed_at) }}</strong> 生成
                  <template v-if="watermarkResult.export_reviewer">
                    （{{ watermarkResult.export_reviewer }} 审核通过）
                  </template>
                  <template v-if="watermarkResult.export_scope">
                    ，导出范围：{{ watermarkResult.export_scope }}
                  </template>
                </div>
                <!-- 申请人和下载人本就可能是两个人：本人自己下、管理员也能代下。
                     核上日志才有「谁下载走的」，核不上直说核不上 -->
                <div v-if="watermarkResult.log_matched" class="extract-hint">
                  由 <strong>{{ watermarkResult.user_name || watermarkResult.user_no }}</strong>
                  于 <strong>{{ formatDateTime(watermarkResult.accessed_at) }}</strong> 下载
                  <span v-if="watermarkResult.ip" class="extract-ip">IP {{ watermarkResult.ip }}</span>
                </div>
                <div v-else class="extract-hint">
                  没有对应的下载记录：这份可能是改版前生成的，或已过 180 天保留期
                </div>
              </template>

              <!-- 请假审批表：和证明材料一样写下发行（单份一条、整批打包一条）。
                   核上了就是「谁、何时、从哪个 IP 取的」，动作按日志里的 view/download 说；
                   核不上照后端说明说清楚，别让管理员以为日志丢了 -->
              <template v-else-if="watermarkResult.source_type === 'leave'">
                <el-icon><CircleCheck /></el-icon>
                检测到水印：请假审批表「{{ watermarkResult.file_title }}」
                <div class="extract-hint">
                  <strong>{{ watermarkResult.user_name || watermarkResult.user_no }}</strong>
                  于 <strong>{{ formatDateTime(watermarkResult.accessed_at) }}</strong>
                  <el-tag v-if="watermarkResult.log_matched"
                          :type="watermarkResult.action === 'download' ? 'danger' : 'primary'"
                          size="small">
                    {{ watermarkResult.action === 'download' ? '下载' : '在线查看' }}
                  </el-tag>
                  <template v-else>下载</template>
                  <span v-if="watermarkResult.ip" class="extract-ip">IP {{ watermarkResult.ip }}</span>
                </div>
                <div v-if="!watermarkResult.log_matched" class="extract-hint">
                  {{ watermarkResult.message }}
                </div>
              </template>

              <!-- 电动车的申请表与承诺书和请假表一个待遇：不写访问日志，
                   时间戳也是**真的下载时间**。source_type 是 "evpass"，
                   到底是哪一份看 file_title（后端已经写成「某某的电动车通行证申请表（日期）」）。
                   同样不在界面上解释「为什么不写日志」—— 只显示谁于何时下载 -->
              <template v-else-if="watermarkResult.source_type === 'evpass'">
                <el-icon><CircleCheck /></el-icon>
                检测到水印：{{ watermarkResult.file_title }}
                <div class="extract-hint">
                  <strong>{{ watermarkResult.user_name || watermarkResult.user_no }}</strong>
                  于 <strong>{{ formatDateTime(watermarkResult.accessed_at) }}</strong> 下载
                </div>
              </template>

              <!-- 选票和计票报告同一套展示：3.0.12 起这两份也写文件访问日志了，
                   核对到就有动作和 IP；更早导出/下载的那批没有记录，只能凭水印说清
                   「谁、何时」取走的，硬说「不写日志」已经不对了 -->
              <template v-else-if="['poll', 'poll_tally'].includes(watermarkResult.source_type)">
                <el-icon><CircleCheck /></el-icon>
                检测到水印：{{ watermarkResult.file_title }}
                <div class="extract-hint">
                  导出人 <strong>{{ watermarkResult.user_name || watermarkResult.user_no }}</strong>
                  于 <strong>{{ formatDateTime(watermarkResult.accessed_at) }}</strong>
                  <template v-if="watermarkResult.log_matched">
                    <el-tag :type="watermarkResult.action === 'download' ? 'danger' : 'primary'" size="small">
                      {{ watermarkResult.action === 'download' ? '下载' : '在线查看' }}
                    </el-tag>
                    <span v-if="watermarkResult.ip" class="extract-ip">IP {{ watermarkResult.ip }}</span>
                  </template>
                  <template v-else>导出</template>
                </div>
                <!-- 核对到没核对到，后端各有一句话（写没写历史记录要看版本），别在前端重写 -->
                <div class="extract-hint">{{ watermarkResult.message }}</div>
              </template>

              <template v-else>
                <el-icon><CircleCheck /></el-icon>
                检测到水印：
                <strong>{{ watermarkResult.user_name || watermarkResult.user_no }}</strong>
                于 <strong>{{ formatDateTime(watermarkResult.accessed_at) }}</strong>
                <!-- 动作从日志里核对，不能写死「下载」：一律打水印之后，
                     学生在线查看拿到的副本也带水印，一份流出的 PDF 未必是下载的 -->
                <template v-if="watermarkResult.log_matched">
                  <el-tag :type="watermarkResult.action === 'download' ? 'danger' : 'primary'" size="small">
                    {{ watermarkResult.action === 'download' ? '下载' : '在线查看' }}
                  </el-tag>
                </template>
                <template v-else>
                  <el-tag type="info" size="small">动作未知</el-tag>
                </template>
                <!-- 文件已从「文件公开」里删掉：公告表查不到那一行、日志也一并清了。
                     令牌里的「谁、何时」还说得清，标题没处取，编号此刻也指不回任何
                     东西 —— 一句话说完，别铺开解释 -->
                <template v-if="watermarkResult.file_deleted">
                  该文件已被删除
                </template>
                <template v-else>
                  「{{ watermarkResult.file_title || '文件#' + watermarkResult.file_id }}」
                  <span v-if="watermarkResult.ip" class="extract-ip">IP {{ watermarkResult.ip }}</span>
                  <!-- 核不到就直说核不到，别让人以为是「查无此人」。材料类现在也写
                       下发记录了：核上了说明这份水印确是本实例签发；核不上要么过了
                       180 天保留期，要么根本不是本系统出的（伪造 / 别的实例） -->
                  <div v-if="!watermarkResult.log_matched" class="extract-hint">
                    <template
                      v-if="MATERIAL_LOG_SOURCES.includes(watermarkResult.source_type)
                        || NO_LOG_SOURCES.includes(watermarkResult.source_type)"
                    >
                      {{ watermarkResult.message }}
                    </template>
                    <template v-else>
                      日志查找失败，可能已过 180 天保留期
                    </template>
                  </div>
                </template>
              </template>

              <!-- 一组以上就全列出来：只报第一条等于把「这文件被拼过」这件事藏了 -->
              <div
                v-if="watermarkResult.candidates && watermarkResult.candidates.length > 1"
                class="extract-hint"
              >
                文件里检出 {{ watermarkResult.candidates.length }} 组水印：
                <div
                  v-for="(item, index) in watermarkResult.candidates"
                  :key="index"
                  :style="{ marginTop: '2px' }"
                >
                  {{ index + 1 }}. {{ item.user_no || '未知账号' }}
                  <el-tag
                    v-if="item.verify_error"
                    type="danger"
                    size="small"
                  >{{ item.verify_error }}</el-tag>
                  <el-tag v-else type="success" size="small">验签通过</el-tag>
                </div>
              </div>
            </template>
            <template v-else>
              <el-icon><Warning /></el-icon>
              {{ watermarkResult.message || '未检测到水印' }}
            </template>
          </div>
        </div>

        <!-- 材料校验：纸上那串码就是这份材料在库里的位置。纸是死的、没有 PDF
             原件可重算，只能反过来查 —— 输码把这条记录应有的样子调出来，拿手里的
             纸逐项对。和水印溯源是两件事，各占一块。

             名字叫「材料」而不是「选票」：现在只有选票和计票报告印码，以后凡是
             印了校验码的纸都走这一块。所以这里的名称、按钮文案一律读后端给的
             label，别在前端按 kind 写死 —— 加一种新材料时前端不用改分支 -->
        <div class="watermark-extract-box">
          <span class="extract-label">材料校验：</span>
          <el-input
            v-model="checkCode"
            placeholder="输材料上的校验码，如 ABCD-EFGH-JKMN"
            clearable
            style="width: 300px; margin-right: 12px;"
            @keyup.enter="handleCodeLookup"
            @input="checkLookupResult = null"
          />
          <el-button type="primary" :loading="lookingUpCode" @click="handleCodeLookup">校验</el-button>
          <div
            v-if="checkLookupResult"
            class="extract-result"
            :class="checkLookupResult.found ? 'found' : 'not-found'"
          >
            <template v-if="checkLookupResult.found">
              <el-icon><CircleCheck /></el-icon>
              {{ checkLookupResult.data.label || '材料' }}：
              「{{ checkLookupResult.data.title }}」
              <div v-if="checkLookupResult.data.kind === 'ballot'" class="extract-hint">
                第 <strong>{{ checkLookupResult.data.index }}</strong> 张，共
                <strong>{{ checkLookupResult.data.total }}</strong> 张；
                <template v-if="checkLookupResult.data.anonymous">
                  不记名投票，码只指回票面，不显示投票人
                </template>
                <template v-else-if="checkLookupResult.data.owner">
                  投票人 <strong>{{ checkLookupResult.data.owner.name }}</strong>
                  <template v-if="checkLookupResult.data.owner.no">（{{ checkLookupResult.data.owner.no }}）</template>
                </template>
                ；提交于 {{ formatDateTime(checkLookupResult.data.submitted_at) }}，
                {{ checkLookupResult.data.valid ? '计为有效票' : '计为无效票' }}
              </div>
              <div v-else class="extract-hint">
                生成于 {{ formatDateTime(checkLookupResult.data.generated_at) }}
                <template v-if="checkLookupResult.data.generated_by">
                  ，由 {{ checkLookupResult.data.generated_by }} 签署
                </template>
              </div>
              <div class="extract-hint">
                <el-button size="small" type="primary" plain @click="handleCodeLookupPdf">
                  查看应有{{ checkLookupResult.data.pdf_label || '原件' }}
                </el-button>
              </div>
            </template>
            <template v-else>
              <el-icon><Warning /></el-icon>
              {{ checkLookupResult.message }}
            </template>
          </div>
        </div>

        <el-table :data="fileAccessLogs" v-loading="loadingFileAccess" stripe border style="width: 100%;">
          <el-table-column label="时间" width="160" align="center">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="访问人" width="140" align="center">
            <template #default="{ row }">
              {{ row.user_name || '-' }}
              <div style="font-size: 12px; color: var(--el-text-color-secondary);">{{ row.user_no }}</div>
            </template>
          </el-table-column>
          <el-table-column label="动作" width="90" align="center">
            <template #default="{ row }">
              <el-tag v-if="row.action === 'download'" type="danger" size="small">下载</el-tag>
              <el-tag v-else-if="row.action === 'view'" type="primary" size="small">查看</el-tag>
              <span v-else style="color: var(--el-text-color-disabled);">-</span>
            </template>
          </el-table-column>
          <el-table-column prop="file_title" label="文件" min-width="200" show-overflow-tooltip align="left" />
          <el-table-column prop="ip" label="IP" width="140" align="center">
            <template #default="{ row }">
              <span v-if="row.ip" style="font-family: monospace; font-size: 12px;">{{ row.ip }}</span>
              <span v-else style="color: var(--el-text-color-disabled);">-</span>
            </template>
          </el-table-column>
        </el-table>

        <div class="pagination-wrap">
          <el-pagination
            v-model:current-page="fileAccessPage"
            v-model:page-size="fileAccessPageSize"
            :page-sizes="[20, 50, 100, 200]"
            :total="fileAccessTotal"
            layout="total, sizes, prev, pager, next"
            background
            @size-change="fetchFileAccessLogs"
            @current-change="fetchFileAccessLogs"
          />
        </div>
      </el-tab-pane>

      <!-- ============ IP 封禁 ============ -->
      <el-tab-pane label="IP 封禁" name="bans">
        <!-- 令牌限流：**不是封禁**，60 秒窗口过窗自动恢复，这里只做实时查看。
             策略那两个数在「运维 → 登录安全」里改，和封禁的策略分开放 -->
        <div class="rate-block">
          <div class="rate-title">
            <span>令牌限流（实时）</span>
            <!-- 和投票实时详情同一个圆圈：数字是距下一轮自动刷新的秒数，点一下立刻刷 -->
            <button
              v-if="rateLeft > 0"
              type="button"
              class="rate-timer"
              :title="`${rateLeft} 秒后自动刷新，点击立即刷新`"
              @click="refreshRateNow"
            >
              <svg class="rate-timer-ring" viewBox="0 0 24 24" aria-hidden="true">
                <circle class="rate-timer-track" cx="12" cy="12" :r="RATE_R" />
                <circle
                  :class="['rate-timer-bar', { 'rate-timer-bar--jump': rateRingJump }]"
                  cx="12"
                  cy="12"
                  :r="RATE_R"
                  :stroke-dasharray="RATE_C"
                  :stroke-dashoffset="rateRingOffset"
                />
              </svg>
              <span class="rate-timer-num">{{ rateLeft }}</span>
            </button>
          </div>
          <p class="extract-hint" style="margin-bottom: 8px;">
            每把令牌每分钟 {{ rateLimits.token_limit || '不限' }} 次，同一 IP 合计每分钟
            {{ rateLimits.ip_limit || '不限' }} 次；窗口 {{ rateLimits.window_seconds || 60 }} 秒，
            过窗自动恢复。
          </p>
          <div class="rate-grid">
            <div>
              <div class="extract-label">按令牌</div>
              <el-table :data="rateLimits.tokens || []" size="small" border style="width: 100%;">
                <el-table-column label="令牌" min-width="140">
                  <template #default="{ row }">
                    <span>{{ row.token_name || '（已吊销）' }}</span>
                    <span class="rate-dim">#{{ row.key }}</span>
                  </template>
                </el-table-column>
                <el-table-column label="所属人" width="140">
                  <template #default="{ row }">
                    <span v-if="row.user_name">{{ row.user_name }}</span>
                    <span v-else class="rate-dim">—</span>
                    <div v-if="row.user_no" class="rate-dim">{{ row.user_no }}</div>
                  </template>
                </el-table-column>
                <el-table-column label="权限" width="90" align="center">
                  <template #default="{ row }">
                    <el-tag v-if="row.scope" size="small" :type="scopeTagOf(row.scope).type">
                      {{ scopeTagOf(row.scope).text }}
                    </el-tag>
                    <span v-else class="rate-dim">—</span>
                  </template>
                </el-table-column>
                <el-table-column label="占用" width="110" align="center">
                  <template #default="{ row }">{{ row.count }} / {{ row.limit }}</template>
                </el-table-column>
                <el-table-column label="恢复" width="80" align="center">
                  <template #default="{ row }">{{ row.reset_in }}s</template>
                </el-table-column>
              </el-table>
            </div>
            <div>
              <div class="extract-label">按来源 IP</div>
              <el-table :data="rateLimits.ips || []" size="small" border style="width: 100%;">
                <el-table-column prop="key" label="IP" min-width="120" align="center" />
                <el-table-column label="占用" align="center">
                  <template #default="{ row }">{{ row.count }} / {{ row.limit }}</template>
                </el-table-column>
                <el-table-column label="恢复" width="80" align="center">
                  <template #default="{ row }">{{ row.reset_in }}s</template>
                </el-table-column>
              </el-table>
            </div>
          </div>
          <div style="margin-top: 8px;">
            <el-button size="small" @click="handleResetRateLimits">清零计数</el-button>
            <!-- 不再单放「刷新」按钮：标题右边那个圆圈就是刷新入口（点它立即拉一次
                 并把倒计时重置回满格）。两个入口做的事差一点，反而让人以为有区别 -->
            <span class="rate-dim">点标题旁的圆圈可立即刷新</span>
          </div>
        </div>

        <!-- 手机上和账号管理那边的做法一致：竖排、每个控件占满一行 -->
        <el-form :inline="!isMobile" :label-width="isMobile ? 'auto' : undefined">
          <el-form-item label="目标">
            <el-input
              v-model="banForm.target"
              placeholder="IP 或网段，如 203.0.113.9 或 203.0.113.0/24"
              clearable
              :style="isMobile ? 'width: 100%' : 'width: 260px'"
            />
          </el-form-item>
          <el-form-item label="时长">
            <el-select v-model="banForm.minutes" :style="isMobile ? 'width: 100%' : 'width: 130px'">
              <el-option
                v-for="opt in BAN_DURATIONS"
                :key="String(opt.value)"
                :label="opt.label"
                :value="opt.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="原因">
            <el-input
              v-model="banForm.reason"
              placeholder="可留空，如：恶意爆破登录"
              clearable
              maxlength="200"
              :style="isMobile ? 'width: 100%' : 'width: 200px'"
            />
          </el-form-item>
          <el-form-item>
            <el-button type="danger" :loading="creatingBan" @click="handleCreateBan">
              <el-icon><Lock /></el-icon>封禁
            </el-button>
            <el-button @click="fetchIpBans">刷新</el-button>
          </el-form-item>
        </el-form>

        <div class="tip ban-self-tip">
          你当前的 IP：<span class="mono">{{ selfIp || '未知' }}</span>
          （不能封禁自己所在的 IP 或网段）。
        </div>

        <el-table :data="ipBans" v-loading="loadingBans" stripe border style="width: 100%;">
          <el-table-column label="目标" width="190" align="center">
            <template #default="{ row }">
              <span class="mono">{{ row.target }}</span>
            </template>
          </el-table-column>
          <el-table-column label="来源" width="90" align="center">
            <template #default="{ row }">
              <!-- 自动 = 登录失败攒够阈值触发的；手动 = 管理员封的（含被管理员延长过的） -->
              <el-tag v-if="row.is_manual" type="danger" size="small">手动</el-tag>
              <el-tag v-else type="warning" size="small">自动</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="reason" label="原因" min-width="180" show-overflow-tooltip align="left">
            <template #default="{ row }">
              <span v-if="row.reason">{{ row.reason }}</span>
              <span v-else style="color: var(--el-text-color-disabled);">-</span>
            </template>
          </el-table-column>
          <el-table-column label="封禁时间" width="160" align="center">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="解封时间" width="160" align="center">
            <template #default="{ row }">
              <span v-if="!row.expires_at" style="color: #f56c6c; font-weight: 600;">永久</span>
              <span v-else>{{ formatDateTime(row.expires_at) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作人" width="140" align="center">
            <template #default="{ row }">
              <template v-if="row.operator_no">
                {{ row.operator_name || '-' }}
                <div style="font-size: 12px; color: var(--el-text-color-secondary);">{{ row.operator_no }}</div>
              </template>
              <span v-else style="color: var(--el-text-color-secondary);">系统（自动）</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="90" align="center">
            <template #default="{ row }">
              <el-button link type="primary" size="small" @click="handleUnban(row)">解封</el-button>
            </template>
          </el-table-column>
        </el-table>

        <el-empty v-if="!loadingBans && !ipBans.length" description="当前没有封禁中的 IP" :image-size="60" />

        <div class="pagination-wrap">
          <el-pagination
            v-model:current-page="banPage"
            v-model:page-size="banPageSize"
            :page-sizes="[20, 50, 100, 200]"
            :total="banTotal"
            layout="total, sizes, prev, pager, next"
            background
            @size-change="fetchIpBans"
            @current-change="fetchIpBans"
          />
        </div>

        <div class="tip">
          列表只显示生效中的封禁，过期的会自动消失。操作人标着「系统（自动）」的，
          是登录失败次数过多触发的。
        </div>
      </el-tab-pane>

      <!-- ============ 资料下载管理 ============ -->
      <el-tab-pane label="资料下载管理" name="resources">
        <div class="resource-toolbar">
          <el-button type="primary" :loading="uploading" @click="handleUploadClick">
            <el-icon v-if="!uploading"><Upload /></el-icon>
            <!-- 资料里有几十 MB 的压缩包，慢网络下把百分比显示出来 -->
            上传新资料{{ uploading && uploadProgress ? ` ${uploadProgress}%` : '' }}
          </el-button>
          <input
            ref="fileInputRef"
            type="file"
            style="display: none"
            @change="handleFileSelected"
          />
          <span class="tip">管理「资料下载」的条目；箭头调整分类顺序。</span>
        </div>

        <div v-for="(group, gi) in resourceGroups" :key="group.category" class="resource-group">
          <div class="resource-group-title">
            <el-icon><FolderOpened /></el-icon>
            {{ group.category }}
            <span class="group-count">{{ group.items.length }} 份</span>
            <!-- 分类之间的顺序：一个分类整体上移/下移，不动分类里的资料 -->
            <span class="category-order">
              <el-button size="small" :disabled="gi === 0" @click="moveResourceCategory(gi, -1)">
                <el-icon><Top /></el-icon>
              </el-button>
              <el-button
                size="small"
                :disabled="gi === resourceGroups.length - 1"
                @click="moveResourceCategory(gi, 1)"
              >
                <el-icon><Bottom /></el-icon>
              </el-button>
            </span>
          </div>

          <el-table :data="group.items" v-loading="loadingResources" stripe border style="width: 100%;">
            <el-table-column label="序号" width="60" align="center">
              <template #default="{ $index }">{{ $index + 1 }}</template>
            </el-table-column>
            <el-table-column prop="name" label="名称" min-width="200" show-overflow-tooltip align="left" />
            <el-table-column prop="original_name" label="原始文件名" min-width="180" show-overflow-tooltip align="left">
              <template #default="{ row }">
                <span style="font-family: monospace; font-size: 12px;">{{ row.original_name || row.file_name }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="download_count" label="下载次数" width="100" align="center" />
            <el-table-column label="排序" width="140" align="center">
              <template #default="{ row, $index }">
                <el-button size="small" :disabled="$index === 0" @click="moveResource(row, -1)">
                  <el-icon><Top /></el-icon>
                </el-button>
                <el-button size="small" :disabled="$index === group.items.length - 1" @click="moveResource(row, 1)">
                  <el-icon><Bottom /></el-icon>
                </el-button>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="180" align="center">
              <template #default="{ row }">
                <el-button size="small" @click="handleEditResource(row)">编辑</el-button>
                <el-button size="small" type="danger" plain @click="handleDeleteResource(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>

        <!-- 分享外链：创建入口在「资料下载」页，这里只看和吊销 -->
        <div class="resource-group resource-share-block">
          <div class="resource-group-title">
            <el-icon><Link /></el-icon>
            分享外链
            <span class="group-count">{{ resourceShares.length }} 条</span>
            <span class="category-order">
              <el-button size="small" @click="fetchResourceShares">
                <el-icon><Refresh /></el-icon>
              </el-button>
            </span>
          </div>

          <el-table
            v-loading="loadingResourceShares"
            :data="resourceShares"
            stripe
            border
            style="width: 100%;"
            empty-text="还没有人分享过资料"
          >
            <el-table-column prop="resource_name" label="资料" min-width="160" show-overflow-tooltip align="left" />
            <el-table-column label="创建人" width="150" align="center">
              <template #default="{ row }">
                {{ row.created_by_name || row.created_by_no }}
              </template>
            </el-table-column>
            <el-table-column label="创建时间" width="150" align="center">
              <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
            </el-table-column>
            <el-table-column label="有效期" width="150" align="center">
              <template #default="{ row }">
                {{ row.expires_at ? formatDateTime(row.expires_at) : '永久' }}
              </template>
            </el-table-column>
            <el-table-column label="状态" width="90" align="center">
              <template #default="{ row }">
                <el-tag :type="shareStatusType(row.status)" size="small" effect="plain">
                  {{ row.status_label }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="download_count" label="下载次数" width="90" align="center" />
            <el-table-column label="最近下载" width="150" align="center">
              <template #default="{ row }">
                {{ row.last_download_at ? formatDateTime(row.last_download_at) : '—' }}
              </template>
            </el-table-column>
            <el-table-column label="操作" width="110" align="center">
              <template #default="{ row }">
                <el-button
                  size="small"
                  type="danger"
                  plain
                  :disabled="row.status !== 'valid'"
                  @click="handleRevokeResourceShare(row)"
                >
                  吊销
                </el-button>
              </template>
            </el-table-column>
          </el-table>

          <div class="tip">
            「有效期」到点后链接自动失效；吊销则立即失效。
            下载次数只统计经此链接的下载，最近下载时间是最后一次。
          </div>
        </div>
      </el-tab-pane>

      <!-- ============ 生日关怀 ============ -->
      <el-tab-pane label="生日关怀" name="birthday">
        <div v-loading="loadingBirthday" class="birthday-form">
          <!-- 1. 首页条幅 -->
          <div class="birthday-block">
            <div class="birthday-block-head">
              <el-switch v-model="birthdayForm.banner_enabled" />
              <span class="birthday-block-title">首页显示生日条幅</span>
            </div>
            <div class="birthday-block-body">
              <el-switch
                v-model="birthdayForm.banner_show_names"
                :disabled="!birthdayForm.banner_enabled"
              />
              <span>显示寿星姓名</span>
              <span class="tip birthday-inline-tip">
                关掉只显示「今天有 N 位同志生日啦」。匿名访客无论开关如何都只看得到人数。
              </span>
            </div>
          </div>

          <!-- 2. 给寿星本人推祝福 -->
          <div class="birthday-block">
            <div class="birthday-block-head">
              <el-switch v-model="birthdayForm.greet_enabled" />
              <span class="birthday-block-title">给寿星本人推送祝福语</span>
            </div>
            <div class="birthday-block-body column">
              <el-input
                v-model="birthdayForm.greet_template"
                type="textarea"
                :rows="3"
                :disabled="!birthdayForm.greet_enabled"
                :placeholder="birthdayDefaults.template"
              />
              <div class="tip birthday-inline-tip" v-pre>
                可用占位符：{{name}}（姓名）、{{age}}（今天要过的岁数）、{{class}}（班级）。
                留空则用灰字里那份默认文案。本站没有站内收件箱，寿星自己没开启任何通知渠道时收不到。
              </div>
            </div>
          </div>

          <!-- 3. 生日当天连带通知指定账号 -->
          <div class="birthday-block">
            <div class="birthday-block-head">
              <el-switch v-model="birthdayForm.notify_enabled" />
              <span class="birthday-block-title">生日当天通知指定账号</span>
            </div>
            <div class="birthday-block-body column">
              <el-select
                v-model="birthdayForm.notify_student_nos"
                multiple
                filterable
                clearable
                :disabled="!birthdayForm.notify_enabled"
                placeholder="选择要通知的账号"
                class="birthday-select"
              >
                <el-option
                  v-for="u in users"
                  :key="u.student_no"
                  :label="u.name + '（' + u.student_no + '）'"
                  :value="u.student_no"
                />
              </el-select>
              <div class="tip birthday-inline-tip">
                通知内容含几人生日、几岁生日、是谁。每天 08:00 后由服务端自动发送，
                未勾选任何账号时不会发出。测试只发给你自己，不会打扰上面这些人。
              </div>
            </div>
          </div>

          <div class="birthday-actions">
            <el-button type="primary" :loading="savingBirthday" @click="handleSaveBirthday">
              保存
            </el-button>
            <el-button :loading="testingBirthday" @click="handleTestBirthday">发送测试</el-button>
          </div>
          <!-- 运行状态：定时任务在不在跑、上次跑出什么结果、下次什么时候跑 -->
          <div v-if="birthdayLoaded" class="birthday-status">{{ birthdayStatusText }}</div>
        </div>
      </el-tab-pane>

      <!-- ============ 关于班级 ============ -->
      <el-tab-pane label="关于班级" name="about">
        <div v-loading="loadingAbout" class="about-admin-body">
          <section class="about-admin-block">
            <div class="about-admin-head">
              <span class="about-admin-title">班级简介</span>
              <el-switch v-model="aboutForm.intro_enabled" />
            </div>
            <p class="tip">
              开启后，「关于班级」页会在概况和任职表之间多出一张卡片。内容支持 Markdown；
              开关开着但一个字没写时，那一页不显示这张卡片。
            </p>
            <el-input
              v-model="aboutForm.intro_markdown"
              type="textarea"
              :rows="8"
              resize="vertical"
              maxlength="5000"
              show-word-limit
              :disabled="!aboutForm.intro_enabled"
              placeholder="支持 Markdown：标题、列表、加粗、链接、表格…"
            />
          </section>

          <section class="about-admin-block">
            <div class="about-admin-head">
              <span class="about-admin-title">任职表</span>
              <el-switch v-model="aboutForm.roster_enabled" />
            </div>
            <p class="tip">
              控制「关于班级」页是否显示「班委成员」这张表；下面的箭头调整的是显示顺序，
              不改学生信息里的任何数据。
            </p>
            <el-table :data="aboutMembers" size="small" border style="width: 100%;">
              <el-table-column label="序号" width="70" align="center">
                <template #default="{ $index }">{{ $index + 1 }}</template>
              </el-table-column>
              <el-table-column prop="name" label="姓名" min-width="110" align="center" />
              <el-table-column prop="position" label="职务" min-width="140" align="center" />
              <el-table-column label="排序" width="140" align="center">
                <template #default="{ $index }">
                  <el-button
                    size="small"
                    :disabled="$index === 0"
                    @click="moveAboutMember($index, -1)"
                  >
                    <el-icon><Top /></el-icon>
                  </el-button>
                  <el-button
                    size="small"
                    :disabled="$index === aboutMembers.length - 1"
                    @click="moveAboutMember($index, 1)"
                  >
                    <el-icon><Bottom /></el-icon>
                  </el-button>
                </template>
              </el-table-column>
            </el-table>
          </section>

          <div class="about-admin-actions">
            <el-button type="primary" :loading="savingAbout" @click="handleSaveAbout">
              保存
            </el-button>
          </div>
        </div>
      </el-tab-pane>

      <!-- ============ 天气 ============ -->
      <el-tab-pane label="天气" name="weather">
        <div v-loading="loadingWeatherBanner" class="about-admin-body">
          <section class="about-admin-block">
            <div class="about-admin-head">
              <span class="about-admin-title">天气卡地点</span>
            </div>
            <p class="tip">
              显示名称和经纬度决定首页天气卡的位置。经纬度都留空时，天气卡显示「未配置」；
              只填一个保存不了，两个要一起填。
            </p>
            <el-form label-width="96px" class="weather-place-form">
              <el-form-item label="显示名称">
                <el-input
                  v-model="weatherBanner.name"
                  maxlength="100"
                  placeholder="例如：示例大学"
                />
              </el-form-item>
              <el-form-item label="地点">
                <div class="weather-map">
                  <!-- 配了高德 Key 就能直接点选/搜索；没配时组件自己降级成填经纬度 -->
                  <MapPicker
                    :model-value="weatherPoint"
                    :radius="0"
                    :auto-locate="false"
                    @update:model-value="onWeatherPoint"
                    @place="onWeatherPlace"
                  />
                  <p class="tip">
                    <template v-if="amapReady">
                      在地图上点选或搜索即可；坐标会记到上面那两项，选完可以顺手把显示名称
                      改成好认的写法。
                    </template>
                    <template v-else>
                      未配置高德地图 Key（.env 的 AMAP_JS_KEY），可直接填经纬度；
                      配了之后这一块会变成地图点选。
                    </template>
                  </p>
                </div>
              </el-form-item>
            </el-form>
          </section>

          <section class="about-admin-block">
            <div class="about-admin-head">
              <span class="about-admin-title">数据源</span>
            </div>
            <p class="tip">
              Open-Meteo 免费、无需 Key，但没有中国的官方预警；和风天气需要 API Key，
              能额外提供官方的气象预警（「关注天气」里多一个「官方预警」）。
              选了和风却没填 Key 保存不了 —— 不会静默退回 Open-Meteo。
            </p>
            <el-form label-width="96px" class="weather-place-form">
              <el-form-item label="数据源">
                <el-select v-model="weatherBanner.source" style="width: 260px;">
                  <el-option label="Open-Meteo（免费，无官方预警）" value="open_meteo" />
                  <el-option label="和风天气（需要 Key，带官方预警）" value="qweather" />
                </el-select>
              </el-form-item>
              <template v-if="weatherBanner.source === 'qweather'">
                <el-form-item label="和风 Key">
                  <el-input
                    v-model="weatherBanner.qweather_key"
                    maxlength="200"
                    show-password
                    placeholder="控制台里的 API Key"
                  />
                </el-form-item>
                <el-form-item label="API Host">
                  <el-input
                    v-model="weatherBanner.qweather_host"
                    maxlength="200"
                    placeholder="留空用 devapi.qweather.com；新版形如 xxxx.re.qweatherapi.com"
                  />
                </el-form-item>
              </template>
            </el-form>
          </section>

          <section class="about-admin-block">
            <div class="about-admin-head">
              <span class="about-admin-title">天气网站与巡检</span>
            </div>
            <p class="tip">
              天气卡点开后跳转的网站，留空则卡片不可点。
              巡检间隔决定多久查一次预报（1–1440 分钟，默认 10 分钟）：
              改小会更及时，但外呼次数也跟着上升，注意数据源的调用额度。
            </p>
            <el-form label-width="96px" class="weather-place-form">
              <el-form-item label="天气网站">
                <el-input
                  v-model="weatherBanner.site_url"
                  maxlength="500"
                  placeholder="https://www.qweather.com/weather/…"
                />
              </el-form-item>
              <el-form-item label="巡检间隔">
                <el-input-number
                  v-model="weatherBanner.notify_interval_minutes"
                  :min="1"
                  :max="1440"
                  :precision="0"
                  class="weather-coord"
                />
                <span class="weather-unit">分钟</span>
              </el-form-item>
            </el-form>
          </section>

          <section class="about-admin-block">
            <div class="about-admin-head">
              <span class="about-admin-title">首页广播横幅</span>
              <el-switch v-model="weatherBanner.enabled" />
            </div>
            <p class="tip">
              命中条件时，首页顶部会显示一条和生日横幅并列的提示，所有访客都看得到。
              判断逻辑与「个人天气提醒」完全一致；横幅不发推送，所以不需要去重。
            </p>

            <WeatherRuleForm
              :rule="weatherBanner"
              :meta="weatherMeta"
              :disabled="!weatherBanner.enabled"
              show-quiet
              quiet-label="夜间时段"
              quiet-hint="这段时间的降水 / 降雪 / 雷暴不计入横幅判断（官方预警不受影响）"
            />

            <div class="weather-preview" :class="{ on: bannerPreview.active }">
              <el-icon><component :is="bannerPreview.active ? 'Warning' : 'InfoFilled'" /></el-icon>
              <span v-if="bannerPreview.active">
                按当前预报会显示：{{ bannerPreview.lines.join(' ') }}
              </span>
              <span v-else>按当前预报不会显示（条件没命中）</span>
            </div>
          </section>

          <div class="about-admin-actions">
            <el-button
              type="primary"
              :loading="savingWeatherBanner"
              @click="handleSaveWeatherBanner"
            >
              保存
            </el-button>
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
          <p class="ops-help">可在「运维 → 文件维护」开启每日凌晨 2 点自动垃圾回收，执行结果记入操作日志。</p>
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

      <!-- ============ 运维 ============ -->
      <el-tab-pane label="运维" name="ops">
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
            <p v-else class="tip">
              点「检查更新」会实时查询 GitHub 的 Git tag（包括未发 Release 的补丁版本）；
              只有查询失败时才会在 10 分钟内复用错误结果。查不到时静默处理，不影响任何页面。
            </p>
          </section>

          <!-- 运行配置：字段清单由后端给，前端只按分组渲染 -->
          <section v-for="group in opsConfig?.groups || []" :key="group" class="ops-block">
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
                  <el-input v-else v-model="opsForm[f.key]" class="ops-input" />

                  <span v-if="f.help" class="ops-help">{{ f.help }}</span>
                </div>
              </el-form-item>
            </el-form>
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
    </el-tabs>

    <!-- ============ 某个学生的访问令牌 ============ -->
    <!-- append-to-body 不能少：学生列表是可滚动的容器，对话框留在里面会被
         父级高度约束、滚出视口就看不见了（和本页其他弹窗同一处理） -->
    <el-dialog
      v-model="tokenDialog.visible"
      append-to-body
      :title="`${tokenDialog.studentName} 的访问令牌`"
      :width="isMobile ? '92%' : '680px'"
    >
      <p class="extract-hint" style="margin-bottom: 8px;">
        明文签完就取不回来了，这里只有前缀。最后使用时间一小时才刷新一次，所以按粗粒度显示。
      </p>
      <el-table
        v-loading="tokenDialog.loading"
        :data="tokenDialog.items"
        size="small"
        border
        style="width: 100%;"
      >
        <el-table-column prop="name" label="备注" min-width="120" show-overflow-tooltip />
        <el-table-column label="前缀" width="150">
          <template #default="{ row }">
            <span style="font-family: monospace;">{{ row.prefix }}…</span>
          </template>
        </el-table-column>
        <el-table-column label="权限" width="90" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="scopeTagOf(row.scope).type">
              {{ scopeTagOf(row.scope).text }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="最后使用" width="110" align="center">
          <template #default="{ row }">{{ relativeTime(row.last_used_at) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="90" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="row.active ? 'success' : 'info'">
              {{ row.active ? '生效中' : '已失效' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="80" align="center">
          <template #default="{ row }">
            <el-button
              v-if="row.active"
              link
              type="danger"
              size="small"
              @click="handleRevokeUserToken(row)"
            >
              吊销
            </el-button>
            <span v-else class="rate-dim">—</span>
          </template>
        </el-table-column>
      </el-table>
      <el-empty
        v-if="!tokenDialog.loading && !tokenDialog.items.length"
        description="这个学生没有令牌"
        :image-size="60"
      />
      <template #footer>
        <el-button @click="tokenDialog.visible = false">关闭</el-button>
      </template>
    </el-dialog>

    <!-- ============ 新建 / 编辑域外账号 ============ -->
    <el-dialog append-to-body
      v-model="extDialogVisible"
      :title="extForm.editing ? '编辑域外账号' : '新建域外账号'"
      width="560px"
    >
      <el-form :model="extForm" label-width="110px">
        <el-form-item label="登录名" required>
          <!-- 登录名是账号的主键，建好之后不能改（改了等于换一个账号） -->
          <el-input
            v-model="extForm.login_name"
            :disabled="extForm.editing"
            maxlength="20"
            placeholder="登录时填在「学号」那一栏，如 teacher"
          />
        </el-form-item>
        <el-form-item label="展示用户名" required>
          <el-input
            v-model="extForm.display_name"
            maxlength="50"
            placeholder="姓名、水印都用它"
          />
        </el-form-item>
        <el-form-item label="等效权限" required>
          <el-select v-model="extForm.role" style="width: 100%">
            <el-option
              v-for="(label, value) in ROLE_LABELS"
              :key="value"
              :label="label"
              :value="value"
            />
          </el-select>
        </el-form-item>
        <el-form-item v-if="!extForm.editing" label="初始密码" required>
          <el-input v-model="extForm.password" placeholder="6-32 位，需同时含字母和数字" />
        </el-form-item>
        <el-form-item label="头像">
          <input
            ref="extAvatarInput"
            type="file"
            accept="image/*"
            style="display: none"
            @change="handleExtAvatarPicked"
          />
          <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
            <el-button @click="extAvatarInput?.click()">选择图片</el-button>
            <span class="tip" style="margin: 0;">
              {{ extAvatarText }}
            </span>
            <el-button
              v-if="extForm.avatarFile || (extForm.hasAvatar && !extForm.removeAvatar)"
              link
              type="danger"
              @click="handleExtAvatarClear"
            >
              清除头像
            </el-button>
          </div>
        </el-form-item>
        <!-- 签字图：域外账号可能是办件的审批者，落款要用它。
             这块**只显示状态文字、不渲染预览**（与头像一致）——
             签字是敏感物，管理界面里没必要把图摊在屏幕上 -->
        <el-form-item label="签字图">
          <input
            ref="extSignInput"
            type="file"
            accept="image/*"
            style="display: none"
            @change="handleExtSignPicked"
          />
          <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
            <el-button @click="extSignInput?.click()">选择图片</el-button>
            <span class="tip" style="margin: 0;">
              {{ extSignText }}
            </span>
            <el-button
              v-if="extForm.signPhotoFile || (extForm.hasSignPhoto && !extForm.removeSignPhoto)"
              link
              type="danger"
              @click="handleExtSignClear"
            >
              清除签字图
            </el-button>
          </div>
        </el-form-item>
      </el-form>

      <template #footer>
        <el-button @click="extDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="extSaving" @click="handleExtSave">
          {{ extForm.editing ? '保存' : '创建' }}
        </el-button>
      </template>
    </el-dialog>

    <!-- ============ 某个账号的日志 ============ -->
    <el-dialog append-to-body v-model="logVisible" :title="logTitle" width="720px">
      <div v-loading="loadingUserLogs">
        <div class="log-section-title">操作日志</div>
        <el-table :data="userLogs.operations.items" stripe border style="width: 100%;">
          <el-table-column label="时间" width="160" align="center">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </el-table-column>
          <el-table-column prop="action" label="动作" width="120" align="center" />
          <el-table-column prop="target" label="对象" min-width="150" show-overflow-tooltip align="left" />
          <el-table-column prop="detail" label="详情" min-width="200" show-overflow-tooltip align="left" />
        </el-table>
        <el-empty
          v-if="!loadingUserLogs && !userLogs.operations.total"
          description="这个账号还没有操作记录"
          :image-size="60"
        />
        <div v-if="userLogs.operations.total" class="pagination-wrap">
          <el-pagination
            v-model:current-page="userLogPage"
            v-model:page-size="userLogPageSize"
            :page-sizes="[20, 50, 100, 200]"
            :total="userLogs.operations.total"
            layout="total, sizes, prev, pager, next"
            background
            @size-change="fetchUserLogs"
            @current-change="fetchUserLogs"
          />
        </div>

        <div class="log-section-title">
          被操作记录
          <!-- 本人对自己的操作（提交请假、提交修改申请）也算在内，所以措辞是
               「以这个账号为对象」而不是「别人对它做的」 -->
          <span class="log-section-hint">以这个账号为对象的操作（含本人提交的申请）</span>
        </div>
        <!-- 列和上面那块刻意不同：对象恒是本人，所以不列「对象」，改列「操作人」 -->
        <el-table :data="userLogs.targeted.items" stripe border style="width: 100%;">
          <el-table-column label="时间" width="160" align="center">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="操作人" width="120" align="center" show-overflow-tooltip>
            <template #default="{ row }">{{ row.operator_name || row.operator_no || '-' }}</template>
          </el-table-column>
          <el-table-column prop="action" label="动作" width="120" align="center" />
          <el-table-column prop="detail" label="详情" min-width="200" show-overflow-tooltip align="left" />
        </el-table>
        <el-empty
          v-if="!loadingUserLogs && !userLogs.targeted.total"
          description="还没有针对这个账号的操作记录"
          :image-size="60"
        />
        <div v-if="userLogs.targeted.total" class="pagination-wrap">
          <el-pagination
            v-model:current-page="targetedPage"
            v-model:page-size="targetedPageSize"
            :page-sizes="[20, 50, 100, 200]"
            :total="userLogs.targeted.total"
            layout="total, sizes, prev, pager, next"
            background
            @size-change="fetchUserLogs"
            @current-change="fetchUserLogs"
          />
        </div>

        <div class="log-section-title">
          登录与账号操作
          <!-- 把 7 天这个边界显示出来，不然只会让人猜为什么只有这几条 -->
          <span class="log-section-hint">
            仅最近 7 天（{{ formatDateTime(userLogs.events_since) }} 起）
          </span>
        </div>
        <el-table :data="userLogs.events" stripe border style="width: 100%;">
          <el-table-column label="时间" width="160" align="center">
            <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="事件" width="120" align="center">
            <template #default="{ row }">
              <AccountEventTag :event="row.event" />
            </template>
          </el-table-column>
          <el-table-column label="IP" min-width="150" align="center">
            <template #default="{ row }">
              <span v-if="row.ip" style="font-family: monospace; font-size: 12px;">{{ row.ip }}</span>
              <span v-else style="color: var(--el-text-color-disabled);">-</span>
            </template>
          </el-table-column>
        </el-table>
        <div v-if="userLogs.events_total > userLogs.events.length" class="tip">
          7 天内共 {{ userLogs.events_total }} 条，这里只列出最近 {{ userLogs.events.length }} 条。
        </div>
        <el-empty
          v-else-if="!loadingUserLogs && !userLogs.events_total"
          description="最近 7 天没有登录或账号操作记录"
          :image-size="60"
        />
        <!-- 这个功能上线之前的登录/改密压根没入库，历史补不回来，说清楚免得以为漏查 -->
        <div class="tip">记录自功能上线起保存，更早的查不到。</div>
      </div>
    </el-dialog>

    <!-- 应有票面/报告：和「文件公开」同一套用法 —— 内嵌查看器渲染，
         不给下载按钮，查看器上盖着「谁在看」的可见水印 -->
    <PdfViewer
      v-model="codePdfVisible"
      :file-url="codePdfUrl"
      :title="codePdfTitle"
    />
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, onBeforeUnmount, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Lock } from '@element-plus/icons-vue'
import {
  getUsers,
  setUserRole,
  resetUserPassword,
  freezeUser,
  unfreezeUser,
  clearUserPasskeys,
  clearUserTwoFactor,
  revokeUserSessions,
  getUserTokens,
  revokeUserToken,
  getUserLogs,
  createExternalUser,
  updateExternalUser,
  deleteExternalUser,
  getLogs,
  clearLogs,
  getIpBans,
  createIpBan,
  deleteIpBan,
  listResources,
  uploadResource,
  updateResource,
  reorderResourceCategories,
  reorderResources,
  deleteResource,
  listResourceShares,
  revokeResourceShare,
  getFileAccessLogs,
  extractWatermark,
  getCodeLookup,
  getDataHealth,
  cleanupOrphanFiles,
  getAboutConfig,
  saveAboutConfig,
  getWeatherBanner,
  saveWeatherBanner,
  getOpsConfig,
  saveOpsConfig,
  checkUpdate,
  getRateLimits,
  resetRateLimits
} from '@/api/admin'
import {
  getBirthdaySettings,
  saveBirthdaySettings,
  testBirthdayNotify
} from '@/api/birthday'
import { useRouter } from 'vue-router'
import { ROLE_LABELS } from '@/utils/roles'
import { formatDate, formatDateTime, formatFileSize } from '@/utils/format'
import { copyText } from '@/utils/clipboard'
import { useIsMobile } from '@/composables/useIsMobile'
import ScheduleBatchPanel from '@/components/ScheduleBatchPanel.vue'
import WeatherRuleForm from '@/components/WeatherRuleForm.vue'
import MapPicker from '@/components/MapPicker.vue'
import PdfViewer from '@/components/PdfViewer.vue'
import AccountEventTag from '@/components/AccountEventTag.vue'
import { hasAmap } from '@/utils/amap'

// 手机上操作列只直显这一个按钮，其余收进「更多」下拉。想换直显项改这里一个词
const MOBILE_PRIMARY = '重置密码'

const activeTab = ref('users')

const isMobile = useIsMobile()
// 表格操作列的收窄阈值单列一档（同考勤页）：iPad 竖屏也要收成「主操作 + 更多」
const compactOps = useIsMobile(1100)
const router = useRouter()

// ---------- 账号管理 ----------
const users = ref([])
const loadingUsers = ref(false)
const userKeyword = ref('')

const filteredUsers = computed(() => {
  const kw = userKeyword.value.trim()
  if (!kw) return users.value
  return users.value.filter((u) => u.name.includes(kw) || u.student_no.includes(kw))
})

async function fetchUsers() {
  loadingUsers.value = true
  try {
    users.value = await getUsers()
  } catch (e) {
    ElMessage.error('账号列表加载失败')
  } finally {
    loadingUsers.value = false
  }
}

async function handleRoleChange(row, role) {
  if (role === row.role) return
  try {
    await ElMessageBox.confirm(
      `确定把「${row.name}」的角色改为「${ROLE_LABELS[role]}」吗？改完后该账号所有已登录设备会立即下线。`,
      '修改角色',
      { type: 'warning' }
    )
  } catch (e) {
    return // 取消，下拉框绑的是 model-value，不刷新也不会串值
  }
  try {
    await setUserRole(row.student_no, role)
    ElMessage.success('角色已更新，该账号已下线')
    fetchUsers()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '修改失败')
  }
}

// ---------- 行内操作 ----------
// 一行有哪些按钮只在这里定义一次：桌面端平铺、手机端取其中一项直显，两边共用，
// 不把按钮列表在模板里抄两遍（抄两遍之后加个按钮必然会漏一边）
function rowActions(row) {
  const frozen = row.is_frozen
  return [
    ...(row.is_external
      ? [{ label: '编辑', type: 'primary', run: () => openEditExternal(row) }]
      : []),
    {
      label: '重置密码',
      type: 'primary',
      // 两种账号的重置方式不同（学生重置回原始密码，域外账号由管理员指定新密码）
      run: () => (row.is_external ? handleExtResetPassword(row) : handleStudentReset(row))
    },
    { label: '日志', type: 'primary', run: () => openUserLogs(row) },
    { label: '令牌', type: 'primary', run: () => openUserTokens(row) },
    { label: '清除通行密钥', type: 'warning', run: () => handleClearPasskeys(row) },
    // 只在真的开着时才出现：没开的人点进去只会看到「本来就没开」
    ...(row.two_factor_method
      ? [{ label: '清除二次验证', type: 'warning', run: () => handleClearTwoFactor(row) }]
      : []),
    { label: '吊销会话', type: 'warning', run: () => handleRevokeSessions(row) },
    {
      label: frozen ? '解冻' : '冻结',
      type: frozen ? 'success' : 'warning',
      run: () => handleToggleFreeze(row)
    },
    ...(row.is_external
      ? [{ label: '删除', type: 'danger', run: () => handleExtDelete(row) }]
      : [])
  ]
}

/** 手机端直显的那个。一定存在，不用可选链 */
function primaryAction(row) {
  return rowActions(row).find((a) => a.label === MOBILE_PRIMARY)
}

/** 手机端下拉里的其余项 */
function restActions(row) {
  return rowActions(row).filter((a) => a.label !== MOBILE_PRIMARY)
}

// ---------- 重置密码 ----------
async function handleStudentReset(row) {
  try {
    await ElMessageBox.confirm(
      `确定把「${row.name}」的密码重置为原始密码吗？`,
      '重置密码',
      { type: 'warning', confirmButtonText: '重置' }
    )
  } catch (e) {
    return // 取消
  }

  try {
    const res = await resetUserPassword(row.student_no)
    if (res.password) {
      // 没有身份证号时密码退化成学号后 6 位，后端把明文回带，好让管理员转告学生
      ElMessageBox.alert(`该生没有身份证号，密码已重置为：${res.password}`, '重置成功', {
        confirmButtonText: '知道了'
      })
    } else {
      ElMessage.success('已重置为身份证号后 6 位')
    }
    fetchUsers()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '重置失败')
  }
}

// ---------- 冻结 / 解冻 ----------
async function handleToggleFreeze(row) {
  const freezing = !row.is_frozen
  try {
    await ElMessageBox.confirm(
      freezing
        ? `确定冻结「${row.name}」吗？冻结后该账号无法登录，已登录的设备会被踢下线。`
        : `确定解冻「${row.name}」吗？解冻后可以重新登录。`,
      freezing ? '冻结账号' : '解冻账号',
      { type: 'warning', confirmButtonText: freezing ? '冻结' : '解冻' }
    )
  } catch (e) {
    return // 取消
  }

  try {
    await (freezing ? freezeUser(row.student_no) : unfreezeUser(row.student_no))
    ElMessage.success(freezing ? '已冻结，该账号已下线' : '已解冻')
    fetchUsers()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || (freezing ? '冻结失败' : '解冻失败'))
  }
}

// 清除通行密钥：学生换了手机、旧钥匙丢了，或怀疑账号被冒用时用。
// 密码不受影响，清完照样能用密码登录，所以确认框里要说清楚
async function handleClearPasskeys(row) {
  try {
    await ElMessageBox.confirm(
      `确定清除「${row.name}」名下的全部通行密钥吗？清除后那些设备不能再免密登录，密码登录不受影响。`,
      '清除通行密钥',
      { type: 'warning', confirmButtonText: '清除' }
    )
  } catch (e) {
    return // 取消
  }

  try {
    const res = await clearUserPasskeys(row.student_no)
    ElMessage.success(res.message || '已清除')
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '清除失败')
  }
}

// 清除二次验证：手机丢了、验证器没备份恢复码时，管理员帮他把这道门临时拆掉。
// 密码和通行密钥都不受影响，清完照样能登录
async function handleClearTwoFactor(row) {
  const label = row.two_factor_method === 'email' ? '电子邮件验证码' : '身份验证器'
  try {
    await ElMessageBox.confirm(
      `确定清除「${row.name}」的二次验证吗？当前方式：${label}。清除后只需密码即可登录，恢复码一并作废。`,
      '清除二次验证',
      { type: 'warning', confirmButtonText: '清除' }
    )
  } catch (e) {
    return // 取消
  }

  try {
    const res = await clearUserTwoFactor(row.student_no)
    ElMessage.success(res.message || '已清除')
    fetchUsers()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '清除失败')
  }
}

// 某个学生的令牌：管理端只读清单 + 单把吊销（一刀切留给「吊销会话」）
const tokenDialog = reactive({ visible: false, loading: false, studentNo: '', studentName: '', items: [] })

/** 粗粒度时间：last_used_at 一小时才刷一次，显示到分钟是假精确 */
function relativeTime(value) {
  if (!value) return '从未使用'
  const diff = Date.now() - new Date(value).getTime()
  const hour = 3600 * 1000
  if (diff < hour) return '最近一小时内'
  if (diff < 24 * hour) return '今天'
  if (diff < 7 * 24 * hour) return `${Math.floor(diff / (24 * hour))} 天前`
  const d = new Date(value)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

async function openUserTokens(row) {
  tokenDialog.studentNo = row.student_no
  tokenDialog.studentName = row.name || row.student_no
  tokenDialog.items = []
  tokenDialog.visible = true
  tokenDialog.loading = true
  try {
    const data = await getUserTokens(row.student_no)
    tokenDialog.items = data.items || []
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '读取令牌失败')
  } finally {
    tokenDialog.loading = false
  }
}

async function handleRevokeUserToken(item) {
  try {
    await ElMessageBox.confirm(
      `吊销「${item.name || item.prefix}」之后，用它的脚本立刻失效。确定吊销？`,
      '吊销令牌',
      { type: 'warning' }
    )
  } catch {
    return
  }
  try {
    await revokeUserToken(tokenDialog.studentNo, item.id)
    ElMessage.success('已吊销')
    tokenDialog.items = tokenDialog.items.map((x) =>
      x.id === item.id ? { ...x, active: false, revoked_at: new Date().toISOString() } : x
    )
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '吊销失败')
  }
}

// 吊销会话：把人踢下线，但不禁用账号，和「冻结」是两回事，确认框里要点明区别，
// 否则管理员容易以为点了它就等于停用了这个号
async function handleRevokeSessions(row) {
  try {
    await ElMessageBox.confirm(
      `确定吊销「${row.name}」的全部会话吗？该账号将在所有设备上退出登录，重新登录后可继续使用。`,
      '吊销所有会话',
      { type: 'warning', confirmButtonText: '吊销' }
    )
  } catch (e) {
    return // 取消
  }

  try {
    await revokeUserSessions(row.student_no)
    ElMessage.success('已吊销该账号的全部会话')
    // 吊销的要是自己，这次刷新就会吃到一个 401，由拦截器接管跳登录页
    fetchUsers()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '吊销失败')
  }
}

// ---------- 某个账号的日志 ----------
const logVisible = ref(false)
const loadingUserLogs = ref(false)
const logTarget = ref({})
const userLogPage = ref(1)
const userLogPageSize = ref(20)
// 被操作记录单独一套分页：两块表各翻各的，翻上面那块不该把下面顶回第一页
const targetedPage = ref(1)
const targetedPageSize = ref(20)
// 先给个空壳，模板里就不用到处判空了（events_since 为空时 formatDateTime 显示 '-'）
const userLogs = ref({
  operations: { total: 0, items: [] },
  targeted: { total: 0, items: [] },
  events: [],
  events_total: 0,
  events_since: null
})

const logTitle = computed(
  () => `${logTarget.value.name || ''}（${logTarget.value.student_no || ''}）的日志`
)

async function openUserLogs(row) {
  logTarget.value = row
  userLogPage.value = 1
  userLogPageSize.value = 20
  targetedPage.value = 1
  targetedPageSize.value = 20
  logVisible.value = true
  // 打开才请求：账号列表可能有几十上百行，进页面时为每行都拉一次日志没意义
  await fetchUserLogs()
}

async function fetchUserLogs() {
  if (!logTarget.value.student_no) return
  loadingUserLogs.value = true
  try {
    userLogs.value = await getUserLogs(logTarget.value.student_no, {
      page: userLogPage.value,
      page_size: userLogPageSize.value,
      target_page: targetedPage.value,
      target_page_size: targetedPageSize.value
    })
  } catch (e) {
    ElMessage.error('日志加载失败')
  } finally {
    loadingUserLogs.value = false
  }
}

// ---------- 域外账号（不与学生关联的账号：老师、协助人员等）----------
// 新建和编辑共用一个对话框，靠 extForm.editing 区分。
// 登录名是账号主键，建好之后不让改（要换登录名等于换个账号，重新建即可）
const extDialogVisible = ref(false)
const extSaving = ref(false)
const extAvatarInput = ref(null)
const extSignInput = ref(null)
const extForm = reactive({
  editing: false,
  login_name: '',
  display_name: '',
  role: 'student',
  password: '',
  avatarFile: null,   // 本次选中的新图片
  hasAvatar: false,   // 服务端已有的头像
  removeAvatar: false, // 编辑时勾了「清除头像」
  signPhotoFile: null, // 本次选中的新签字图
  hasSignPhoto: false, // 服务端已有的签字图
  removeSignPhoto: false // 编辑时勾了「清除签字图」
})

const extAvatarText = computed(() => {
  if (extForm.avatarFile) return `已选择：${extForm.avatarFile.name}`
  if (extForm.hasAvatar && !extForm.removeAvatar) return '已有头像，重新选择可替换'
  if (extForm.removeAvatar) return '保存后清除头像'
  return '不传则用姓名首字占位，单张不超过 2MB'
})

const extSignText = computed(() => {
  if (extForm.signPhotoFile) return `已选择：${extForm.signPhotoFile.name}`
  if (extForm.hasSignPhoto && !extForm.removeSignPhoto) return '已有签字图，重新选择可替换'
  if (extForm.removeSignPhoto) return '保存后清除签字图'
  return '不传则留空，单张不超过 10MB'
})

function resetExtForm() {
  extForm.editing = false
  extForm.login_name = ''
  extForm.display_name = ''
  extForm.role = 'student'
  extForm.password = ''
  extForm.avatarFile = null
  extForm.hasAvatar = false
  extForm.removeAvatar = false
  extForm.signPhotoFile = null
  extForm.hasSignPhoto = false
  extForm.removeSignPhoto = false
  // 清掉原生 input 里的选择，否则再打开还是上次那个文件
  if (extAvatarInput.value) extAvatarInput.value.value = ''
  if (extSignInput.value) extSignInput.value.value = ''
}

function openCreateExternal() {
  resetExtForm()
  extDialogVisible.value = true
}

function openEditExternal(row) {
  resetExtForm()
  extForm.editing = true
  extForm.login_name = row.student_no
  extForm.display_name = row.name
  extForm.role = row.role || 'student'
  extForm.hasAvatar = !!row.has_avatar
  extForm.hasSignPhoto = !!row.has_sign_photo
  extDialogVisible.value = true
}

function handleExtAvatarPicked(e) {
  const file = e.target.files?.[0]
  if (!file) return
  if (file.size > 2 * 1024 * 1024) {
    ElMessage.warning('头像不能超过 2MB')
    e.target.value = ''
    return
  }
  extForm.avatarFile = file
  extForm.removeAvatar = false
}

function handleExtAvatarClear() {
  extForm.avatarFile = null
  extForm.removeAvatar = true
  if (extAvatarInput.value) extAvatarInput.value.value = ''
}

function handleExtSignPicked(e) {
  const file = e.target.files?.[0]
  if (!file) return
  // 上限与后端 save_photo 的 MAX_PHOTO_SIZE 一致（签字走的是照片那套校验），
  // 不是头像那个 2MB
  if (file.size > 10 * 1024 * 1024) {
    ElMessage.warning('签字图不能超过 10MB')
    e.target.value = ''
    return
  }
  extForm.signPhotoFile = file
  extForm.removeSignPhoto = false
}

function handleExtSignClear() {
  extForm.signPhotoFile = null
  extForm.removeSignPhoto = true
  if (extSignInput.value) extSignInput.value.value = ''
}

async function handleExtSave() {
  if (!extForm.editing) {
    if (!extForm.login_name.trim()) return ElMessage.warning('请填写登录名')
  }
  if (!extForm.display_name.trim()) return ElMessage.warning('请填写展示用户名')
  if (!extForm.editing) {
    // 规则与后端 _clean_login_name 一致：非空、不超过 20 位、不能有空格
    // （不限定字母数字，老师也可能想用姓名当登录名）
    const name = extForm.login_name.trim()
    if (name.length > 20) return ElMessage.warning('登录名不能超过 20 位')
    if (/\s/.test(name)) return ElMessage.warning('登录名不能包含空格')
    if (extForm.password.length < 6 || extForm.password.length > 32) {
      return ElMessage.warning('初始密码长度需为 6-32 位')
    }
    if (!/[A-Za-z]/.test(extForm.password) || !/\d/.test(extForm.password)) {
      return ElMessage.warning('初始密码必须同时包含字母和数字')
    }
  }

  const fd = new FormData()
  fd.append('display_name', extForm.display_name.trim())
  fd.append('role', extForm.role)
  if (extForm.editing) {
    // 用 remove_avatar 明确告诉后端「是清了还是没动」——
    // 不传 avatar 字段时后端无法区分这两种情况
    fd.append('remove_avatar', extForm.removeAvatar ? 'true' : 'false')
    // 同样要明确告诉后端「签字图是清了还是没动」——不传 sign_photo 时后端分不清
    fd.append('remove_sign_photo', extForm.removeSignPhoto ? 'true' : 'false')
  } else {
    fd.append('login_name', extForm.login_name.trim())
    fd.append('password', extForm.password)
  }
  if (extForm.avatarFile) fd.append('avatar', extForm.avatarFile)
  if (extForm.signPhotoFile) fd.append('sign_photo', extForm.signPhotoFile)

  extSaving.value = true
  try {
    if (extForm.editing) {
      await updateExternalUser(extForm.login_name, fd)
      ElMessage.success('已保存')
    } else {
      await createExternalUser(fd)
      ElMessage.success('域外账号已创建')
    }
    extDialogVisible.value = false
    fetchUsers()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '保存失败')
  } finally {
    extSaving.value = false
  }
}

async function handleExtResetPassword(row) {
  let value
  try {
    const res = await ElMessageBox.prompt(
      `给「${row.name}」设置一个新密码（6-32 位，需同时含字母和数字）。设置后立即生效，不会要求他再改一次。`,
      '重置密码',
      {
        confirmButtonText: '确定',
        inputPlaceholder: '新密码',
        inputValidator: (v) => {
          if (!v || v.length < 6 || v.length > 32) return '长度需为 6-32 位'
          if (!/[A-Za-z]/.test(v) || !/\d/.test(v)) return '必须同时包含字母和数字'
          return true
        }
      }
    )
    value = res.value
  } catch (e) {
    return // 取消
  }

  try {
    await resetUserPassword(row.student_no, value)
    ElMessage.success('密码已重置')
    fetchUsers()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '重置失败')
  }
}

async function handleExtDelete(row) {
  try {
    await ElMessageBox.confirm(
      `确定删除域外账号「${row.name}」（${row.student_no}）吗？删除后无法恢复。`,
      '删除账号',
      { type: 'warning', confirmButtonText: '删除' }
    )
  } catch (e) {
    return // 取消
  }
  try {
    await deleteExternalUser(row.student_no)
    ElMessage.success('已删除')
    fetchUsers()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '删除失败')
  }
}

// ---------- 操作日志 ----------
const logs = ref([])
const loadingLogs = ref(false)
const logTotal = ref(0)
const logPage = ref(1)
const logPageSize = ref(50)
const logFilter = reactive({ operator: '', action: '' })

async function fetchLogs() {
  loadingLogs.value = true
  try {
    const res = await getLogs({
      operator: logFilter.operator || undefined,
      action: logFilter.action || undefined,
      page: logPage.value,
      page_size: logPageSize.value
    })
    logs.value = res.items
    logTotal.value = res.total
  } catch (e) {
    ElMessage.error('操作日志加载失败')
  } finally {
    loadingLogs.value = false
  }
}

function handleLogSearch() {
  logPage.value = 1
  fetchLogs()
}

function handleLogReset() {
  logFilter.operator = ''
  logFilter.action = ''
  handleLogSearch()
}

// 清空是「全清」，不是只清当前筛选出来的那些，所以确认文案里要写明白
const clearingLogs = ref(false)

async function handleClearLogs() {
  try {
    await ElMessageBox.confirm(
      `确定清空全部操作日志吗？共 ${logTotal.value} 条，清空后无法恢复。`,
      '清空日志',
      { type: 'warning', confirmButtonText: '清空', cancelButtonText: '取消' }
    )
  } catch (e) {
    return // 取消
  }

  clearingLogs.value = true
  try {
    const res = await clearLogs()
    ElMessage.success(`已清空 ${res.deleted} 条日志`)
    logPage.value = 1
    fetchLogs()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '清空失败')
  } finally {
    clearingLogs.value = false
  }
}

// ---------- 文件访问日志 ----------
const fileAccessLogs = ref([])
const loadingFileAccess = ref(false)
const fileAccessTotal = ref(0)
const fileAccessPage = ref(1)
const fileAccessPageSize = ref(50)
const fileAccessFilter = reactive({ user: '', file: '', action: '' })
// 水印提取结果
const watermarkResult = ref(null)
// 这几类材料会写「下发行」日志（保留 180 天），水印的「谁、何时」能拿去核对：
// 核上了说明这份水印是本实例签发的，核不上要么过保、要么是伪造/别的实例
const MATERIAL_LOG_SOURCES = [
  'certificate', 'leave_proof', 'leave', 'evpass_license', 'student_remark'
]
// 明确**不**记下发日志的一类：一场收集几十份附件，记下来日志里全是它。
// 核不上属于「按设计没有」，不是「日志丢了」，所以同样用后端那句说明
const NO_LOG_SOURCES = ['collection']
// 材料校验：输纸上那串码查记录，和水印溯源互不相干，各存各的结果
const checkCode = ref('')
const lookingUpCode = ref(false)
// 「应有票面/报告」交给内嵌查看器打开（和文件公开同一个组件、同一套水印）
const codePdfVisible = ref(false)
const codePdfUrl = ref('')
const codePdfTitle = ref('')
const checkLookupResult = ref(null)
const watermarkFileInput = ref(null)
const extractingWatermark = ref(false)
// 上传进度百分比（浏览器算不出总大小时为 0，此时只显示「正在上传」不显示数字）
const extractProgress = ref(0)

async function fetchFileAccessLogs() {
  loadingFileAccess.value = true
  try {
    const res = await getFileAccessLogs({
      user: fileAccessFilter.user || undefined,
      file: fileAccessFilter.file || undefined,
      action: fileAccessFilter.action || undefined,
      page: fileAccessPage.value,
      page_size: fileAccessPageSize.value
    })
    fileAccessLogs.value = res.items
    fileAccessTotal.value = res.total
  } catch (e) {
    ElMessage.error('文件访问日志加载失败')
  } finally {
    loadingFileAccess.value = false
  }
}

function handleFileAccessSearch() {
  fileAccessPage.value = 1
  fetchFileAccessLogs()
}

function handleFileAccessReset() {
  fileAccessFilter.user = ''
  fileAccessFilter.file = ''
  fileAccessFilter.action = ''
  handleFileAccessSearch()
}

/** 上传阶段显示的文字：有总大小就写百分比，没有就只说在传 */
const extractLabel = computed(() =>
  extractProgress.value ? `${extractProgress.value}%` : '…'
)

async function handleWatermarkExtract(e) {
  const file = e.target.files?.[0]
  if (!file) return
  if (!file.name.toLowerCase().endsWith('.pdf')) {
    ElMessage.warning('只支持 PDF 文件')
    e.target.value = ''
    return
  }
  extractingWatermark.value = true
  extractProgress.value = 0
  watermarkResult.value = null
  try {
    // 传进度：要溯源的 PDF 可能是刚下发出去的几十 MB 的公告，
    // 慢网络下光上传就要几分钟，不给进度会被当成「点了没反应」
    const res = await extractWatermark(file, (loaded, total) => {
      extractProgress.value = total ? Math.round((loaded / total) * 100) : 0
    })
    watermarkResult.value = res
  } catch (e) {
    ElMessage.error('提取失败：' + (e.response?.data?.detail || e.message))
  } finally {
    extractingWatermark.value = false
    // 重置 input，方便下次选同一个文件也能触发 change
    e.target.value = ''
  }
}

/** 按校验码查记录：拿手里的纸对屏幕，看这串码指向的材料本该长什么样 */
async function handleCodeLookup() {
  const code = checkCode.value.trim()
  if (!code) {
    ElMessage.warning('先输校验码')
    return
  }
  lookingUpCode.value = true
  checkLookupResult.value = null
  try {
    const res = await getCodeLookup(code)
    checkLookupResult.value = { found: true, data: res }
  } catch (e) {
    // 400 = 码抄错了；404 = 这场选举已被删掉 / 没这个号。
    // 后端已经把话写清楚，前端别改口径，照原样显示
    checkLookupResult.value = {
      found: false,
      message: e.response?.data?.detail || '查询失败，请稍后再试'
    }
  } finally {
    lookingUpCode.value = false
  }
}

/** 把码对应的「应有票面/报告」交给内嵌查看器：选票是按库记录重排的副本，报告是存档原件
 *
 *  和「文件公开」一处用法：PDF.js 渲染在 canvas 上，能叠可见水印、不放下载按钮、
 *  禁右键另存。以前 window.open 走浏览器原生查看器，右上角就是下载和打印，
 *  水印也没地方盖
 */
function handleCodeLookupPdf() {
  const code = checkCode.value.trim()
  if (!code) return
  const isTally = checkLookupResult.value?.data?.kind === 'tally'
  codePdfUrl.value = `/api/admin/code-lookup/pdf?code=${encodeURIComponent(code)}`
  codePdfTitle.value = isTally ? '应有的计票报告' : '应有的票面'
  codePdfVisible.value = true
}

/** 导出文件溯源用到的两个中文名。溯源接口返回的是内部代号，
 *  页面上照搬会写成「pdf_individual 已生成」，看不懂 */
function exportTypeText(type) {
  return { excel_list: '名单 Excel', pdf_individual: '个人信息表 PDF' }[type] || '导出文件'
}

function exportStatusText(status) {
  return {
    pending: '待审核', approved: '已通过', generated: '文件已生成',
    rejected: '已驳回', failed: '生成失败'
  }[status] || status || ''
}

// ---------- IP 封禁 ----------
// 时长走预设：手填分钟数既容易填错，也不好判断「到底封了多久」
// 「永久」用 0 当哨兵值，**不能写 null** —— el-select 把 null 当成「没选」，
// 选中后框里还是显示 placeholder「请选择」，看着像点不动。提交时 0 再转回 null，
// 后端 minutes=null 才是永久。后端校验是 ge=1，0 不是合法时长，不会歧义。
const BAN_DURATIONS = [
  { label: '1 小时', value: 60 },
  { label: '1 天', value: 1440 },
  { label: '7 天', value: 10080 },
  { label: '30 天', value: 43200 },
  { label: '永久', value: 0 }
]

const ipBans = ref([])
const loadingBans = ref(false)
const creatingBan = ref(false)
const banTotal = ref(0)
const banPage = ref(1)
const banPageSize = ref(50)
// 后端带回的「我自己的 IP」，显示在表格上方
const selfIp = ref('')
const banForm = reactive({ target: '', minutes: 60, reason: '' })

// 懒加载：进页面时有账号 / 日志 / 资料三个请求，不为一个默认看不见的 tab 再多发一个
const bansLoaded = ref(false)

async function fetchIpBans() {
  loadingBans.value = true
  try {
    const res = await getIpBans({
      page: banPage.value,
      page_size: banPageSize.value
    })
    ipBans.value = res.items
    banTotal.value = res.total
    selfIp.value = res.self_ip || ''
    bansLoaded.value = true
  } catch (e) {
    ElMessage.error('封禁列表加载失败')
  } finally {
    loadingBans.value = false
  }
}

let fileAccessLoaded = false
const rateLimits = ref({ token_limit: 0, ip_limit: 0, window_seconds: 60, tokens: [], ips: [] })

// 5 秒自动刷新一次，右上角圆圈每秒退一格（口径与投票实时详情那条一致）
const RATE_SECONDS = 5
const RATE_R = 9.5
const RATE_C = 2 * Math.PI * RATE_R
const rateLeft = ref(0)
let rateTimer = null

/** 数字 5 是满环、数到 1 正好退干净，所以分母是 4 段（和投票那边同一个算法） */
const rateRingOffset = computed(
  () => RATE_C * ((RATE_SECONDS - rateLeft.value) / (RATE_SECONDS - 1))
)
/** 刷完把环填满那一下不要动画：那是新的一轮开始 */
const rateRingJump = ref(false)
watch(rateLeft, (next, prev) => {
  if (next <= prev) return
  rateRingJump.value = true
  setTimeout(() => {
    rateRingJump.value = false
  }, 50)
})

/** 在途的那次请求。切走 tab / 卸载时掐掉：弱网下一挂十几秒，回来还会写状态 */
let rateInFlight = null

function stopRateTicking() {
  if (rateTimer) {
    clearInterval(rateTimer)
    rateTimer = null
  }
  if (rateInFlight) {
    rateInFlight.abort()
    rateInFlight = null
  }
}

/** 只在这块可见时跑：切到别的 tab 就停，别在后台白刷 */
function startRateTicking() {
  stopRateTicking()
  if (activeTab.value !== 'bans') {
    rateLeft.value = 0
    return
  }
  rateLeft.value = RATE_SECONDS
  rateTimer = setInterval(() => {
    if (rateLeft.value > 1) {
      rateLeft.value -= 1
      return
    }
    rateLeft.value = RATE_SECONDS
    fetchRateLimits()
  }, 1000)
}

/** 点圆圈立即刷，并把倒计时重置回满格 */
function refreshRateNow() {
  rateLeft.value = RATE_SECONDS
  fetchRateLimits()
}

/** 令牌权限的徽标：和「我的信息 → 访问令牌」那页保持同一套说法 */
function scopeTagOf(scope) {
  return {
    student: { text: '仅本人', type: 'info' },
    committee: { text: '班委', type: 'warning' },
    admin: { text: '管理员', type: 'danger' }
  }[scope] || { text: scope, type: 'info' }
}

async function fetchRateLimits() {
  // 上一轮还没回来就跳过这一轮：弱网下一次拖十几秒，堆起来会把浏览器和
  // 后端都压着（5 秒一轮，很快就三四个在途）
  if (rateInFlight) return
  const ctrl = new AbortController()
  rateInFlight = ctrl
  // 5 秒还不回来就掐掉，交给下一轮重试；没有这条，弱网下这个块会一直是旧的数
  const timer = setTimeout(() => ctrl.abort(), 5000)
  try {
    rateLimits.value = await getRateLimits({ signal: ctrl.signal })
  } catch {
    // 超时 / 主动取消 / 断网都走这里：只读展示，留着上一次的数，不弹提示
  } finally {
    clearTimeout(timer)
    // 只在「还是这一次」时才清引用：abort 后立刻来了新请求的话，不能把它抹掉
    if (rateInFlight === ctrl) rateInFlight = null
  }
}

async function handleResetRateLimits() {
  try {
    await resetRateLimits()
    ElMessage.success('已清零')
    fetchRateLimits()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '清零失败')
  }
}

function handleTabChange(name) {
  if (name === 'bans') {
    if (!bansLoaded.value) fetchIpBans()
    // 实时数据：进来先拉一次，然后 5 秒一轮
    fetchRateLimits()
    startRateTicking()
  } else {
    stopRateTicking()
  }
  if (name === 'file-access' && !fileAccessLoaded) {
    fileAccessLoaded = true
    fetchFileAccessLogs()
  }
  if (name === 'ops' && !opsLoaded) fetchOpsConfig()
  if (name === 'birthday' && !birthdayLoaded.value) fetchBirthdaySettings()
  if (name === 'about' && !aboutLoaded.value) fetchAboutConfig()
  if (name === 'weather' && !weatherBannerLoaded.value) fetchWeatherBanner()
  // 体检每次都重查：脏数据是改完才没的，缓存住上次的结果反而误导人
  if (name === 'health') fetchHealth()
}

async function handleCreateBan() {
  const target = banForm.target.trim()
  if (!target) return ElMessage.warning('请输入要封禁的 IP 或网段')

  const isNetwork = target.includes('/')
  const isForever = banForm.minutes === 0

  // 确认框分两档：封网段和封永久都是「一按下去影响一片」的操作，
  // 后果必须在按下去之前说清楚，而不是事后来解封
  let tip = `确定封禁 ${target} 吗？该地址将无法登录本系统。`
  if (isNetwork) {
    tip = `确定封禁网段 ${target} 吗？该网段内的所有地址都将无法登录本系统。`
  }
  if (isForever) {
    tip += isNetwork
      ? '这是永久封禁，不会自动解除，只能由管理员手动解封。'
      : '这是永久封禁，不会自动解除。'
  }
  try {
    await ElMessageBox.confirm(tip, isForever ? '永久封禁' : '封禁 IP', {
      type: 'warning',
      confirmButtonText: '封禁',
      cancelButtonText: '取消',
      dangerouslyUseHTMLString: false
    })
  } catch (e) {
    return // 取消
  }

  creatingBan.value = true
  try {
    const res = await createIpBan({
      target,
      // 0 是界面上的哨兵，后端认的是 null（永久）
      minutes: isForever ? null : banForm.minutes,
      reason: banForm.reason.trim()
    })
    ElMessage.success(res?.message || '已封禁')
    banForm.target = ''
    banForm.reason = ''
    banPage.value = 1
    fetchIpBans()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '封禁失败')
  } finally {
    creatingBan.value = false
  }
}

async function handleUnban(row) {
  try {
    await ElMessageBox.confirm(
      `确定解除对 ${row.target} 的封禁吗？解除后该地址立即可以登录，登录失败计数也会清零。`,
      '解除封禁',
      { type: 'warning', confirmButtonText: '解封' }
    )
  } catch (e) {
    return // 取消
  }
  try {
    await deleteIpBan(row.id)
    ElMessage.success('已解除封禁')
    fetchIpBans()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '解封失败')
  }
}

// ---------- 运维：运行时配置 + 检查更新 ----------
const opsConfig = ref(null)
const loadingOps = ref(false)
const savingOps = ref(false)
// key → 表单值。密文项初始为空，留空表示「不修改」
const opsForm = reactive({})
// key → 是否勾了「清除」
const opsClear = reactive({})
const checkingUpdate = ref(false)
const updateResult = ref(null)
// 后端给密文项的占位符：前端只判断「是否已配置」，不关心真值
const SECRET_MASK = '********'
// 升级始终是人工动作，这里只把命令摆出来方便复制
const UPGRADE_COMMAND = 'docker compose pull && docker compose up -d'
let opsLoaded = false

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

async function fetchOpsConfig() {
  loadingOps.value = true
  try {
    opsConfig.value = await getOpsConfig()
    fillOpsForm()
    opsLoaded = true
  } catch (e) {
    ElMessage.error('运维配置加载失败')
  } finally {
    loadingOps.value = false
  }
}

async function handleSaveOps() {
  const values = {}
  for (const field of opsConfig.value?.fields || []) {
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
  if (!Object.keys(values).length) {
    ElMessage.info('没有改动')
    return
  }

  savingOps.value = true
  try {
    await saveOpsConfig(values)
    ElMessage.success('已保存，立即生效')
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

// ---------- 资料下载管理 ----------
const resources = ref([])
const loadingResources = ref(false)
// 资料分享外链：创建在「资料下载」页，这里只管看和吊销
const resourceShares = ref([])
const loadingResourceShares = ref(false)
const uploading = ref(false)
// 上传进度百分比（算不出总大小时为 0，就不显示数字）
const uploadProgress = ref(0)
const fileInputRef = ref(null)

// 按分类分组给展示
const resourceGroups = computed(() => {
  const groups = {}
  const order = []
  for (const r of resources.value) {
    if (!groups[r.category]) {
      groups[r.category] = []
      order.push(r.category)
    }
    groups[r.category].push(r)
  }
  return order.map((cat) => ({
    category: cat,
    items: groups[cat].sort((a, b) => a.sort_order - b.sort_order)
  }))
})

async function fetchResources() {
  loadingResources.value = true
  try {
    resources.value = await listResources()
  } catch (e) {
    ElMessage.error('资料列表加载失败')
  } finally {
    loadingResources.value = false
  }
}

/** 分享外链列表：连同创建人、有效期、下载次数一起给 */
async function fetchResourceShares() {
  loadingResourceShares.value = true
  try {
    resourceShares.value = await listResourceShares()
  } catch (e) {
    ElMessage.error('分享外链加载失败')
  } finally {
    loadingResourceShares.value = false
  }
}

/** 外链状态 → 标签配色：有效绿、过期灰、吊销红 */
function shareStatusType(status) {
  if (status === 'valid') return 'success'
  if (status === 'expired') return 'info'
  return 'danger'
}

async function handleRevokeResourceShare(row) {
  try {
    await ElMessageBox.confirm(
      `吊销后「${row.resource_name}」的这条外链立即失效；已经下载过的文件收不回来。`,
      '吊销外链',
      { type: 'warning', confirmButtonText: '吊销', cancelButtonText: '取消' }
    )
  } catch (e) {
    return // 用户取消
  }
  try {
    await revokeResourceShare(row.id)
    ElMessage.success('已吊销')
    fetchResourceShares()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '吊销失败')
  }
}

function handleUploadClick() {
  fileInputRef.value?.click()
}

async function handleFileSelected(e) {
  const file = e.target.files?.[0]
  if (!file) return

  try {
    // 弹框填名称和分类
    const { value: name, } = await ElMessageBox.prompt('请输入资料名称', '上传资料', {
      confirmButtonText: '下一步',
      cancelButtonText: '取消',
      inputPattern: /\S+/,
      inputErrorMessage: '名称不能为空'
    })
    const { value: category } = await ElMessageBox.prompt('请输入分类（如：徽章标志、常用表格）', '选择分类', {
      confirmButtonText: '上传',
      cancelButtonText: '取消',
      inputValue: resourceGroups.value[0]?.category || '',
      inputPattern: /\S+/,
      inputErrorMessage: '分类不能为空'
    })

    const formData = new FormData()
    formData.append('name', name)
    formData.append('category', category)
    formData.append('file', file)

    uploading.value = true
    uploadProgress.value = 0
    try {
      await uploadResource(formData, (loaded, total) => {
        uploadProgress.value = total ? Math.round((loaded / total) * 100) : 0
      })
      ElMessage.success('上传成功')
      fetchResources()
    } catch (err) {
      ElMessage.error(err?.response?.data?.detail || '上传失败')
    } finally {
      uploading.value = false
    }
  } catch (e) {
    // 用户取消了 prompt
  } finally {
    // 重置 input，否则同一个文件下次还能触发 change
    e.target.value = ''
  }
}

async function handleEditResource(row) {
  try {
    const { value: name } = await ElMessageBox.prompt('修改资料名称', '编辑资料', {
      confirmButtonText: '保存',
      cancelButtonText: '取消',
      inputValue: row.name,
      inputPattern: /\S+/,
      inputErrorMessage: '名称不能为空'
    })
    const { value: category } = await ElMessageBox.prompt('修改分类', '编辑资料', {
      confirmButtonText: '保存',
      cancelButtonText: '取消',
      inputValue: row.category,
      inputPattern: /\S+/,
      inputErrorMessage: '分类不能为空'
    })

    const formData = new FormData()
    formData.append('name', name)
    formData.append('category', category)
    await updateResource(row.id, formData)
    ElMessage.success('已更新')
    fetchResources()
  } catch (e) {
    if (e !== 'cancel') return // 用户取消
    ElMessage.error(e?.response?.data?.detail || '修改失败')
  }
}

async function handleDeleteResource(row) {
  try {
    await ElMessageBox.confirm(
      `确定删除「${row.name}」吗？文件也会一并删除，无法恢复。`,
      '删除资料',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch (e) {
    return
  }
  try {
    await deleteResource(row.id)
    ElMessage.success('已删除')
    fetchResources()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '删除失败')
  }
}

async function moveResource(row, direction) {
  // direction: -1=上移, 1=下移
  const group = resourceGroups.value.find((g) => g.category === row.category)
  if (!group) return
  const idx = group.items.findIndex((r) => r.id === row.id)
  if (idx < 0) return
  const newIdx = idx + direction
  if (newIdx < 0 || newIdx >= group.items.length) return

  // 本地交换，发请求
  const newItems = [...group.items]
  ;[newItems[idx], newItems[newIdx]] = [newItems[newIdx], newItems[idx]]
  const order = newItems.map((r) => r.id)

  try {
    await reorderResources(row.category, order)
    fetchResources()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '排序失败')
  }
}

async function moveResourceCategory(index, direction) {
  // direction: -1=上移, 1=下移。整组交换，不动组内资料
  const target = index + direction
  if (target < 0 || target >= resourceGroups.value.length) return

  const order = resourceGroups.value.map((g) => g.category)
  ;[order[index], order[target]] = [order[target], order[index]]

  try {
    await reorderResourceCategories(order)
    fetchResources()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '调整分类顺序失败')
  }
}

// ---------- 天气横幅 ----------
const weatherBannerLoaded = ref(false)
const loadingWeatherBanner = ref(false)
const savingWeatherBanner = ref(false)
// 字段名与个人天气提醒一致（后端共用同一套判断）；地点三项和横幅一起保存
const weatherBanner = reactive({
  name: '',
  lat: null,
  lng: null,
  site_url: '',
  notify_interval_minutes: 10,
  source: 'open_meteo',
  qweather_key: '',
  qweather_host: '',
  enabled: false,
  conditions: ['rain'],
  rain_threshold: 60,
  heat_threshold: 35,
  cold_threshold: 0,
  wind_threshold: 39,
  window: 'today',
  quiet_start: 22,
  quiet_end: 7
})
// 配了高德 Key 才值得去碰地图；没配时 MapPicker 自己降级成手填经纬度
const amapReady = hasAmap()
// 地图组件的 v-model 形状是 { lat, lng }，和表单里分开的两项互相转换
const weatherPoint = computed(() =>
  weatherBanner.lat == null || weatherBanner.lng == null
    ? null
    : { lat: weatherBanner.lat, lng: weatherBanner.lng }
)

function onWeatherPoint(point) {
  weatherBanner.lat = point?.lat ?? null
  weatherBanner.lng = point?.lng ?? null
}

/**
 * 地图选点后反查到的地名
 *
 * **只填空白**：管理员往往已经把显示名称写成「示例大学」这种短名字，
 * 逆地理返回的是「某省某市某区某路1号」，覆盖掉反而不好看也不好读。
 * 第一次配置（名称还空着）时顺手填上，省得再敲一遍。
 */
function onWeatherPlace(name) {
  if (!weatherBanner.name.trim() && name) weatherBanner.name = name
}
// 可选条件 / 时段的中文标签由后端给
const weatherMeta = reactive({ conditions: [], windows: [] })
// 按当前预报的即时判断，保存后立刻能看到结果
const bannerPreview = reactive({ active: false, lines: [] })

async function fetchWeatherBanner() {
  loadingWeatherBanner.value = true
  try {
    const data = await getWeatherBanner()
    weatherBanner.name = data.name || ''
    weatherBanner.lat = data.lat ?? null
    weatherBanner.lng = data.lng ?? null
    weatherBanner.site_url = data.site_url || ''
    weatherBanner.notify_interval_minutes = data.notify_interval_minutes ?? 10
    weatherBanner.source = data.source || 'open_meteo'
    weatherBanner.qweather_key = data.qweather_key || ''
    weatherBanner.qweather_host = data.qweather_host || ''
    weatherBanner.enabled = !!data.enabled
    weatherBanner.conditions = data.conditions || []
    weatherBanner.rain_threshold = data.rain_threshold
    weatherBanner.heat_threshold = data.heat_threshold
    weatherBanner.cold_threshold = data.cold_threshold
    weatherBanner.wind_threshold = data.wind_threshold
    weatherBanner.window = data.window || 'today'
    weatherBanner.quiet_start = data.quiet_start ?? 22
    weatherBanner.quiet_end = data.quiet_end ?? 7
    weatherMeta.conditions = data.available_conditions || []
    weatherMeta.windows = data.windows || []
    bannerPreview.active = !!data.preview_active
    bannerPreview.lines = data.preview_lines || []
    weatherBannerLoaded.value = true
  } catch (e) {
    ElMessage.error('天气横幅配置加载失败')
  } finally {
    loadingWeatherBanner.value = false
  }
}

async function handleSaveWeatherBanner() {
  if ((weatherBanner.lat == null) !== (weatherBanner.lng == null)) {
    return ElMessage.warning('经纬度要一起填')
  }
  if (weatherBanner.enabled && !weatherBanner.conditions.length) {
    return ElMessage.warning('至少要选一种天气')
  }
  // 和后端同一条口径：选了和风就必须有 Key，别让管理员以为预警开着
  if (weatherBanner.source === 'qweather' && !weatherBanner.qweather_key.trim()) {
    return ElMessage.warning('选了和风天气就要填 API Key')
  }
  savingWeatherBanner.value = true
  try {
    const res = await saveWeatherBanner({ ...weatherBanner })
    bannerPreview.active = !!res.preview_active
    bannerPreview.lines = res.preview_lines || []
    ElMessage.success('已保存')
  } catch (e) {
    ElMessage.error('保存失败')
  } finally {
    savingWeatherBanner.value = false
  }
}

// ---------- 关于班级 ----------
const aboutLoaded = ref(false)
const loadingAbout = ref(false)
const savingAbout = ref(false)
// 简介开关与正文一起提交；成员顺序按学号数组交回去（学号是业务主键，删号重建也不变）
const aboutForm = reactive({ intro_enabled: false, intro_markdown: '', roster_enabled: true })
const aboutMembers = ref([])

async function fetchAboutConfig() {
  loadingAbout.value = true
  try {
    const data = await getAboutConfig()
    aboutForm.intro_enabled = !!data.intro_enabled
    aboutForm.intro_markdown = data.intro_markdown || ''
    aboutForm.roster_enabled = data.roster_enabled !== false
    // 后端已经按保存的顺序排好，这里照单显示
    aboutMembers.value = data.members || []
    aboutLoaded.value = true
  } catch (e) {
    ElMessage.error('「关于班级」配置加载失败')
  } finally {
    loadingAbout.value = false
  }
}

/** 上下挪一位。只在本地挪，点「保存」才提交 —— 每挪一次就发请求会打一堆半成品 */
function moveAboutMember(index, delta) {
  const to = index + delta
  const list = aboutMembers.value
  if (to < 0 || to >= list.length) return
  const moved = list.splice(index, 1)[0]
  list.splice(to, 0, moved)
}

async function handleSaveAbout() {
  savingAbout.value = true
  try {
    await saveAboutConfig({
      intro_enabled: aboutForm.intro_enabled,
      intro_markdown: aboutForm.intro_markdown,
      roster_enabled: aboutForm.roster_enabled,
      order: aboutMembers.value.map((m) => m.student_no)
    })
    ElMessage.success('已保存')
  } catch (e) {
    ElMessage.error('保存失败')
  } finally {
    savingAbout.value = false
  }
}

// ---------- 生日关怀 ----------
const birthdayLoaded = ref(false)
const loadingBirthday = ref(false)
const savingBirthday = ref(false)
const testingBirthday = ref(false)
// 后端回给前端的默认祝福语文案，用作输入框的灰字 placeholder
const birthdayDefaults = reactive({ template: '' })
const birthdayForm = reactive({
  banner_enabled: false,
  banner_show_names: false,
  greet_enabled: false,
  greet_template: '',
  notify_enabled: false,
  notify_student_nos: [],
  // 下面这些是只读的运行状态，不参与提交（见 birthdayPayload）
  last_run_date: null,
  last_run_at: null,
  last_run_birthdays: null,
  last_run_notices: null,
  scheduler_state: '',
  next_run_at: null
})

async function fetchBirthdaySettings() {
  loadingBirthday.value = true
  try {
    const data = await getBirthdaySettings()
    Object.assign(birthdayForm, {
      banner_enabled: !!data.banner_enabled,
      banner_show_names: !!data.banner_show_names,
      greet_enabled: !!data.greet_enabled,
      greet_template: data.greet_template || '',
      notify_enabled: !!data.notify_enabled,
      notify_student_nos: data.notify_student_nos || [],
      // 运行状态（后端只读字段）
      last_run_date: data.last_run_date || null,
      last_run_at: data.last_run_at || null,
      last_run_birthdays: data.last_run_birthdays,
      last_run_notices: data.last_run_notices,
      scheduler_state: data.scheduler_state || '',
      next_run_at: data.next_run_at || null
    })
    birthdayDefaults.template = data.default_greet_template || ''
    birthdayLoaded.value = true
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '生日关怀设置加载失败')
  } finally {
    loadingBirthday.value = false
  }
}

/** 把后端的 ISO 时间显示成「MM-DD HH:MM」
 *
 * **只切字符串、不经过 new Date()**：后端给的是不带时区的本地时间串
 * （容器 TZ=Asia/Shanghai），交给 Date 去解析会被按**浏览器所在时区**重新解释，
 * 换个时区打开页面就显示成另一个时间了。截字符串永远不会错。
 */
function fmtRunTime(iso) {
  if (!iso) return ''
  const [day, clock] = String(iso).split('T')
  const [, mm, dd] = (day || '').split('-')
  return `${mm}-${dd} ${(clock || '').slice(0, 5)}`
}

/** 底部那行运行状态。三段用「；」连起来 */
const birthdayStatusText = computed(() => {
  const parts = []
  const state = birthdayForm.scheduler_state
  if (state === 'running') {
    parts.push('检查正常运行中')
  } else if (state === 'off') {
    parts.push('定时检查已关闭（BIRTHDAY_SCHEDULER=0），不会自动发送')
  } else {
    parts.push('定时检查未在运行，请查看后端日志')
  }

  if (birthdayForm.last_run_at) {
    parts.push(
      `上次检查于 ${fmtRunTime(birthdayForm.last_run_at)}，` +
        `${birthdayForm.last_run_birthdays ?? 0} 人生日，` +
        `通知 ${birthdayForm.last_run_notices ?? 0} 条`
    )
  } else {
    parts.push('还没有执行过检查')
  }

  // 只有确实在跑才谈得上「下次」：off / dead 时后端返回的 next_run_at 是 null，
  // 再说一句「预计很快执行」就是谎话了
  if (state === 'running') {
    parts.push(
      birthdayForm.next_run_at
        ? `预计下次于 ${fmtRunTime(birthdayForm.next_run_at)} 执行检查`
        : '预计很快会执行下一次检查'
    )
  }
  return parts.join('；')
})

/** 提交时只送后端认的六个字段：last_run_date 是只读的 */
function birthdayPayload() {
  return {
    banner_enabled: birthdayForm.banner_enabled,
    banner_show_names: birthdayForm.banner_show_names,
    greet_enabled: birthdayForm.greet_enabled,
    greet_template: birthdayForm.greet_template,
    notify_enabled: birthdayForm.notify_enabled,
    notify_student_nos: birthdayForm.notify_student_nos
  }
}

async function handleSaveBirthday() {
  savingBirthday.value = true
  try {
    const res = await saveBirthdaySettings(birthdayPayload())
    birthdayForm.last_run_date = res.last_run_date || birthdayForm.last_run_date
    ElMessage.success(res.message || '已保存')
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '保存失败')
  } finally {
    savingBirthday.value = false
  }
}

async function handleTestBirthday() {
  testingBirthday.value = true
  try {
    // 测试只发给当前管理员自己，和上面三个开关无关，所以不用「先保存再测」
    const res = await testBirthdayNotify()
    ElMessage.success(res.message || '已发送')
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '发送失败')
  } finally {
    testingBirthday.value = false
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

onMounted(() => {
  fetchUsers()
  fetchLogs()
  fetchResources()
  fetchResourceShares()
  document.addEventListener('visibilitychange', onVisibilityChange)
})

// 切到别的浏览器标签页也停：后台标签里的 setInterval 会被节流，
// 但请求照发，弱网下就是一堆挂着的连接
function onVisibilityChange() {
  if (document.hidden) {
    stopRateTicking()
    return
  }
  if (activeTab.value === 'bans') {
    fetchRateLimits()
    startRateTicking()
  }
}
// 离开页面时一定要停：定时器留着会在后台一直请求
onBeforeUnmount(() => {
  stopRateTicking()
  document.removeEventListener('visibilitychange', onVisibilityChange)
})
</script>

<style scoped>
.pagination-wrap {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

/* 关于班级：两块设置上下排，各自一张浅底面板，标题右边就是开关 */
.about-admin-body {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.about-admin-block {
  padding: 16px 18px;
  border: 1px solid var(--app-line);
  border-radius: 14px;
  background: var(--el-fill-color-lighter);
}

.about-admin-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 8px;
}

.about-admin-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.about-admin-block .tip {
  margin: 0 0 12px;
}

.weather-coord {
  width: 220px;
}

/* 地图块：撑满表单项，底下的说明贴着地图 */
.weather-map {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.weather-unit {
  margin-left: 8px;
  color: var(--el-text-color-regular);
}

.weather-preview {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 4px;
  padding: 10px 14px;
  border-radius: 10px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--app-outline);
}

/* 会显示时给一点存在感：管理员一眼知道「保存下去首页就会出现」 */
.weather-preview.on {
  color: var(--app-secondary-deep);
  background: var(--app-secondary-soft);
  border-color: var(--app-secondary-border);
}

.about-admin-actions {
  display: flex;
  justify-content: flex-end;
}

.tip {
  margin-top: 12px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

/* ---------- 账号日志对话框 ---------- */
.log-section-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
  margin: 0 0 10px;
  display: flex;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
}

/* 第二个小标题跟上面的表格拉开距离，第一个不用（它就在弹窗顶部） */
.log-section-title:not(:first-child) {
  margin-top: 24px;
}

.log-section-hint {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  font-weight: normal;
}

/* ---------- 生日关怀 ---------- */
/* 一组开关，块之间留同样的间距；每块的标题行左对齐开关、右跟说明 */
.birthday-block:not(:first-child) {
  margin-top: 28px;
}

.birthday-block-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.birthday-block-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.birthday-block-body {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 10px;
  padding-left: 50px; /* 和上面的开关对齐，让从属关系看得出来 */
}

/* 输入框 / 下拉这类需要占满宽度的，换行竖排 */
.birthday-block-body.column {
  flex-direction: column;
  align-items: stretch;
  max-width: 560px;
}

.birthday-select {
  width: 100%;
}

.birthday-inline-tip {
  margin-top: 0;
}

.birthday-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 28px;
}

/* 运行状态行。是一整句长文案，行高放松一点才好读（.tip 是给短语用的） */
.birthday-status {
  margin-top: 12px;
  font-size: 13px;
  line-height: 1.7;
  color: var(--el-text-color-secondary);
}

@media (max-width: 768px) {
  .birthday-block-body {
    padding-left: 0;
  }
}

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

/* ---------- IP 封禁 ---------- */
.mono {
  font-family: monospace;
  font-size: 12px;
}

.ban-self-tip {
  margin-bottom: 12px;
}

/* ---------- 文件访问日志 ---------- */
.watermark-extract-box {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 14px;
  margin-bottom: 12px;
  background: var(--el-color-success-light-9);
  border: 1px solid var(--el-color-success-light-8);
  border-radius: 6px;
  flex-wrap: wrap;
}

.extract-label {
  font-size: 13px;
  font-weight: 600;
  color: #67c23a;
  flex-shrink: 0;
}

/* 上传中的提示：和 .extract-result 一样是这条绿色横条里的一格 */
.extract-progress {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 13px;
  color: var(--el-text-color-regular);
}

.extract-file-input {
  font-size: 12px;
  color: var(--el-text-color-regular);
}

.extract-file-input::file-selector-button {
  padding: 4px 12px;
  margin-right: 8px;
  border: 1px solid #67c23a;
  border-radius: 4px;
  background: var(--el-bg-color);
  color: #67c23a;
  cursor: pointer;
  font-size: 12px;
}

.extract-file-input::file-selector-button:hover {
  background: #67c23a;
  color: #fff;
}

.extract-result {
  font-size: 13px;
  display: flex;
  align-items: center;
  /* 允许换行：核不到日志时下面那行说明要独占一行 */
  flex-wrap: wrap;
  gap: 6px;
}

.extract-ip {
  color: var(--el-text-color-secondary);
  font-family: monospace;
  font-size: 12px;
}

/* 独占一行（父级是 flex 且已 flex-wrap） */
.extract-hint {
  width: 100%;
  margin-top: 2px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}

.extract-result.found {
  color: #67c23a;
}

.extract-result.not-found {
  color: #e6a23c;
}

.extract-result strong {
  color: var(--el-text-color-primary);
  margin: 0 2px;
}

/* ---------- 资料下载管理 ---------- */
.resource-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
  flex-wrap: wrap;
}

.resource-toolbar .tip {
  margin: 0;
}

.resource-group {
  margin-bottom: 24px;
}

.resource-group:last-child {
  margin-bottom: 0;
}

.resource-group-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
  margin-bottom: 10px;
  display: flex;
  align-items: center;
  gap: 6px;
}

.group-count {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  font-weight: normal;
  margin-left: 4px;
}

/* 分类的上移/下移按钮，推到标题行最右边，不跟分类名挤在一起 */
.category-order {
  margin-left: auto;
  display: inline-flex;
  gap: 6px;
}

/* 分享外链接在资料分组下面，用一条分隔线断开，避免看着像又一个分类 */
.resource-share-block {
  margin-top: 24px;
  padding-top: 18px;
  border-top: 1px solid var(--el-border-color-lighter);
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

/* 限流现状：和下面的封禁表单并列，不加卡片底色（不然像另一个功能） */
.rate-block {
  margin-bottom: 16px;
  padding-bottom: 12px;
  border-bottom: 1px dashed var(--el-border-color-lighter);
}

.rate-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  margin-bottom: 6px;
}

/* 倒计时圆环：数字压在中间，绿色描边每秒退一格（同投票实时详情那枚） */
.rate-timer {
  position: relative;
  flex: none;
  width: 24px;
  height: 24px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--el-text-color-regular);
  cursor: pointer;
}

.rate-timer-ring {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  transform: rotate(-90deg);
}

.rate-timer-track {
  fill: none;
  stroke: var(--el-border-color-lighter);
  stroke-width: 3;
}

.rate-timer-bar {
  fill: none;
  stroke: var(--el-color-success);
  stroke-width: 3;
  stroke-linecap: round;
  transition: stroke-dashoffset 1s linear;
}

.rate-timer-bar--jump {
  transition: none;
}

.rate-timer-num {
  position: relative;
  font-size: 11px;
  line-height: 24px;
}

.rate-timer:hover .rate-timer-bar {
  stroke: var(--el-color-success-dark-2);
}

.rate-timer:hover .rate-timer-num {
  color: var(--el-color-success-dark-2);
}

.rate-dim {
  margin-left: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

/* 令牌与 IP 两栏并排，窄屏堆叠 */
.rate-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 12px;
}

.ops-env-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-regular);
}
</style>
