<template>
  <div class="page-card">
    <h3 class="page-title">系统管理</h3>

    <el-tabs v-model="activeTab" @tab-change="handleTabChange">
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
      <!-- ============ 个人空间下发 ============ -->
      <el-tab-pane v-if="archiveEnabled" label="个人空间下发" name="personalPush">
        <div class="push-panel">
          <div class="tip push-intro">
            向所选账号的个人空间单次下发一个文件，默认放到「个人空间/下发文件」；同名文件会被覆盖。
            单次只允许一个文件，大小不超过 50MB。
          </div>

          <el-form label-width="90px" class="push-form">
            <el-form-item label="下发文件">
              <input
                ref="pushFileInputRef"
                type="file"
                style="display: none"
                @change="handlePushFileSelected"
              />
              <div class="push-file-row">
                <el-button @click="choosePushFile">选择文件</el-button>
                <span v-if="pushFile" class="push-file-name">
                  {{ pushFile.name }}（{{ formatPushSize(pushFile.size) }}）
                </span>
                <span v-else class="tip">未选择文件</span>
              </div>
            </el-form-item>

            <el-form-item label="下发对象">
              <div class="push-target-wrap">
                <el-select
                  v-model="pushTargets"
                  multiple
                  filterable
                  collapse-tags
                  collapse-tags-tooltip
                  placeholder="选择要下发到的账号"
                  style="width: 100%"
                >
                  <el-option
                    v-for="u in pushableUsers"
                    :key="u.student_no"
                    :label="`${u.name}（${u.student_no}）${u.is_frozen ? ' [已冻结]' : ''}`"
                    :value="u.student_no"
                    :disabled="u.is_frozen"
                  />
                </el-select>
                <div class="push-target-tools">
                  <el-button link type="primary" size="small" @click="selectAllPushTargets">
                    全选可用账号
                  </el-button>
                  <el-button link type="primary" size="small" @click="selectPushTargetsByFilter('committee')">
                    班委
                  </el-button>
                  <el-button link type="primary" size="small" @click="selectPushTargetsByFilter('league')">
                    团员
                  </el-button>
                  <el-button link size="small" @click="pushTargets = []">清空</el-button>
                  <span class="tip">已选 {{ pushTargets.length }} 个账号</span>
                </div>
              </div>
            </el-form-item>

            <el-form-item label="目标目录">
              <el-input v-model="pushTargetDir" placeholder="下发文件">
                <template #prepend>/个人空间/</template>
              </el-input>
              <div class="tip">
                支持 A/B 多层目录；不存在的目录会自动创建，已有目录不会被清空，只覆盖目标目录里的同名文件。
              </div>
            </el-form-item>

            <el-form-item label="通知">
              <el-checkbox v-model="pushNotify">下发后发送通知</el-checkbox>
            </el-form-item>

            <el-form-item>
              <el-button
                type="primary"
                :loading="pushing"
                :disabled="!pushFile || !pushTargets.length"
                @click="submitPersonalPush"
              >
                下发文件{{ pushing && pushProgress ? ` ${pushProgress}%` : '' }}
              </el-button>
            </el-form-item>
          </el-form>

          <el-alert
            v-if="pushResult"
            :type="pushResult.failure_count ? 'warning' : 'success'"
            :closable="false"
            show-icon
            class="push-result"
          >
            <template #title>
              {{ pushResult.failure_count ? '部分账号下发失败' : '下发完成' }}：
              成功 {{ pushResult.success_count }} 人，失败 {{ pushResult.failure_count }} 人
            </template>
            <div v-if="pushResult.failure_count" class="push-failures">
              <div v-for="item in pushResult.results.filter((r) => !r.success)" :key="item.student_no">
                {{ item.name || item.student_no }}（{{ item.student_no }}）：{{ item.error }}
              </div>
            </div>
          </el-alert>

          <div class="push-history-head">
            <span>下发留样</span>
            <span class="group-count">{{ personalPushes.length }} 条</span>
            <el-button size="small" class="push-refresh" :loading="loadingPushes" @click="fetchPersonalPushes">
              <el-icon><Refresh /></el-icon>
            </el-button>
          </div>
          <el-table
            v-loading="loadingPushes"
            :data="personalPushes"
            stripe
            border
            style="width: 100%"
            empty-text="还没有下发记录"
          >
            <el-table-column prop="filename" label="留样文件" min-width="180" show-overflow-tooltip align="left" />
            <el-table-column label="目标目录" width="150" align="center">
              <template #default="{ row }">/个人空间/{{ row.target_dir }}</template>
            </el-table-column>
            <el-table-column label="下发时间" width="160" align="center">
              <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
            </el-table-column>
            <el-table-column label="操作人" width="110" align="center">
              <template #default="{ row }">{{ row.created_by_name || row.created_by_no }}</template>
            </el-table-column>
            <el-table-column label="结果" width="130" align="center">
              <template #default="{ row }">
                成功 {{ row.success_count }} / 失败 {{ row.failure_count }}
              </template>
            </el-table-column>
            <el-table-column label="通知" width="80" align="center">
              <template #default="{ row }">{{ row.notified ? '已发' : '未发' }}</template>
            </el-table-column>
            <el-table-column label="操作" width="100" align="center">
              <template #default="{ row }">
                <el-button size="small" @click="downloadPushSample(row)">下载留样</el-button>
              </template>
            </el-table-column>
          </el-table>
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
                每天 08:00 后由服务端自动发送，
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
              控制「关于班级」页是否显示「班委成员」这张表；下面的箭头调整的是显示顺序。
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
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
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
  listResources,
  uploadResource,
  updateResource,
  reorderResourceCategories,
  reorderResources,
  deleteResource,
  listResourceShares,
  revokeResourceShare,
  listPersonalPushes,
  pushPersonalFile,
  getAboutConfig,
  saveAboutConfig,
  getWeatherBanner,
  saveWeatherBanner
} from '@/api/admin'
import {
  getBirthdaySettings,
  saveBirthdaySettings,
  testBirthdayNotify
} from '@/api/birthday'
import { ROLE_LABELS, rankOf } from '@/utils/roles'
import { formatDate, formatDateTime } from '@/utils/format'
import { useIsMobile } from '@/composables/useIsMobile'
import WeatherRuleForm from '@/components/WeatherRuleForm.vue'
import MapPicker from '@/components/MapPicker.vue'
import AccountEventTag from '@/components/AccountEventTag.vue'
import { hasAmap } from '@/utils/amap'
import { downloadFile, blobErrorDetail } from '@/utils/download'
import { useUserStore } from '@/store/user'

