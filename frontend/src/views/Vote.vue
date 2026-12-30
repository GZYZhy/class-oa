<template>
  <div class="vote">
    <!-- 整页都是表决内容（谁投了什么、谁还没投），盖一层「谁在看」的水印 -->
    <Watermark :text="watermarkText" />

    <!-- 和审核审批一样整页一张卡片：标题、筛选、列表都在里面 -->
    <div class="page-card">
      <!-- 「发起投票」跟标题同一行：放在筛选区右边的话，窄屏上会孤零零地
           顶在第一行，和下面的控件错开 -->
      <div class="vt-head">
        <h3 class="page-title">投票收集</h3>
        <!-- 权限在按钮一级：普通学生进来只有表决和看结果，后端 committee_required 兜底 -->
        <el-button v-if="userStore.isCommittee" type="primary" @click="handleCreate">
          <el-icon><Plus /></el-icon>{{ activeTab === 'vote' ? '发起投票' : '发起收集' }}
        </el-button>
      </div>

      <!-- 投票和收集分开两个 Tab，各自搜索/分页；都保持挂载，切换不丢条件 -->
      <el-tabs v-model="activeTab" class="vt-tabs">
        <el-tab-pane label="投票" name="vote">
      <div class="vt-bar">
        <el-form :inline="true" size="default" class="vt-filter">
          <el-form-item label="标题">
            <el-input
              v-model="keyword"
              placeholder="搜索投票标题"
              clearable
              style="width: 200px"
              @keyup.enter="handleSearch"
              @clear="handleSearch"
            >
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
          </el-form-item>
          <el-form-item label="状态">
            <el-select v-model="status" style="width: 130px" @change="handleSearch">
              <el-option label="全部" value="" />
              <el-option label="未开始" value="pending" />
              <el-option label="进行中" value="open" />
              <el-option label="已结束" value="closed" />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-button type="primary" @click="handleSearch">
              <el-icon><Search /></el-icon>查询
            </el-button>
            <el-button @click="handleReset">
              <el-icon><Refresh /></el-icon>重置
            </el-button>
          </el-form-item>
        </el-form>
      </div>

      <!-- 列表 -->
      <ListFeedback :error="loadError" :loading="loading" @retry="fetchList" />

      <el-table
        v-show="!loadError"
        v-loading="loading"
        :data="rows"
        stripe
        style="margin-top: 16px;"
        empty-text="还没有投票"
      >
        <el-table-column label="标题" min-width="220" align="left">
          <template #default="{ row }">
            <div class="vt-title">
              <span>{{ row.title }}</span>
              <!-- 记名不标注、不记名要标出来（用户口径） -->
              <el-tag v-if="row.anonymous" type="warning" size="small" effect="plain">不记名</el-tag>
              <el-tag v-if="row.mode === 'ballot'" type="success" size="small" effect="plain">选举</el-tag>
            </div>
            <div v-if="row.description" class="vt-sub">{{ markdownPreview(row.description) }}</div>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="96">
          <template #default="{ row }">
            <el-tag :type="statusTag(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
            <div v-if="row.results_pending" class="vt-sub">结果待发布</div>
          </template>
        </el-table-column>
        <el-table-column label="题数/候选" width="84" align="center">
          <template #default="{ row }">
            {{ row.mode === 'ballot' ? row.candidate_count : row.question_count }}
          </template>
        </el-table-column>
        <el-table-column label="截止时间" width="190">
          <template #default="{ row }">
            <div class="vt-time">{{ formatDateTime(row.end_at) }}</div>
            <!-- 副行省掉年份只留月日：完整时间在 190 的列里会断在空格上（「11:2 / 6」） -->
            <div v-if="row.closed_at" class="vt-sub vt-time">
              已于 {{ formatDateTime(row.closed_at).slice(5) }} 结束
            </div>
          </template>
        </el-table-column>
        <el-table-column label="投票情况" width="110" align="center">
          <template #default="{ row }">
            <!-- 看不到结果的人也不显示投票率（参与者要等结束了才看得到） -->
            <span v-if="row.results_visible">{{ row.voted_count }} / {{ row.target_count }}</span>
            <span v-else class="vt-sub">—</span>
          </template>
        </el-table-column>
        <el-table-column label="我的状态" width="100" align="center">
          <template #default="{ row }">
            <span :class="{ 'vt-warn': row.is_target && !row.has_voted }">{{ myStateText(row) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="150" fixed="right">
          <template #default="{ row }">
            <div class="vt-actions">
              <!-- 主按钮不分管理权：和普通参与者一样进统一的投票页（那里按
                   in_scope / 能否投 / 投没投 / 结果发布没发布决定显示什么）；
                   发起人看状态与导出走右边「管理」下拉 -->
              <el-button link type="primary" @click="openMainAction(row)">
                {{ actionText(row) }}
              </el-button>
              <!-- 管理动作收进下拉：行内五个按钮太挤，也容易误点「立即结束」 -->
              <el-dropdown
                v-if="row.can_manage"
                trigger="click"
                @command="(cmd) => handleCommand(cmd, row)"
              >
                <el-button link type="primary">
                  管理<el-icon><ArrowDown /></el-icon>
                </el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="edit">编辑</el-dropdown-item>
                    <!-- 票数、名单、导出都在同一个弹窗里，分成多个菜单项
                         反而要多猜一次「我想看的那个在哪」，合并成「状态与导出」 -->
                    <el-dropdown-item command="status">状态与导出</el-dropdown-item>
                    <el-dropdown-item v-if="row.can_edit_managers" command="managers">
                      管理授权
                    </el-dropdown-item>
                    <!-- 管理入口走弹窗后，仍要从这里去到统一的投票页（自己也要投的时候用） -->
                    <el-dropdown-item command="openSharePage">
                      {{ row.can_vote ? '去投票' : '打开投票页' }}
                    </el-dropdown-item>
                    <el-dropdown-item command="share">分享</el-dropdown-item>
                    <!-- 一个入口两用，文案跟着状态走。暂停不是结束：解锁后照样能投 -->
                    <el-dropdown-item command="toggleLock" :disabled="!canToggleLock(row)">
                      {{ row.status === 'locked' ? '恢复投票' : '暂停投票' }}
                    </el-dropdown-item>
                    <el-dropdown-item command="extend" :disabled="!canExtendPoll(row)">
                      延长5分钟
                    </el-dropdown-item>
                    <el-dropdown-item command="close" :disabled="row.status === 'closed'">
                      立即结束
                    </el-dropdown-item>
                    <el-dropdown-item command="delete" divided>删除</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <el-pagination
        v-model:current-page="currentPage"
        v-model:page-size="pageSize"
        :page-sizes="[10, 20, 50]"
        :total="total"
        layout="total, sizes, prev, pager, next"
        background
        class="vt-pager"
        @size-change="handleSizeChange"
        @current-change="fetchList"
      />
        </el-tab-pane>

        <el-tab-pane label="收集" name="collect">
          <CollectPanel ref="collectRef" />
        </el-tab-pane>
      </el-tabs>
    </div>

    <!-- ========== 状态与导出弹窗（管理入口：状态与导出；票数 / 名单两个标签页） ========== -->
    <el-dialog append-to-body
      v-model="resultVisible"
      :title="resultPoll.title || '投票'"
      width="720px"
      @closed="stopPolling"
    >
      <!-- 标题右边挂一个倒计时小圆圈：数字是距下一轮自动刷新的秒数，点一下立刻刷 -->
      <template #header="{ titleId, titleClass }">
        <div class="vt-head">
          <span
            :id="titleId"
            :class="[titleClass, 'vt-head-title']"
          >{{ resultPoll.title || '投票' }}</span>
          <!-- 绿色圆环当进度条：每过一秒退一格，退完刷一轮再满上 -->
          <button
            v-if="pollLeft > 0"
            type="button"
            class="vt-timer"
            :title="`${pollLeft} 秒后自动刷新，点击立即刷新`"
            @click="refreshPollNow"
          >
            <svg class="vt-timer-ring" viewBox="0 0 24 24" aria-hidden="true">
              <circle class="vt-timer-track" cx="12" cy="12" :r="RING_R" />
              <circle
                :class="['vt-timer-bar', { 'vt-timer-bar--jump': ringJump }]"
                cx="12"
                cy="12"
                :r="RING_R"
                :stroke-dasharray="RING_C"
                :stroke-dashoffset="ringOffset"
              />
            </svg>
            <span class="vt-timer-num">{{ pollLeft }}</span>
          </button>
        </div>
      </template>
      <!-- 票数标签页和投票名单标签页都在这个弹窗里，名单里是「谁投了谁没投」，盖一层 -->
      <Watermark :text="watermarkText" />
      <div v-loading="resultLoading" class="vt-body">
        <div class="vt-meta">
          <el-tag :type="statusTag(resultPoll.status)" size="small">
            {{ statusLabel(resultPoll.status) }}
          </el-tag>
          <el-tag v-if="resultPoll.anonymous" type="warning" size="small">不记名</el-tag>
          <el-tag v-if="resultPoll.results_pending" type="info" size="small">结果待发布</el-tag>
          <span class="vt-sub">
            {{ formatDateTime(resultPoll.start_at) }} 起，{{ formatDateTime(resultPoll.end_at) }} 截止
          </span>
        </div>

        <!-- 实时预览的摘要：票数 / 投票名单两个标签页都看得到 -->
        <p
          v-if="resultPoll.results_visible && resultPoll.mode === 'ballot' && ballotResult"
          class="vt-hint"
        >
          当前收到选票 {{ ballotResult.total_submissions }} 张，
          有效 {{ ballotResult.valid_count }} 张，无效 {{ ballotResult.invalid_count }} 张。
          同意率按有权表决人数（{{ ballotResult.target_count }} 人）计算。
        </p>

        <el-tabs v-model="resultTab">
          <el-tab-pane label="票数" name="tally">
            <template v-if="resultPoll.results_visible">
              <template v-if="resultPoll.mode === 'ballot'">
                <template v-if="ballotResult">
                  <!-- 投票结束后先给结论：谁应当选。末位并列、同意率不过半都在下面点出来 -->
                  <div v-if="elected" class="vt-elected">
                    <div class="vt-elected-head">
                      应当选的候选人
                      <span class="vt-sub">应选 {{ elected.seats }} 名，按同意票从高到低，同票按选票上的顺序</span>
                    </div>
                    <ol class="vt-elected-list">
                      <li v-for="(c, i) in elected.list" :key="i">
                        <span class="vt-elected-name">
                          {{ i + 1 }}. {{ c.name }}<span v-if="c.is_writein">[另选]</span>
                          <span v-if="c.tie" class="vt-elected-tie">同票并列</span>
                        </span>
                        <span class="vt-sub">同意 {{ c.agree }} 票 · {{ c.percent }}%</span>
                      </li>
                    </ol>
                    <p v-if="elected.tieNote" class="vt-elected-warn">{{ elected.tieNote }}</p>
                    <p v-if="elected.lowNote" class="vt-elected-warn">{{ elected.lowNote }}</p>
                  </div>
                  <el-table :data="ballotResult.candidates" size="small" border>
                    <el-table-column label="候选人" min-width="130">
                      <template #default="{ row }">
                        {{ row.name }}<span v-if="row.is_writein">[另选]</span>
                      </template>
                    </el-table-column>
                    <el-table-column prop="agree" label="同意" width="76" align="center" />
                    <el-table-column prop="disagree" label="不同意" width="86" align="center" />
                    <el-table-column prop="abstain" label="弃权" width="76" align="center" />
                    <el-table-column label="同意率" width="86" align="center">
                      <template #default="{ row }">{{ row.percent }}%</template>
                    </el-table-column>
                  </el-table>
                  <div v-if="resultPoll.can_manage" class="vt-tally-actions">
                    <el-button size="small" :loading="exportingBallot" @click="handleExportBallots">
                      导出选票
                    </el-button>
                    <!-- 计票报告每场只许生成一次：生成过就只剩「下载」，不给重生成。
                         两个状态同一个按钮名，靠 title 说清点下去是生成还是下载 -->
                    <el-button
                      v-if="!ballotResult.report_generated_at"
                      size="small"
                      type="primary"
                      :loading="reporting"
                      :disabled="resultPoll.status !== 'closed'"
                      title="生成一份计票报告，生成后在本页下载"
                      @click="openReportDialog"
                    >
                      计票报告
                    </el-button>
                    <el-button
                      v-else
                      size="small"
                      type="primary"
                      title="查看或下载已生成的计票报告"
                      @click="openReportViewer"
                    >
                      计票报告
                    </el-button>
                    <el-button size="small" @click="openBlankBallot">
                      空白票
                    </el-button>
                  </div>
                </template>
                <el-empty v-else description="还没有选票统计" :image-size="80" />
              </template>
              <template v-else>
              <div class="vt-tally-head">
                <p class="vt-hint">
                  已投 {{ resultPoll.voted_count }} / {{ resultPoll.target_count }} 人。<template
                    v-if="resultHasMultiQuestion"
                    >多选题每人可选的项数不止一个，所以一道题的票数之和会大于人数</template
                  >
                </p>
                <!-- 纯前端重排，不改后端也不动票数：只是换个看的角度（选举时先看谁领先） -->
                <el-button size="small" @click="tallySorted = !tallySorted">
                  {{ tallySorted ? '按选项顺序' : '按得票排序' }}
                </el-button>
              </div>
              <div v-for="(q, i) in resultPoll.questions" :key="q.id" class="vt-rq">
                <div class="vt-q-title">
                  <span class="question-stem">
                    {{ i + 1 }}. <span v-html="renderQuestionStem(q.title)"></span>
                  </span>
                  <el-tag v-if="q.qtype === 'confirm'" size="small" type="info" effect="plain">确认题</el-tag>
                  <el-tag v-else-if="q.multiple" size="small" type="info" effect="plain">多选</el-tag>
                  <span v-if="q.qtype !== 'confirm'" class="vt-sub">共 {{ sumOf(q) }} 项选择</span>
                </div>
                <div v-if="q.qtype === 'confirm'" class="vt-sub">
                  已确认 {{ q.confirmed_count ?? 0 }} 人
                </div>
                <!-- j 是**选项的原始下标**：排了序也只是行的先后变了，字母、票数、进度条都还各就各位 -->
                <div v-for="j in q.qtype === 'confirm' ? [] : tallyOrder(q, tallySorted)" :key="j" class="vt-opt">
                  <span class="vt-opt-name">
                    <span class="vt-opt-letter">{{ letters[j] }}.</span> {{ q.options[j] }}
                  </span>
                  <el-progress
                    :percentage="percentOf(q, j)"
                    :stroke-width="14"
                    :show-text="false"
                    class="vt-bar"
                  />
                  <span class="vt-opt-num">{{ q.tallies?.[j] ?? 0 }} 票</span>
                </div>
              </div>
              </template>
            </template>
            <el-empty
              v-else
              :description="resultPoll.status === 'closed' ? '结果待发起人发布' : '投票结束后才能看到结果'"
              :image-size="80"
            />
          </el-tab-pane>

          <el-tab-pane v-if="resultPoll.can_manage" label="投票名单" name="roster">
            <div class="vt-roster-head">
              <span>
                已投 {{ ballots.voted_count }} / {{ ballots.total }} 人
                <span class="vt-sub">（冻结的账号投不了票，催票也会跳过）</span>
              </span>
              <!-- 这个数字必须和后端催票跳过的口径一致，所以直接用名单里的行算 -->
              <div class="vt-roster-actions">
                <el-button
                  size="small"
                  :disabled="unvotedRows.length === 0"
                  @click="copyUnvoted"
                >
                  复制未投名单（{{ unvotedRows.length }}）
                </el-button>
                <el-button
                  size="small"
                  type="primary"
                  :loading="reminding"
                  :disabled="unvotedCount === 0 || resultPoll.status !== 'open'"
                  @click="handleRemind"
                >
                  催还没投的人（{{ unvotedCount }}）
                </el-button>
              </div>
            </div>
            <el-table :data="ballots.rows" max-height="380" stripe style="width: 100%;">
              <el-table-column label="姓名" width="100">
                <template #default="{ row }">{{ row.name || '—' }}</template>
              </el-table-column>
              <el-table-column prop="student_no" label="学号" width="130" />
              <el-table-column label="状态" width="96">
                <template #default="{ row }">
                  <el-tag v-if="row.voted" type="success" size="small">已投</el-tag>
                  <el-tag v-else-if="row.frozen" type="info" size="small">已冻结</el-tag>
                  <el-tag v-else type="warning" size="small">未投</el-tag>
                </template>
              </el-table-column>
              <el-table-column label="投票时间" min-width="170">
                <template #default="{ row }">
                  {{ row.voted_at ? formatDateTime(row.voted_at) : '—' }}
                </template>
              </el-table-column>
              <!-- 不记名的连这一列都不出现（后端返回的 choices 本来就是 null） -->
              <el-table-column
                v-if="!resultPoll.anonymous && resultPoll.mode === 'ballot'"
                label="选票"
                width="90"
                align="center"
              >
                <template #default="{ row }">
                  <el-button
                    v-if="row.ballot"
                    link
                    type="primary"
                    @click="ballotViewer = { visible: true, row }"
                  >
                    查看
                  </el-button>
                  <span v-else class="vt-sub">—</span>
                </template>
              </el-table-column>
              <el-table-column
                v-else-if="!resultPoll.anonymous"
                label="选择"
                min-width="150"
              >
                <template #default="{ row }">{{ choicesText(row) }}</template>
              </el-table-column>
            </el-table>
          </el-tab-pane>
        </el-tabs>
      </div>
      <template #footer>
        <el-button @click="resultVisible = false">关闭</el-button>
        <el-button
          v-if="resultPoll.can_manage && resultPoll.status === 'closed' && !resultPoll.results_published_at"
          type="primary"
          :loading="publishing"
          @click="handlePublishResults"
        >
          发布结果
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="ballotViewer.visible"
      :title="`${ballotViewer.row?.name || ''} 的选票`"
      width="760px"
      append-to-body
    >
      <BallotPaper
        v-if="ballotViewer.row?.ballot"
        :poll="resultPoll"
        :submission="ballotViewer.row.ballot"
        readonly
        :show-footer="false"
      />
    </el-dialog>

    <el-dialog
      v-model="reportDialog.open"
      title="生成计票报告"
      width="540px"
      append-to-body
    >
      <p class="vt-hint">
        报告里要签字的数字由系统算，这里只填会议实况：应到会、实到会，以及要不要印上
        监票人、计票人的签字（本场表决人和域外账号都可以）。<strong>生成后存档，每场只能生成一次</strong>。
      </p>
      <el-form label-width="96px" size="small">
        <el-form-item label="报告标题">
          <el-input v-model="reportDialog.title" maxlength="60" show-word-limit />
        </el-form-item>
        <!-- 两个填充快捷按钮：只往下面的输入框里填数，填完照样能改 -->
        <el-form-item label="快捷填写">
          <div class="vt-quick">
            <el-button size="small" @click="fillAllPresent">全员到会</el-button>
            <el-button size="small" @click="toggleCheckinPicker">关联签到</el-button>
          </div>
        </el-form-item>
        <el-form-item v-if="reportCheckinOpen" label="选择场次">
          <el-select
            v-model="reportDialog.checkinId"
            :loading="reportCheckinLoading"
            :no-data-text="'前后 3 天内没有已结算的签到或点名'"
            filterable
            placeholder="选一场已结算的签到或点名"
            style="width: 100%"
            @change="applyReportCheckin"
          >
            <el-option
              v-for="row in reportCheckins"
              :key="row.record_id"
              :label="row.label"
              :value="row.record_id"
              :disabled="!row.usable"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="应到会人数">
          <el-input-number v-model="reportDialog.expected" :min="0" :max="9999" />
        </el-form-item>
        <el-form-item label="实到会人数">
          <el-input-number
            v-model="reportDialog.present"
            :min="0"
            :max="reportDialog.expected"
          />
          <span class="vt-sub">
            每人一张，所以也是「发出选票」数；不能少于已收回的
            {{ ballotResult?.total_submissions ?? 0 }} 张
          </span>
        </el-form-item>
        <el-form-item label="到会率">
          <span class="vt-rate">{{ reportRate }}</span>
        </el-form-item>
        <el-form-item label="监票人">
          <el-select
            v-model="reportDialog.supervisor"
            clearable
            filterable
            placeholder="不选则落款留空白手签"
            style="width: 100%"
          >
            <el-option-group label="本场表决人">
              <el-option
                v-for="row in ballots.rows"
                :key="row.student_no"
                :label="`${row.name || row.student_no}（${row.student_no}）`"
                :value="row.student_no"
              />
            </el-option-group>
            <el-option-group v-if="reportSigners.length" label="域外账号">
              <el-option
                v-for="row in reportSigners"
                :key="row.student_no"
                :label="`${row.name}（${row.student_no}·域外${row.has_sign_photo ? '' : '，无签字'}）`"
                :value="row.student_no"
              />
            </el-option-group>
          </el-select>
        </el-form-item>
        <el-form-item label="计票人">
          <el-select
            v-model="reportDialog.counter"
            clearable
            filterable
            placeholder="不选则落款留空白手签"
            style="width: 100%"
          >
            <el-option-group label="本场表决人">
              <el-option
                v-for="row in ballots.rows"
                :key="row.student_no"
                :label="`${row.name || row.student_no}（${row.student_no}）`"
                :value="row.student_no"
              />
            </el-option-group>
            <el-option-group v-if="reportSigners.length" label="域外账号">
              <el-option
                v-for="row in reportSigners"
                :key="row.student_no"
                :label="`${row.name}（${row.student_no}·域外${row.has_sign_photo ? '' : '，无签字'}）`"
                :value="row.student_no"
              />
            </el-option-group>
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button size="small" @click="reportDialog.open = false">取消</el-button>
        <el-button size="small" type="primary" :loading="reporting" @click="handleGenerateReport">
          生成并查看
        </el-button>
      </template>
    </el-dialog>

    <ManagerGrantDialog
      v-if="managerDialog.row"
      v-model="managerDialog.open"
      kind="poll"
      :id="managerDialog.row.id"
      :manager-nos="managerDialog.row.manager_nos || []"
      @saved="fetchList"
    />
    <PollCreateDialog ref="createRef" @saved="handleSaved" />
    <VoteShareDialog v-model="shareVisible" :link="shareLink" :poll="sharePoll" />
    <FileViewer
      v-model="pdfViewer.visible"
      :file-url="pdfViewer.url"
      :download-url="pdfViewer.downloadUrl"
      :file-name="pdfViewer.fileName"
      :title="pdfViewer.title"
    />
  </div>
</template>

<script setup>
import ListFeedback from '@/components/ListFeedback.vue'
import { useLatestRequest } from '@/composables/useLatestRequest'
import { usePageState } from '@/composables/usePageState'
import { renderQuestionStem } from '@/utils/markdown'
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import PollCreateDialog from '@/components/PollCreateDialog.vue'
import ManagerGrantDialog from '@/components/ManagerGrantDialog.vue'
import BallotPaper from '@/components/BallotPaper.vue'
import VoteShareDialog from '@/components/VoteShareDialog.vue'
import FileViewer from '@/components/FileViewer.vue'
import Watermark from '@/components/Watermark.vue'
import CollectPanel from '@/views/CollectPanel.vue'
import {
  closePoll,
  deletePoll,
  downloadBallotPdf,
  prepareBallotReport,
  extendPoll,
  getBallotResult,
  getBallotReportSigners,
  getBallots,
  getPoll,
  getTallyAttendances,
  getPolls,
  lockPoll,
  publishPollResults,
  remindPoll,
  unlockPoll
} from '@/api/vote'
import { useWatermark } from '@/composables/useWatermark'
import { SITE } from '@/utils/site'
import { errText } from '@/utils/request'
import { copyText } from '@/utils/clipboard'
import { formatDateTime } from '@/utils/format'
import { saveBlob } from '@/utils/download'
import {
  POLL_LETTERS as letters,
  actionText,
  canToggleLock,
  electedList,
  myStateText,
  percentOf,
  statusLabel,
  statusTag,
  sumOf,
  tallyOrder
} from '@/utils/poll'
import { applyShareMeta, resetShareMeta } from '@/utils/share-meta'
import {
  attachSharePath,
  detachSharePath,
  openShareInNewTab,
  shareUrl
} from '@/utils/share-url'
import { markdownPreview } from '@/utils/collection'
import { useUserStore } from '@/store/user'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
/** 页面和两个弹窗共用同一份字样 */
const watermarkText = useWatermark()

const loading = ref(false)
const loadError = ref('')
const listRequest = useLatestRequest()
const rows = ref([])
const total = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)
const status = ref('')
// 标题搜索。空串 = 不过滤（后端把空关键词当作没传）
const keyword = ref('')
const createRef = ref(null)
const collectRef = ref(null)
/** 默认进入收集页；?tab=vote / ?tab=collect 显式指定时按地址切换 */
const activeTab = ref(route.query.tab === 'vote' ? 'vote' : 'collect')
usePageState('Vote', { currentPage, pageSize, status, keyword }, loading)
if (['vote', 'collect'].includes(route.query.tab)) activeTab.value = route.query.tab

const reminding = ref(false)

const shareVisible = ref(false)
const shareLink = ref('')
const sharePoll = ref({})
const resultVisible = ref(false)
const resultLoading = ref(false)
const resultPoll = ref({})
const resultTab = ref('tally')
const ballotResult = ref(null)
const exportingBallot = ref(false)
/** 计票报告正在生成 */
const reporting = ref(false)
const pdfViewer = reactive({ visible: false, url: '', downloadUrl: '', fileName: '', title: '' })
const reportDialog = ref({
  open: false,
  title: '计票报告',
  expected: 0,
  present: 0,
  checkinId: '',
  supervisor: '',
  counter: ''
})
/** 能当监票人/计票人的域外账号（本场表决人从投票名单里取，这里只补域外那一半） */
const reportSigners = ref([])
/** 投票前后 3 天内已结算的签到/点名（后端按窗口过滤），label 是下拉里显示的那一行 */
const reportCheckins = ref([])
const reportCheckinLoading = ref(false)
/** 「关联签到」按钮按下后展开下拉；选完一个就收起，弹窗保持干净 */
const reportCheckinOpen = ref(false)
/** 到会率：应到为 0 时算不出来，显示破折号，不显示 0% 那种会被误读的数字 */
const reportRate = computed(() => {
  const { expected, present } = reportDialog.value
  if (!expected) return '—'
  return `${((present / expected) * 100).toFixed(1)}%`
})
const ballotViewer = ref({ visible: false, row: null })
const publishing = ref(false)
const managerDialog = ref({ open: false, row: null })
/** 票数页是不是按得票从多到少排。只是个看的习惯，换一场投票不用重设 */
const tallySorted = ref(false)
/** 这一整卷有没有多选题：没有就不提「票数之和会大于人数」，免得单选题看着奇怪 */
const resultHasMultiQuestion = computed(() =>
  (resultPoll.value?.questions || []).some((q) => q.multiple)
)
const ballots = ref({ total: 0, voted_count: 0, rows: [] })

// ---------- 应当选的候选人 ----------

/** 「应当选」名单只在选举模式、选举结束后给出；判定本身在 utils/poll.js
 *
 *  那边的 electedList 是纯函数，render.mjs 直接真跑它验证名次和并列，这里只管
 *  「该不该出结论」。
 */
const elected = computed(() => {
  const r = ballotResult.value
  const seats = Number(resultPoll.value?.ballot?.max_winners || 0)
  if (!r || seats <= 0) return null
  if (resultPoll.value.mode !== 'ballot' || resultPoll.value.status !== 'closed') return null
  const picked = electedList(r.candidates || [], seats)
  return picked ? { seats, ...picked } : null
})

// ---------- 列表 ----------

async function fetchList() {
  const requestId = listRequest.start()
  loadError.value = ''
  loading.value = true
  try {
    const params = { page: currentPage.value, page_size: pageSize.value }
    if (status.value) params.status = status.value
    if (keyword.value.trim()) params.keyword = keyword.value.trim()
    const res = await getPolls(params)
    if (!listRequest.isCurrent(requestId)) return
    rows.value = res.items || []
    total.value = res.total || 0
  } catch (e) {
    if (listRequest.isCurrent(requestId)) loadError.value = errText(e, '读取投票列表失败')
  } finally {
    if (listRequest.isCurrent(requestId)) loading.value = false
  }
}

function handleSearch() {
  currentPage.value = 1
  fetchList()
}

function handleReset() {
  status.value = ''
  keyword.value = ''
  handleSearch()
}

function handleSizeChange() {
  currentPage.value = 1
  fetchList()
}

/** 页面头部按钮：当前在哪个 Tab 就发起哪一类 */
function handleCreate() {
  if (activeTab.value === 'collect') collectRef.value?.openCreate()
  else createRef.value?.open()
}

/** 投票截止前可反复延长 5 分钟；未开始/已结束不给点 */
function canExtendPoll(row) {
  return row.status === 'open' || row.status === 'locked'
}

// ---------- 站内外统一入口 ----------

/**
 * 列表主按钮：不分管理权，一律在新标签页打开整页投票页
 *
 * 站内站外是同一张页面（/share/vote/{token}），那一页自己会按 in_scope / 能不能投 /
 * 投没投 / 结果发布没发布决定显示什么，管理者跟普通参与者看到的必须一样。
 * 后端每一场都会现算 token，所以正常情况下一定有；真遇到老数据没有 token，
 * 就退回原来的查看方式。
 */
function openMainAction(row) {
  openSharePage(row)
}

/** 新标签页打开统一的投票页（管理下拉里的「去投票 / 打开投票页」也走这里） */
function openSharePage(row) {
  if (!row.share_token) return openDetail(row)
  if (openShareInNewTab('vote', row.share_token)) return
  return openDetail(row)
}

// ---------- 结果与名单 ----------

/** 管理入口：谁投了谁没投（主按钮已经不走这里了） */
async function openDetail(row, tab = 'tally') {
  resultPoll.value = { ...row, questions: [] } // 先占位，标题立刻就有
  // 换一场投票时先把上一场的票数和名单清掉：刷新失败会留着旧数据兜底，
  // 不清就会把上一场的表格摆在新弹窗里
  ballotResult.value = null
  ballots.value = { total: 0, voted_count: 0, rows: [] }
  return loadResult(row.id, tab)
}

async function loadResult(id, tab = 'tally') {
  resultTab.value = tab
  resultVisible.value = true
  resultLoading.value = true
  try {
    await refreshResult()
    startPolling()
  } catch (e) {
    ElMessage.error(errText(e, '读取投票失败'))
  } finally {
    resultLoading.value = false
  }
}

/** 两次拿到的数据一样就别赋值：整体换新引用会让 v-if 块卸载重建、表格重排，肉眼就是闪一下 */
function sameData(a, b) {
  return JSON.stringify(a) === JSON.stringify(b)
}

/** 重取详情（和名单）。轮询时 silent，别把偶发的网络抖动刷成一片红 */
async function refreshResult(silent = false) {
  const id = resultPoll.value.id
  if (!id) return
  try {
    const detail = await getPoll(id)
    // 三份数据都取齐了再一起落，中途不把 ballotResult 置空 ——
    // 那个 null 会让摘要行、票数表格、导出按钮整块先消失再出现，看着像弹窗被重开了
    let ballotRes = null
    if (detail.mode === 'ballot' && detail.results_visible) {
      // 统计接口偶发失败就留着上一份，别把票数表格清空
      ballotRes = await getBallotResult(id).catch(() => ballotResult.value)
    }
    // 名单接口抖一下就留上一份，别因为一个接口失败把整轮都丢了
    const roster = detail.can_manage
      ? await getBallots(id).catch(() => ballots.value)
      : { total: 0, voted_count: 0, rows: [] }

    if (!sameData(resultPoll.value, detail)) {
      resultPoll.value = detail
      applyPollShareMeta(detail)
    }
    if (!sameData(ballotResult.value, ballotRes)) ballotResult.value = ballotRes
    if (!sameData(ballots.value, roster)) ballots.value = roster
  } catch (e) {
    if (!silent) throw e
  }
}

// 轮询看的是后端的 results_visible（而不是「我是发起人」）—— 可见性只有后端一处口径。
// 已结束的不用再轮询，票数不会再变了
let timer = null

/** 自动刷新的间隔：标题右边的小圆圈每秒减一，数到 1 刷一轮再回到 5 */
const POLL_SECONDS = 5
/** 剩余秒数；0 表示不刷新（已结束、或结果还对管理端不可见），圆圈也随之隐藏 */
const pollLeft = ref(0)
/** 圆环半径与周长（描边 3，落在 24 见方的圆里正好） */
const RING_R = 9.5
const RING_C = 2 * Math.PI * RING_R
/** 数字 5 是满环、数到 1 正好退干净 —— 所以分母是 4 段而不是 5 段，
 *  按 5 段算的话停在 1 时环上还剩五分之一，看着像没走完 */
const ringOffset = computed(
  () => RING_C * ((POLL_SECONDS - pollLeft.value) / (POLL_SECONDS - 1))
)
/** 刷完把环填满的那一下不要动画：那是新的一轮开始，不该看着它慢慢长回去 */
const ringJump = ref(false)
watch(pollLeft, (next, prev) => {
  if (next <= prev) return
  ringJump.value = true
  // 等这一帧的样式算完再撤掉，早了会被合并进同一帧、又动起来
  setTimeout(() => {
    ringJump.value = false
  }, 50)
})

/** 手上正有要花时间的活儿时不自动刷新（点圆圈手动刷还是照常响应） */
function pollBusy() {
  return exportingBallot.value || reporting.value ||
    ballotViewer.value.visible || reportDialog.value.open || pdfViewer.visible
}

function startPolling() {
  stopPolling()
  // 弹窗已经关了就别再起：刷新是异步的，回来时可能弹窗早关了，
  // 这时候再 start 出一个定时器就成了关不掉的泄漏
  if (!resultVisible.value) {
    pollLeft.value = 0
    return
  }
  if (!(resultPoll.value.results_visible && resultPoll.value.status !== 'closed')) {
    pollLeft.value = 0
    return
  }
  pollLeft.value = POLL_SECONDS
  timer = setInterval(() => {
    pollLeft.value -= 1
    if (pollLeft.value > 0) return
    pollLeft.value = POLL_SECONDS
    // 导出 PDF、翻看单张选票、正在填计票报告 —— 这几个都要人盯着数据慢慢操作，
    // 中途把名单/票数换掉会打断手上的事（按钮重渲染、子弹窗跟着重建），这一轮先跳过
    if (pollBusy()) return
    // 刷完再决定要不要继续：这一轮里投票可能刚好结束，结束了就不该再刷
    refreshResult(true).then(startPolling)
  }, 1000)
}

/** 点小圆圈：不等倒计时，立刻刷一轮 */
async function refreshPollNow() {
  if (!pollLeft.value) return
  pollLeft.value = POLL_SECONDS
  await refreshResult(true)
  startPolling()
}

function stopPolling() {
  if (timer) {
    clearInterval(timer)
    timer = null
  }
  pollLeft.value = 0
}

/** 没投且未冻结的人。冻结的账号投不了票、催票也会跳过，所以这里也要排除掉 ——
 *  这个数字要和后端催票跳过的口径一致，不然会出现「按钮说 3 人、提示说已提醒 1 人」 */
const unvotedRows = computed(
  () => ballots.value.rows.filter((r) => !r.voted && !r.frozen)
)
const unvotedCount = computed(() => unvotedRows.value.length)

/** 复制未投名单：一行一个「学号 姓名」，和名单收集表复制未完成名单的格式一致 */
function copyUnvoted() {
  const rows = unvotedRows.value
  if (!rows.length) return ElMessage.info('没有未投人员')
  copyText(rows.map((r) => `${r.student_no} ${r.name || r.student_no}`).join('\n'))
}

/** 记名投票里某人选了哪些：「1.A 2.BC」，题目多的时候比一整张表紧凑 */
function choicesText(row) {
  const choices = row.choices
  if (!choices) return '—'
  const parts = []
  ;(resultPoll.value.questions || []).forEach((q, i) => {
    const indexes = choices[String(q.id)] || []
    if (indexes.length) parts.push(`${i + 1}.${indexes.map((j) => letters[j]).join('')}`)
  })
  return parts.length ? parts.join('  ') : '—'
}

async function handleRemind() {
  const n = unvotedCount.value
  if (!n) return
  try {
    await ElMessageBox.confirm(
      `会给还没投票的 ${n} 人各推一条提醒，可能打扰到他们。确定催票吗？`,
      '催票确认',
      { type: 'warning', confirmButtonText: '催票', cancelButtonText: '取消' }
    )
  } catch {
    return // 点了取消
  }

  reminding.value = true
  try {
    const { reminded } = await remindPoll(resultPoll.value.id)
    ElMessage.success(`已提醒 ${reminded} 人`)
    await refreshResult()
  } catch (e) {
    ElMessage.error(errText(e, '催票失败'))
  } finally {
    reminding.value = false
  }
}

// ---------- 管理动作 ----------

/**
 * 分享链接：真实路径 /share/vote/{token}
 *
 * 不能用 /#/vote?id=…：`#` 后面的内容不会到达服务器，微信爬虫读不到这一场的
 * meta。真实路径由 nginx 返回 index.html 并在同一次响应里注入 head 片段。
 * 没拿到 token（老数据）时退回原来的 hash 链接，功能不断。
 */
function voteShareLink(poll) {
  const id = poll?.id ?? poll
  if (poll?.share_token) {
    return shareUrl('vote', poll.share_token)
  }
  return `${window.location.origin}/#/vote?id=${id}`
}

/** 卡片摘要：和分享页、服务端 meta 用同一套口径 */
function pollCard(poll) {
  const title = `投票：${poll.title || '投票表决'}`
  const tail = [
    statusLabel(poll.status),
    poll.anonymous ? '不记名' : '记名',
    `应投 ${poll.target_count ?? 0} 人`,
    `截止 ${formatDateTime(poll.end_at)}`
  ]
    .filter(Boolean)
    .join(' · ')
  const description = poll.description ? `${poll.description.slice(0, 60)}｜${tail}` : tail
  return { title, description, url: voteShareLink(poll) }
}

/** 打开分享弹窗：把这一场的标题和摘要写进 head，并保留真实分享路径 */
function applyPollShareMeta(poll) {
  if (!poll?.id) return
  applyShareMeta({ ...pollCard(poll), index: !!poll.share_token })
  if (poll.share_token) {
    try {
      attachSharePath(new URL(voteShareLink(poll), window.location.origin).pathname)
    } catch (e) {
      /* 地址栏保持不动也能用 */
    }
  }
}

/** 关闭分享弹窗：head 和地址栏都回到列表页 */
function clearPollShareMeta() {
  resetShareMeta()
  document.title = `投票收集 - ${SITE.shortName}`
  detachSharePath('/share/vote/')
}

/** 「管理 → 分享」：链接 + 复制 + 二维码，链接是 /share/vote/{token} 真实路径 */
function openShare(row) {
  applyPollShareMeta(row)
  sharePoll.value = { ...row }
  shareLink.value = voteShareLink(row)
  shareVisible.value = true
}

function handleCommand(command, row) {
  if (command === 'share') return openShare(row)
  if (command === 'openSharePage') return openSharePage(row)
  if (command === 'edit') return handleEdit(row)
  if (command === 'managers') {
    managerDialog.value = { open: true, row }
    return
  }
  if (command === 'status') return openDetail(row)
  if (command === 'toggleLock') return handleToggleLock(row)
  if (command === 'extend') return handleExtend(row)
  if (command === 'close') return handleClose(row)
  if (command === 'delete') return handleDelete(row)
}

/** 编辑：题目在列表行里没有，得先拉一次详情，弹窗才填得上 */
async function handleEdit(row) {
  try {
    createRef.value?.openForEdit(await getPoll(row.id))
  } catch (e) {
    ElMessage.error(errText(e, '读取投票失败'))
  }
}

/** 出卷/编辑保存后：列表要重拉；正好开着这场的结果弹窗的话，标题也得跟着变 */
function handleSaved() {
  fetchList()
  // silent：这里失败了不用再弹一次错，上面那条已经提示过保存的结果了
  if (resultVisible.value) refreshResult(true)
}

// 同一行的同一个动作只允许一次在飞：连点/弱网重复点击直接丢掉，动作结束立刻放开。
// 只锁「这一次动作」，暂停完再恢复、隔一会儿再结束都不受影响
const acting = new Set()
function beginActing(key) {
  if (acting.has(key)) return null
  acting.add(key)
  return () => acting.delete(key)
}

/**
 * 暂停 / 恢复收票。**暂停不是结束**：解锁后照样能投，到点没解开则照常自动结束
 *
 * 两条路径共用这一个函数，文案和请求都跟着当前状态走 —— 分成两个函数的话，
 * 「结果弹窗正开着要刷新、轮询要跟着停/起」这段就得抄两遍。
 */
async function handleToggleLock(row) {
  const done = beginActing(`lock-${row.id}`)
  if (!done) return
  const locking = row.status !== 'locked'
  const tip = locking
    ? '暂停期间谁都不能投票，结果和名单照常能看。到截止时间还没恢复的话，会照常自动结束。'
    : '恢复后范围内的人又能接着投。'
  try {
    try {
      await ElMessageBox.confirm(`${tip}确定${locking ? '暂停' : '恢复'}「${row.title}」吗？`,
        locking ? '暂停投票' : '恢复投票',
        { type: 'warning', confirmButtonText: locking ? '暂停' : '恢复', cancelButtonText: '取消' }
      )
    } catch {
      return // 点了取消
    }
    await (locking ? lockPoll : unlockPoll)(row.id)
    ElMessage.success(locking ? '已暂停' : '已恢复')
    fetchList()
    if (resultVisible.value && resultPoll.value.id === row.id) {
      await refreshResult()
      // startPolling 不在 refreshResult 里，所以这里得自己管一次：暂停期间票数不会
      // 再变，让定时器空转纯属白发请求；解锁了票数又能变，照 handleClose 的反面接上
      if (locking) stopPolling()
      else startPolling()
    }
  } catch (e) {
    ElMessage.error(errText(e, locking ? '暂停失败' : '恢复失败'))
  } finally {
    done()
  }
}

/** 和签到一样：点一下就延 5 分钟，不弹确认 */
async function handleExtend(row) {
  try {
    await extendPoll(row.id)
    ElMessage.success('已延长5分钟')
    fetchList()
    if (resultVisible.value && resultPoll.value.id === row.id) await refreshResult()
  } catch (e) {
    ElMessage.error(errText(e, '延长失败'))
  }
}

async function handleClose(row) {
  const done = beginActing(`close-${row.id}`)
  if (!done) return
  try {
    try {
      await ElMessageBox.confirm(
        '结束后不能再投，结果会先进入待发布；发布后参与人才能看到。确定现在结束吗？',
        '立即结束',
        { type: 'warning', confirmButtonText: '结束投票', cancelButtonText: '取消' }
      )
    } catch {
      return
    }
    const res = await closePoll(row.id)
    ElMessage.success(`已结束，共 ${res.voted_count} 人投票`)
    fetchList()
    if (resultVisible.value && resultPoll.value.id === row.id) {
      stopPolling() // 结束了票数不会再变，不用再轮询
      await refreshResult()
    }
  } catch (e) {
    ElMessage.error(errText(e, '结束失败'))
  } finally {
    done()
  }
}

async function handlePublishResults() {
  publishing.value = true
  try {
    await publishPollResults(resultPoll.value.id)
    ElMessage.success('结果已发布')
    await refreshResult()
    fetchList()
  } catch (e) {
    ElMessage.error(errText(e, '发布失败'))
  } finally {
    publishing.value = false
  }
}

async function handleExportBallots() {
  exportingBallot.value = true
  try {
    const blob = await downloadBallotPdf(resultPoll.value.id)
    saveBlob(blob, `${resultPoll.value.title || '选票'}_选票.zip`)
    ElMessage.success('已导出选票')
  } catch (e) {
    ElMessage.error(errText(e, '导出失败'))
  } finally {
    exportingBallot.value = false
  }
}

/** 打开空白选票预览：现场打印发下去手填，页脚不带「第x张/共y张」那行 */
function openBlankBallot() {
  const base = `/api/polls/${resultPoll.value.id}/ballots/blank.pdf`
  pdfViewer.url = base
  pdfViewer.downloadUrl = `${base}?download=1`
  pdfViewer.fileName = `${resultPoll.value.title || '选票'}_空白选票.pdf`
  pdfViewer.title = '空白选票'
  pdfViewer.visible = true
}

async function openReportDialog() {
  // 应到/实到先按名单人数填上（最常见的是一人不少），实际人数由现场改
  const total = ballotResult.value?.target_count ?? 0
  reportCheckinOpen.value = false
  reportDialog.value = {
    open: true,
    title: '计票报告',
    expected: total,
    present: total,
    checkinId: '',
    supervisor: '',
    counter: ''
  }
  // 域外账号不在投票名单里，得单独拉一次。拉不到就只剩「本场表决人」那一组，
  // 不影响填人数和生成 —— 不因为它把整个弹窗卡住
  try {
    reportSigners.value = await getBallotReportSigners(resultPoll.value.id)
  } catch {
    reportSigners.value = []
  }
  loadReportAttendances()
}

/**
 * 拉投票前后 3 天内的签到 / 点名场次
 *
 * 后端只回已结算的：签到没结算就没有考勤明细，说不出实到人数。实到少于已收回
 * 选票的场次也会回来，但带 usable=false，下拉里置灰 —— 报告上「实到会」同时
 * 就是「发出选票」，收回的票比到的人多，纸面立刻自相矛盾。
 */
async function loadReportAttendances() {
  reportCheckinLoading.value = true
  try {
    const data = await getTallyAttendances(resultPoll.value.id)
    reportCheckins.value = (data?.items || []).map((row) => ({
      ...row,
      label: `${row.title}（${row.at}，到 ${row.present} / 应到 ${row.expected}）${row.usable ? '' : '· 不可选'}`
    }))
  } catch {
    reportCheckins.value = []
  } finally {
    reportCheckinLoading.value = false
  }
}

/** 全员到会：应到、实到都按有表决权的人数填上 */
function fillAllPresent() {
  const total = ballotResult.value?.target_count ?? 0
  applyReportNumbers(total, total)
  // 换成按全员填了，把还开着的场次下拉收起：留着它，下一次点「关联签到」只是
  // 把它关掉，看着同样像按钮失灵
  reportCheckinOpen.value = false
  reportDialog.value.checkinId = ''
}

/** 关联签到：展开下拉，选一场已结算的签到/点名，把人数填进输入框 */
function toggleCheckinPicker() {
  reportCheckinOpen.value = !reportCheckinOpen.value
  if (!reportCheckinOpen.value) return
  // 每次展开都从空开始：留着上次的选中值，再选同一场时 @change 不触发（值没变），
  // 看着就像这个按钮失灵 —— 先点过「全员到会」再点回来最容易撞上
  reportDialog.value.checkinId = ''
  loadReportAttendances()
}

/** 选中一场签到/点名：应到取该场应签到人数，实到取其中「到」的人数 */
function applyReportCheckin(recordId) {
  const row = reportCheckins.value.find((item) => item.record_id === recordId)
  if (!row) return
  if (!row.usable) {
    // 理论上选不到（下拉已置灰），挡住手改数据/接口放水的情况
    ElMessage.warning(row.reason || '这场签到的到会人数少于已收回的选票')
    return
  }
  applyReportNumbers(row.expected, row.present)
  reportCheckinOpen.value = false
}

/**
 * 落数并守住两条硬规则
 *
 * 1. 实到 ≤ 应到（到会率不可能超过 100%）
 * 2. 实到 ≥ 已收回选票（一人一票，收回的票不可能比到场的人多）
 *
 * 应到本身比收回票还小时，跟着抬到收回票数 —— 否则两条规则没法同时成立。
 */
function applyReportNumbers(expected, present) {
  const d = reportDialog.value
  const received = ballotResult.value?.total_submissions ?? 0
  const exp = Math.max(Number(expected) || 0, received)
  const pre = Math.min(Math.max(Number(present) || 0, received), exp)
  d.expected = exp
  d.present = pre
  if (pre > (Number(present) || 0)) {
    ElMessage.warning(`这场「到」${present} 人，少于已收回的 ${received} 张选票，实到按 ${pre} 人计`)
  }
}

// 应到被改小时实到跟着收：到会率封顶 100%
watch(
  () => reportDialog.value.expected,
  (expected) => {
    const d = reportDialog.value
    if (d.present > expected) d.present = expected
  }
)

/** 计票报告的文件名：首次生成和后续下载必须用同一套
 *
 * 之前首次用「报告标题_投票标题.pdf」、后续下载用「计票报告_投票标题.pdf」，
 * 同一份报告从两个入口存下来会像两份。文件名统一按后者，报告标题只印在纸面上。
 */
function reportFileName() {
  // 和选票包一个命名格式：「{标题}_{类型}」，同一场选举的几个文件挨着排
  return `${resultPoll.value.title || '投票'}_计票报告.pdf`
}

async function handleGenerateReport() {
  const d = reportDialog.value
  const received = ballotResult.value?.total_submissions ?? 0
  if (d.present > d.expected) {
    ElMessage.warning('实到会人数不能多于应到会人数')
    return
  }
  if (d.present < received) {
    ElMessage.warning(`已收回 ${received} 张选票，实到会人数不能少于这个数`)
    return
  }
  // 到会率不到五分之四（惯例按 80% 说）：这场会按选举条例未必算数，但纸面报告
  // 现场仍可能要出（补选、特殊情况），所以只提示不拦 —— 让操作人看一眼数字再决定。
  // 应到会填 0 时算不出比例，不提示（继续走后面已有的校验）
  if (d.expected > 0 && (d.present / d.expected) * 100 < 80) {
    const rate = ((d.present / d.expected) * 100).toFixed(1)
    try {
      await ElMessageBox.confirm(
        `本次到会率 ${rate}%，未达惯例 80%，结果可能不具备效力，确认仍要生成？`,
        '到会率偏低',
        { type: 'warning', confirmButtonText: '仍要生成', cancelButtonText: '返回修改' }
      )
    } catch {
      return
    }
  }
  reporting.value = true
  try {
    await prepareBallotReport(resultPoll.value.id, {
      title: (d.title || '').trim() || '计票报告',
      attendees_expected: d.expected,
      attendees_present: d.present,
      supervisor_no: d.supervisor || '',
      counter_no: d.counter || ''
    })
    d.open = false
    openReportViewer()
    ElMessage.success('计票报告已生成')
  } catch (e) {
    ElMessage.error(errText(e, '生成计票报告失败'))
  } finally {
    reporting.value = false
  }
  // 重新拉一次让按钮从「生成」切成「下载」。放在 try 外面：报告已经生成了，
  // 刷新失败不能报成「生成失败」，下次打开结果页照样能看到状态
  try {
    ballotResult.value = await getBallotResult(resultPoll.value.id)
  } catch {
    // 拉不到就不动，按钮下次打开时再校正
  }
}

function openReportViewer() {
  const base = `/api/polls/${resultPoll.value.id}/ballot-report`
  pdfViewer.url = base
  pdfViewer.downloadUrl = `${base}?download=1`
  pdfViewer.fileName = reportFileName()
  pdfViewer.title = '计票报告'
  pdfViewer.visible = true
}

async function handleDelete(row) {
  // 已投人数只有看得到结果的人（发起人/管理员）才有值，而能删的正是他们
  const extra = row.voted_count
    ? `已有 ${row.voted_count} 人投票，这些作答会跟着一起删掉，不可恢复。`
    : '删除后不可恢复。'
  try {
    await ElMessageBox.confirm(`${extra}确定删除「${row.title}」吗？`, '删除确认', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await deletePoll(row.id)
    ElMessage.success('已删除')
    if (resultVisible.value && resultPoll.value.id === row.id) resultVisible.value = false
    fetchList()
  } catch (e) {
    ElMessage.error(errText(e, '删除失败'))
  }
}

/** 站内信里的旧「新投票」深链会带 ?id=：查到 token 后跳到统一的分享页
 *  （照 StudentList.vue 读 route.query.open 的做法） */
async function openFromQuery() {
  const manageId = Number(route.query.manage)
  if (manageId) {
    if (route.query.tab !== 'vote') {
      await collectRef.value?.openManagement(manageId)
    } else {
      try {
        const item = await getPoll(manageId)
        if (!item.can_manage) {
          ElMessage.warning('当前账号无权管理这场投票')
          return
        }
        await openDetail(item, 'roster')
      } catch (error) {
        ElMessage.error(errText(error, '投票不存在或无权查看'))
      }
    }
    return
  }
  const id = Number(route.query.id)
  if (!id) return
  try {
    const detail = await getPoll(id)
    if (detail.share_token) {
      // replace 不新增历史记录：返回时回到消息列表，而不是绕回这个中转地址
      router.replace({ name: 'SharePage', params: { kind: 'vote', token: detail.share_token } })
    } else {
      resultPoll.value = detail
      await loadResult(id, detail.can_manage ? 'roster' : 'tally')
    }
  } catch (e) {
    // 后端对「已删除」和「无权查看」统一回 404，所以提示语也按同一口径中性写。
    // 不能完全静默：点通知进来却停在列表页，用户只会以为通知点错了。
    if (e?.response?.status === 404) {
      ElMessage.warning('这场投票不存在或你无权查看')
    }
  }
}

onMounted(async () => {
  await fetchList()
  openFromQuery()
})

// Tab 写进地址；切回投票时顺手刷新，收集面板自己管自己的数据
watch(activeTab, (tab) => {
  const query = { ...route.query }
  if (tab === 'vote') query.tab = 'vote'
  else delete query.tab
  router.replace({ query })
  if (tab === 'vote') fetchList()
  else collectRef.value?.refresh()
})

onUnmounted(stopPolling)
onUnmounted(clearPollShareMeta)

// 结果弹窗和分享弹窗都关掉后，标题和 OG 回到列表页
watch(
  [resultVisible, shareVisible],
  ([result, share]) => {
    if (!result && !share) clearPollShareMeta()
  }
)
</script>

<style scoped>
.vote {
  /* 水印的定位基准：水印铺满整个投票页 */
  position: relative;
}

/* 标题和「发起投票」同一行 */
.vt-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 16px;
}

.vt-head .page-title {
  margin-bottom: 0;
}

/* Tab 栏自带下边距，去掉标题与标签之间多出来的一截 */
.vt-tabs :deep(.el-tabs__header) {
  margin-bottom: 14px;
}

.vt-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.vt-filter {
  margin-bottom: 0; /* el-form 自带下边距，留着会把下面的表格顶远 */
}

/* 手机上控件占满整行，标签挪到左边跟控件并排，别一行标签一行控件 */
@media (max-width: 768px) {
  .vt-filter {
    width: 100%;
  }

  .vt-filter :deep(.el-form-item) {
    display: flex;
    width: 100%;
    margin-right: 0;
    margin-bottom: 10px;
  }

  .vt-filter :deep(.el-form-item__label) {
    width: 44px;
    padding-right: 8px;
    flex-shrink: 0;
    justify-content: flex-start;
  }

  .vt-filter :deep(.el-form-item__content) {
    flex: 1;
    min-width: 0;
  }

  .vt-filter :deep(.el-input),
  .vt-filter :deep(.el-select) {
    width: 100% !important;
  }
}

.vt-title {
  display: flex;
  align-items: center;
  gap: 8px;
}

.vt-sub {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  line-height: 1.6;
}

/* 到会率：和输入框同一行，跟着数字变 */
.vt-rate {
  font-variant-numeric: tabular-nums;
  color: var(--el-text-color-regular);
}

/* 两个填充按钮挨着放，别各占一行 */
.vt-quick {
  display: flex;
  gap: 8px;
}

.vt-warn {
  color: var(--el-color-warning);
}

/* 「实时预览」和管理下拉并排，两者的行高不同，用 flex 居中对齐 */
.vt-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}

