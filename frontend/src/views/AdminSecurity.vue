<template>
  <div class="page-card">
    <h3 class="page-title">安全审计</h3>

    <el-tabs v-model="activeTab" @tab-change="handleTabChange">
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

              <!-- 电动车的申请表与承诺书也写文件访问日志（view / download 分开），
                   核对到就显示动作与 IP；旧的或按设计不写日志的复印件则显示动作未知，
                   并用后端写好的 message 说明。source_type 是 "evpass"，到底是哪一份
                   看 file_title（后端已经写成「某某的电动车通行证申请表（日期）」）。 -->
              <template v-else-if="watermarkResult.source_type === 'evpass'">
                <el-icon><CircleCheck /></el-icon>
                检测到水印：{{ watermarkResult.file_title }}
                <div class="extract-hint">
                  <strong>{{ watermarkResult.user_name || watermarkResult.user_no }}</strong>
                  于 <strong>{{ formatDateTime(watermarkResult.accessed_at) }}</strong>
                  <template v-if="watermarkResult.log_matched">
                    <el-tag :type="watermarkResult.action === 'download' ? 'danger' : 'primary'"
                            size="small">
                      {{ watermarkResult.action === 'download' ? '下载' : '在线查看' }}
                    </el-tag>
                    <span v-if="watermarkResult.ip" class="extract-ip">IP {{ watermarkResult.ip }}</span>
                  </template>
                  <template v-else>
                    <el-tag type="info" size="small">动作未知</el-tag>
                  </template>
                </div>
                <div v-if="!watermarkResult.log_matched" class="extract-hint">
                  {{ watermarkResult.message }}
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

             名字叫「材料」而不是「选票」：选票、计票报告、请假审批表和电动车两份
             成品都印码，以后凡是印了校验码的纸都走这一块。所以这里的名称、按钮文案
             一律读后端给的 label，别在前端按 kind 写死 —— 加一种新材料时前端不用改分支 -->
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
            :class="checkLookupResult.found
              ? (checkLookupResult.data.outdated
                ? 'outdated'
                : (checkLookupResult.data.status === 'revoked' ? 'revoked' : 'found'))
              : 'not-found'"
          >
            <template v-if="checkLookupResult.found">
              <el-icon v-if="checkLookupResult.data.outdated || checkLookupResult.data.status === 'revoked'">
                <Warning />
              </el-icon>
              <el-icon v-else><CircleCheck /></el-icon>
              {{ checkLookupResult.data.label || '材料' }}：
              「{{ checkLookupResult.data.title }}」
              <el-tag v-if="checkLookupResult.data.outdated" type="warning" size="small">
                已过时
              </el-tag>
              <el-tag v-if="checkLookupResult.data.status === 'revoked'" type="danger" size="small">
                已撤销
              </el-tag>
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
              <div v-else-if="checkLookupResult.data.kind === 'tally'" class="extract-hint">
                生成于 {{ formatDateTime(checkLookupResult.data.generated_at) }}
                <template v-if="checkLookupResult.data.generated_by">
                  ，由 {{ checkLookupResult.data.generated_by }} 签署
                </template>
              </div>
              <!-- 办件成品：只摆号本身，新旧版本靠不同样式区分，不加说明 -->
              <div v-if="checkLookupResult.data.current_code" class="code-chips">
                <span
                  class="code-chip"
                  :class="checkLookupResult.data.outdated ? 'old' : 'current'"
                >{{ checkLookupResult.data.code }}</span>
                <span v-if="checkLookupResult.data.outdated" class="code-chip current">
                  {{ checkLookupResult.data.current_code }}
                </span>
              </div>
              <div class="extract-hint">
                <el-button v-if="checkLookupResult.data.pdf_available !== false" size="small" type="primary" plain @click="handleCodeLookupPdf">
                  查看应有{{ checkLookupResult.data.pdf_label || '原件' }}
                </el-button>
                <span v-else>该份成品已移除或文件缺失，无法查看应有材料</span>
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
                <el-table-column label="令牌" min-width="120">
                  <template #default="{ row }">
                    <span>{{ row.token_name || '（未知）' }}</span>
                    <span class="rate-dim">#{{ row.key }}</span>
                  </template>
                </el-table-column>
                <el-table-column label="所属人" width="110">
                  <template #default="{ row }">
                    <span v-if="row.user_name">{{ row.user_name }}</span>
                    <span v-else class="rate-dim">—</span>
                    <div v-if="row.user_no" class="rate-dim">{{ row.user_no }}</div>
                  </template>
                </el-table-column>
                <el-table-column label="权限" width="80" align="center">
                  <template #default="{ row }">
                    <el-tag v-if="row.scope" size="small" :type="scopeTagOf(row.scope).type">
                      {{ scopeTagOf(row.scope).text }}
                    </el-tag>
                    <span v-else class="rate-dim">—</span>
                  </template>
                </el-table-column>
                <el-table-column label="占用" width="90" align="center">
                  <template #default="{ row }">{{ row.count }} / {{ row.limit }}</template>
                </el-table-column>
                <el-table-column label="恢复" width="70" align="center">
                  <template #default="{ row }">{{ row.reset_in }}s</template>
                </el-table-column>
                <el-table-column label="操作" width="80" align="center">
                  <template #default="{ row }">
                    <el-button
                      v-if="row.token_active && row.user_no"
                      link
                      type="danger"
                      size="small"
                      :loading="revokingRateToken === row.key"
                      @click="handleRevokeRateToken(row)"
                    >吊销</el-button>
                    <span v-else-if="row.token_status === 'revoked'" class="rate-dim">已吊销</span>
                    <span v-else-if="row.token_status === 'expired'" class="rate-dim">已过期</span>
                    <span v-else class="rate-dim">—</span>
                  </template>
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
                <el-table-column label="恢复" width="70" align="center">
                  <template #default="{ row }">{{ row.reset_in }}s</template>
                </el-table-column>
                <el-table-column label="操作" width="80" align="center">
                  <template #default="{ row }">
                    <el-button
                      v-if="!row.banned && !row.is_self"
                      link
                      type="danger"
                      size="small"
                      :loading="blacklistingRateIp === row.key"
                      @click="handleBlacklistRateIp(row)"
                    >拉黑</el-button>
                    <span v-else-if="row.banned" class="rate-dim">已拉黑</span>
                    <span v-else class="rate-dim">当前 IP</span>
                  </template>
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
      </el-tab-pane>
    </el-tabs>

    <!-- 应有票面/报告：和「文件公开」同一套用法 —— 内嵌查看器渲染，
         不给下载按钮，查看器上盖着「谁在看」的可见水印 -->
    <PdfViewer
      v-model="codePdfVisible"
      :file-url="codePdfUrl"
      :title="codePdfTitle"
      :details="codePdfDetails"
    />
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, onBeforeUnmount, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Lock } from '@element-plus/icons-vue'
import {
  getLogs,
  clearLogs,
  getIpBans,
  createIpBan,
  deleteIpBan,
  getFileAccessLogs,
  extractWatermark,
  getCodeLookup,
  getRateLimits,
  resetRateLimits,
  revokeUserToken
} from '@/api/admin'
import { formatDate, formatDateTime } from '@/utils/format'
import { useIsMobile } from '@/composables/useIsMobile'
import PdfViewer from '@/components/PdfViewer.vue'