// 手机上操作列只直显这一个按钮，其余收进「更多」下拉。想换直显项改这里一个词
const MOBILE_PRIMARY = '重置密码'

const userStore = useUserStore()
const activeTab = ref('users')
const archiveEnabled = computed(() => userStore.info?.archive_enabled !== false)
const isMobile = useIsMobile()
const compactOps = useIsMobile(1100)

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
/** 令牌权限的徽标：和「我的信息 → 访问令牌」那页保持同一套说法 */
function scopeTagOf(scope) {
  return {
    student: { text: '仅本人', type: 'info' },
    committee: { text: '班委', type: 'warning' },
    admin: { text: '管理员', type: 'danger' }
  }[scope] || { text: scope, type: 'info' }
}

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
const resources = ref([])
const loadingResources = ref(false)
// 资料分享外链：创建在「资料下载」页，这里只管看和吊销
const resourceShares = ref([])
const loadingResourceShares = ref(false)

// 个人空间下发：单个文件发给若干账号，留样保留可下载
const pushFileInputRef = ref(null)
const pushFile = ref(null)
const pushTargets = ref([])
const pushTargetDir = ref('下发文件')
const pushNotify = ref(true)
const pushing = ref(false)
const pushProgress = ref(0)
const pushResult = ref(null)
const personalPushes = ref([])
const loadingPushes = ref(false)
const pushableUsers = computed(() => users.value.filter((u) => !u.is_bootstrap))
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