.vt-actions :deep(.el-button) {
  margin-left: 0;
}

.vt-pager {
  margin-top: 14px;
  justify-content: flex-end;
}

/* 应当选的候选人：结果定局后最该先看到的东西，摆在票数表格上面 */
.vt-elected {
  margin-bottom: 14px;
  padding: 10px 12px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  background: var(--el-color-success-light-9);
}

.vt-elected-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 13px;
  font-weight: 600;
}

.vt-elected-list {
  margin: 6px 0 0;
  padding-left: 0;
  list-style: none;
}

.vt-elected-list li {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  font-size: 13px;
  line-height: 1.9;
}

/* 并列溢出的人带一个小标签：分组整组都标，别让人以为没标的那几个稳赢 */
.vt-elected-tie {
  margin-left: 6px;
  padding: 0 4px;
  border: 1px solid var(--el-color-warning);
  border-radius: 3px;
  font-size: 11px;
  line-height: 1.5;
  color: var(--el-color-warning);
}

/* 末位并列、同意率不过半这两类都在这行，醒目但不用红 */
.vt-elected-warn {
  margin: 6px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-color-warning);
}

/* 标题行：标题 + 倒计时圆圈。右侧留出关闭按钮的位置 */
.vt-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1;
  min-width: 0;
  padding-right: 28px;
}