const activeTab = ref('logs')
const isMobile = useIsMobile()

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
  'attendance_sheet', 'checkin_sheet', 'certificate', 'submission', 'leave_proof', 'leave', 'evpass_license', 'student_remark'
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
const codePdfDetails = ref([])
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
  const data = checkLookupResult.value?.data
  const label = data?.pdf_label || '原件'
  codePdfUrl.value = `/api/admin/code-lookup/pdf?code=${encodeURIComponent(code)}`
  codePdfTitle.value = `应有${label}`
  codePdfDetails.value = data?.changes || []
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

const revokingRateToken = ref('')
const blacklistingRateIp = ref('')

async function handleRevokeRateToken(row) {
  try {
    await ElMessageBox.confirm(
      `吊销「${row.token_name || '#' + row.key}」之后，用它的脚本立刻失效。确定吊销？`,
      '吊销令牌',
      { type: 'warning', confirmButtonText: '吊销' }
    )
  } catch {
    return
  }
  revokingRateToken.value = String(row.key)
  try {
    await revokeUserToken(row.user_no, Number(row.key))
    ElMessage.success('已吊销')
    fetchRateLimits()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '吊销失败')
  } finally {
    revokingRateToken.value = ''
  }
}

async function handleBlacklistRateIp(row) {
  try {
    await ElMessageBox.confirm(
      `确定将 ${row.key} 加入持久封禁吗？该地址将无法登录，也无法使用访问令牌。`,
      '拉黑 IP',
      { type: 'warning', confirmButtonText: '拉黑' }
    )
  } catch {
    return
  }
  blacklistingRateIp.value = String(row.key)
  try {
    const res = await createIpBan({
      target: String(row.key),
      minutes: null,
      reason: '令牌接口调用异常，手动拉黑'
    })
    ElMessage.success(res?.message || '已加入封禁列表')
    banPage.value = 1
    fetchIpBans()
    fetchRateLimits()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '拉黑失败')
  } finally {
    blacklistingRateIp.value = ''
  }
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
/** 切到某个 tab 才拉它的数据 */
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
}

onMounted(() => {
  fetchLogs()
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

/* 限流现状：和下面的封禁表单并列，不加卡片底色（不然像另一个功能） */
.rate-block {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px dashed var(--el-border-color-lighter);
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

.extract-result.outdated {
  color: var(--el-color-warning-dark-2);
}

.extract-result.revoked {
  color: var(--el-color-danger);
}

/* 办件成品校验码：只显示号本身，新旧版本用不同样式区分 */
.code-chips {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 2px;
}

.code-chip {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  line-height: 1.4;
  padding: 1px 6px;
  border-radius: 4px;
  border: 1px solid;
}

.code-chip.old {
  color: var(--el-color-warning-dark-2);
  border-color: var(--el-color-warning-light-5);
  border-style: dashed;
  background: var(--el-color-warning-light-9);
}

.code-chip.current {
  color: var(--el-color-success-dark-2);
  border-color: var(--el-color-success-light-5);
  background: var(--el-color-success-light-9);
}

.extract-result strong {
  color: var(--el-text-color-primary);
  margin: 0 2px;
}
.tip {
  margin-top: 12px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
</style>