// ---------- 个人空间下发 ----------
function formatPushSize(bytes) {
  if (!bytes && bytes !== 0) return ''
  if (bytes < 1024) return `${bytes} B`
  const kb = bytes / 1024
  if (kb < 1024) return `${kb.toFixed(1)} KB`
  return `${(kb / 1024).toFixed(1)} MB`
}

function choosePushFile() {
  pushFileInputRef.value?.click()
}

function handlePushFileSelected(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  if (file.size > 50 * 1024 * 1024) {
    ElMessage.error('文件不能超过 50MB')
    return
  }
  pushFile.value = file
  pushResult.value = null
}

function selectAllPushTargets() {
  pushTargets.value = pushableUsers.value
    .filter((u) => !u.is_frozen)
    .map((u) => u.student_no)
}

function selectPushTargetsByFilter(kind) {
  const available = pushableUsers.value.filter((u) => !u.is_frozen)
  const matched = kind === 'committee'
    ? available.filter((u) => rankOf(u.role) >= rankOf('committee'))
    : available.filter((u) => u.is_league_member)
  pushTargets.value = [...new Set([
    ...pushTargets.value,
    ...matched.map((u) => u.student_no),
  ])]
}

async function submitPersonalPush() {
  if (!pushFile.value) {
    ElMessage.warning('请选择要下发的文件')
    return
  }
  if (!pushTargets.value.length) {
    ElMessage.warning('请选择至少一个下发对象')
    return
  }
  const dir = pushTargetDir.value.trim().replace(/^\/+|\/+$/g, '') || '下发文件'
  const formData = new FormData()
  formData.append('file', pushFile.value)
  formData.append('targets', JSON.stringify(pushTargets.value))
  formData.append('target_dir', dir)
  formData.append('notify', pushNotify.value ? 'true' : 'false')
  pushing.value = true
  pushProgress.value = 0
  pushResult.value = null
  try {
    pushResult.value = await pushPersonalFile(formData, (loaded, total) => {
      pushProgress.value = total ? Math.round((loaded / total) * 100) : 0
    })
    const { success_count: ok, failure_count: bad } = pushResult.value
    if (bad) {
      ElMessage.warning(`下发完成：成功 ${ok} 人，失败 ${bad} 人`)
    } else {
      ElMessage.success(`已下发到 ${ok} 个账号`)
    }
    pushFile.value = null
    await fetchPersonalPushes()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '下发失败')
  } finally {
    pushing.value = false
  }
}

async function fetchPersonalPushes() {
  loadingPushes.value = true
  try {
    personalPushes.value = await listPersonalPushes()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '下发留样加载失败')
  } finally {
    loadingPushes.value = false
  }
}

async function downloadPushSample(row) {
  try {
    await downloadFile(row.download_url, row.filename)
  } catch (e) {
    ElMessage.error(await blobErrorDetail(e, '下载留样失败'))
  }
}

/** 切到某个 tab 才拉它的数据（各 tab 懒加载，进页面只取最常用的两路） */
function handleTabChange(name) {
  if (name === 'birthday' && !birthdayLoaded.value) fetchBirthdaySettings()
  if (name === 'about' && !aboutLoaded.value) fetchAboutConfig()
  if (name === 'weather' && !weatherBannerLoaded.value) fetchWeatherBanner()
  if (name === 'personalPush' && archiveEnabled.value && !loadingPushes.value) fetchPersonalPushes()
}

onMounted(() => {
  fetchUsers()
  fetchResources()
  fetchResourceShares()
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

.rate-dim {
  margin-left: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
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

/* ---------- 个人空间下发 ---------- */
.push-intro {
  margin: 0 0 16px;
  line-height: 1.7;
}

.push-form .tip {
  margin: 4px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}

.push-file-row,
.push-target-wrap {
  width: 100%;
}

.push-file-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.push-file-name {
  font-size: 13px;
  color: var(--el-text-color-primary);
  word-break: break-all;
}

.push-target-tools {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 6px;
}

.push-target-tools .tip {
  margin: 0;
}

.push-result {
  margin: 4px 0 18px;
}

.push-failures {
  margin-top: 6px;
  font-size: 13px;
  line-height: 1.7;
}

.push-history-head {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 18px 0 10px;
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.push-refresh {
  margin-left: auto;
}
</style>