/* 标题过长就省略，别把圆环和关闭按钮挤出去 */
.vt-head-title {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 倒计时圆环：数字压在中间，绿色描边每秒退一格，退完刷一轮再满上 */
.vt-timer {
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

.vt-timer-ring {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  /* 从 12 点开始退，不然起点在 3 点方向看着别扭 */
  transform: rotate(-90deg);
}

.vt-timer-track {
  fill: none;
  stroke: var(--el-border-color-lighter);
  stroke-width: 3;
}

.vt-timer-bar {
  fill: none;
  stroke: var(--el-color-success);
  stroke-width: 3;
  stroke-linecap: round;
  /* 每秒走一格是跳变，补一段过渡才像进度条在退 */
  transition: stroke-dashoffset 1s linear;
}

/* 刷新后环直接满上，不走那 1 秒的「长回去」过程 */
.vt-timer-bar--jump {
  transition: none;
}

.vt-timer-num {
  position: relative;
  font-size: 11px;
  line-height: 24px;
}

.vt-timer:hover .vt-timer-bar {
  stroke: var(--el-color-success-dark-2);
}

.vt-timer:hover .vt-timer-num {
  color: var(--el-color-success-dark-2);
}

/* 弹窗里的长内容限高滚动 */
.vt-body {
  max-height: 60vh;
  overflow-y: auto;
  padding-right: 6px;
}

.vt-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.vt-hint {
  margin: 0 0 12px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  line-height: 1.6;
}

/* 说明那行很长，排序按钮跟它并排、靠右，免得单独再占一行 */
.vt-tally-head {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}

.vt-tally-head .vt-hint {
  flex: 1;
}

/* 表格下面那排按钮：导出选票、计票报告、空白票，后面跟一句状态说明 */
.vt-tally-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}

/* 间距交给 gap，否则元素默认的 margin-left 叠在上面，变成双倍 */
.vt-tally-actions .el-button + .el-button {
  margin-left: 0;
}

/* 手机上三个按钮平分一行；字挤不下就整行换一个，别缩成竖条 */
@media (max-width: 768px) {
  .vt-tally-actions {
    gap: 6px;
  }

  .vt-tally-actions .el-button {
    flex: 1 1 0;
    min-width: 0;
    padding-left: 6px;
    padding-right: 6px;
  }
}

.vt-tally-actions .vt-sub {
  flex: 1;
  text-align: right;
}

.vt-rq {
  margin-bottom: 16px;
}

.vt-q-title {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 8px;
  font-weight: 600;
}

.vt-opt {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 6px;
}

.vt-opt-name {
  width: 190px;
  flex: none;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 字母单占一格定宽。
   字母是比例字形，「I.」只有两三个像素宽、「M.」有十几个，而字母和选项名本来是
   同一条行内文本 —— 名字的起点就跟着「这行的字母多宽」左右跳（一列十六行看过去
   就是歪的）。钉住这一格的宽度，名字才落在同一列上（和出卷弹窗的 .pc-opt-label 一个路子）。 */
.vt-opt-letter {
  display: inline-block;
  min-width: 1.5em;
}

/* 截止时间整串不折行：默认在「日期 时间」的空格处折，「11:26」会被拆成两行 */
.vt-time {
  white-space: nowrap;
}

.vt-bar {
  flex: 1;
}

.vt-opt-num {
  width: 52px;
  flex: none;
  text-align: right;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.vt-roster-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.vt-roster-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
</style>
