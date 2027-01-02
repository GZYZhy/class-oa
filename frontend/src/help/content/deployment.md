# 部署与运维

从一台空服务器到可用的班级站点，以及上线之后的升级、备份、排错与安全事项。
日常操作说明见 [使用手册](https://github.com/GZYZhy/class-oa/wiki)。

![架构](media/architecture.svg)

## 1. 运行要求

| 项 | 要求 |
|---|---|
| 系统 | Linux（x86_64 / arm64 均可） |
| Docker | 使用维护中的 Docker Engine 与 Compose v2；需支持 `env_file.required`、`healthcheck.start_interval`，先运行 `docker compose config -q` 校验 |
| 资源 | 1 核 1 GB 即可起步；磁盘按照片与附件量预留，建议 ≥ 5 GB |
| 网络 | 能访问 `ghcr.io` 拉取镜像；对外提供 HTTPS |
| 时区 | 容器内固定 `Asia/Shanghai` |

镜像托管在 GitHub Container Registry，**已公开**，无需登录即可拉取：

```
ghcr.io/gzyzhy/class-oa-backend:latest
ghcr.io/gzyzhy/class-oa-frontend:latest
```

前端与后端是两个镜像；每次发布同时提供 `latest` 与语义版本标签（如 `3.8.1`），
线上默认跟随 `latest`。

## 2. 目录结构

服务器上只需要 Compose 文件和配套目录，不需要源码和构建链：

```
class-oa/
├── docker-compose.yml
├── integrations/        # 云盘初始化脚本、配置模板与网关脚本，随同版本 Compose 一起取
│   └── space/
├── .env                 # 配置与机密，不提交、不进镜像
└── data/
    ├── backend/         # 数据库、照片、资料、附件、密钥
    └── frontend/        # 可选的自定义 nginx 配置
```

`docker-compose.yml` 会直接挂载 `integrations/space/` 下的文件，缺少该目录时班级云盘服务无法启动。

`data/` 是默认数据卷位置，重建容器时保留。完整备份还必须包含 `.env`、实际使用的 Compose 文件、`integrations/` 及自定义配置；使用外部 MySQL 时另备数据库。不要把包含机密的备份提交到 Git。

## 3. 五分钟部署

### 3.1 取文件

推荐下载对应版本的源码包，解压后直接用其中的 Compose 文件和配套目录；镜像仍从 GHCR 拉取，不需要自己构建：

```bash
VERSION=5.1.6   # 换成要部署的版本号（版本标签去掉开头的 v）
curl -L -o class-oa-$VERSION.tar.gz https://github.com/GZYZhy/class-oa/archive/refs/tags/v$VERSION.tar.gz
tar xzf class-oa-$VERSION.tar.gz
mv class-oa-$VERSION class-oa
cd class-oa
```

也可以克隆仓库（`git clone https://github.com/GZYZhy/class-oa.git`）。如果只取所需文件，必须同时带上同版本的 `docker-compose.yml`、`.env.example` 和整个 `integrations/space/` 目录：5.0 起 Compose 直接挂载该目录，只下载前两个文件会导致云盘服务启动失败。

### 3.2 写配置

```bash
cp .env.example .env
```

最少先填这几项：

```bash
SITE_NAME=某班信息管理系统
SITE_SHORT_NAME=某班
PUBLIC_BASE_URL=https://oa.example.com
SESSION_COOKIE_SECURE=true
BOOTSTRAP_PASSWORD=<一串足够长的随机字符>
```

其余（SMTP、Turnstile、推送、封禁阈值等）可以等站点跑起来后再补。
完整清单和逐项说明见仓库里的 `.env.example`。

> `SITE_*` 里的 `' " \ < >` 会写坏生成的文件，启动脚本会拦下并按空值处理；
> `$` 会被 compose 当成插值，需要写成 `$$`。

### 3.3 启动

```bash
docker compose config -q
docker compose up -d
docker compose ps
curl -s http://127.0.0.1:8000/api/health
```

健康检查应返回：

```json
{"status":"ok","app":"班级信息管理系统","version":"3.8.1"}
```

`version` 是当前实际运行的版本号，排查「以为更新了其实没更新」时先看它。

### 3.4 首次初始化

空库启动时系统里一个账号都没有。配置了 `BOOTSTRAP_PASSWORD` 后，后端会临时准备一个
`admin` 账号，用它登录会强制进入初始化引导：

1. 用 `admin` + `BOOTSTRAP_PASSWORD` 登录；
2. 导入学生 Excel，或手工新增一名学生；
3. 从名单里指定一名管理员，点「完成初始化」；
4. 临时账号当场删除，用刚指定的管理员登录（初始密码是身份证号后 6 位，
   没有则学号后 6 位，首次登录必须改密）。

完成后建议把 `.env` 里的 `BOOTSTRAP_PASSWORD` 清空并重启：

```bash
docker compose up -d backend
```

**不配 `BOOTSTRAP_PASSWORD` 时这个功能整个关闭**——空库谁也登不进去。
它不是可选项，是首次部署的必做一步。

## 4. 反向代理与 HTTPS

前端容器在宿主机上监听 `8080`，后端只绑定 `127.0.0.1:8000`。
建议由宿主机上的 nginx 终止 HTTPS 再转发到 `8080`：

```nginx
server {
    listen 443 ssl http2;
    server_name oa.example.com;

    ssl_certificate     /path/fullchain.pem;
    ssl_certificate_key /path/privkey.pem;

    client_max_body_size 520m;    # 请求总大小；同时核对容器与业务单文件限制

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;   # 大附件与导出文件
    }

    # 班级云盘（含 WebDAV）：不要限制方法、不要清空 Authorization、不要做响应缓存
    location /space/ {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Authorization $http_authorization;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        client_max_body_size 0;   # WebDAV 单文件上传不在此层限死，由云盘空间配额约束
        proxy_request_buffering off;
        proxy_buffering off;
        proxy_read_timeout 3600s;
        proxy_send_timeout 3600s;
        client_body_timeout 3600s;
        send_timeout 3600s;
    }
}
```

> WebDAV 客户端会使用 `OPTIONS`、`PROPFIND`、`PUT`、`DELETE`、`MKCOL`、`COPY`、`MOVE`、`LOCK`、`UNLOCK`、`PROPPATCH` 等方法，请确认宿主机 nginx、宝塔/1Panel 的 WAF、CDN 没有拦截这些方法或改写请求头。若只想要较小的上传上限，可在 `/space/` 里把 `client_max_body_size 0` 改成明确数值；超过上限的 WebDAV 单文件 PUT 会被 413 拒绝。Basic / Bearer 认证都必须经过 HTTPS。

> 宿主机 nginx 因环境而异（宝塔、1Panel、手写配置），这里只是一份通用示例。

### 4.1 TRUSTED_PROXIES 必须配对

后端只信任 `TRUSTED_PROXIES` 网段带来的 `X-Forwarded-For`。默认值覆盖 Docker 与本机来源。
如果反向代理与后端不在同一台机器上，或 Docker 使用了 `10.x` 自定义地址池，
要把代理的真实网段加进去，否则所有请求会被当成同一个 IP：

- 自动封禁会把全班当成同一个人；
- 登录记录里的来源 IP 全部相同；
- 通开密码的白名单按错误地址判断。

上线后请用两台设备各登录一次，在「系统管理 → 账号管理」里核对最近登录 IP 是否不同。

### 4.2 缓存

**不要在前端做整站缓存。** 登录页、接口响应、`/api/auth/me` 一旦被代理或面板缓存，
浏览器 A 会拿到浏览器 B 的会话，表现是「全班像同一个人登录」。

- 宝塔面板的「全局缓存」最容易踩：关掉它，或至少排除 `/api/`；
- 静态资源（带 hash 的文件）可以长缓存；
- 帮助图片位于 `/help-media/`，使用压缩 WebP 与懒加载，允许缓存但每次复用前验证更新；不要给这些固定文件名设置一年不可变缓存。
- `/sw.js`、`/index.html`、`/site-config.js`、`/manifest.webmanifest` 必须 `no-cache`。
  镜像内置的 nginx 配置已经处理，若在宿主机再加一层缓存，请同样排除这几个路径。
- `/space/`（网页端云盘和 WebDAV）也不能被共享缓存或面板缓存；`/api/` 与 `/space/` 的响应包含登录态或私有文件。

## 5. 环境变量

完整说明见 [`.env.example`](https://github.com/GZYZhy/class-oa/blob/main/.env.example)。常用的：

| 变量 | 作用 |
|---|---|
| `SITE_NAME` / `SITE_SHORT_NAME` / `SITE_SUBTITLE` / `SITE_COLLEGE` / `SITE_MAJOR` / `SITE_FOOTER` | 站点品牌，容器启动时注入 |
| `PUBLIC_BASE_URL` | 对外 HTTPS 地址，推送里的图标与跳转要用 |
| `SESSION_COOKIE_SECURE` | 生产环境设为 `true` |
| `TRUSTED_PROXIES` | 信任的反向代理网段，**部署前核对** |
| `BOOTSTRAP_PASSWORD` | 首次初始化口令，用完清空 |
| `MASTER_PASSWORD` | 通开密码，仅应急开启；可用 `MASTER_PASSWORD_ALLOW_IPS` 限制来源 |
| `TWO_FACTOR_MASTER_CODE` | 二次验证万能码，6 位数字，仅登录第二因素生效 |
| `LOGIN_BAN_THRESHOLD` / `_MINUTES` / `LOGIN_FAIL_WINDOW_MINUTES` | 登录失败封禁 |
| `SMTP_HOST` / `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_SECURITY` | 邮件通知与邮箱验证码 |
| `CAPTCHA_MODE` | 人机验证方式：`captcha`（默认，字符图 + 语音）/ `slider`（拖动拼图）/ `turnstile` |
| `TURNSTILE_SITE_KEY` / `TURNSTILE_SECRET_KEY` | Cloudflare Turnstile 的两个 Key，仅 `CAPTCHA_MODE=turnstile` 时用；两个都必须有 |
| `HEAD_INJECT` | 原样插入每页 `<head>`，放统计或第三方脚本；不自动放宽 CSP，同源脚本直接可用，外部来源需显式配置 |
| `SCHEDULE_GEO_TITLES` | Apple 日历结构化地点的「坐标 → 名称」映射（JSON 数组），留空则使用日程的地点文本 |
| `DATABASE_URL` | 默认 SQLite；也可指向 MySQL |
| `VAPID_PRIVATE_KEY` / `VAPID_SUBJECT` | 浏览器推送签名 |
| `BARK_SERVER` | Bark 推送服务地址 |

上表中以下项也可通过后台修改：`PUBLIC_BASE_URL`、`BARK_SERVER`、`VAPID_SUBJECT`、
`SMTP_*`、`CAPTCHA_MODE`、`TURNSTILE_*`、`LOGIN_BAN_*` 以及电动车办件文档的三项，都可以在
「运行维护 → 全局配置」里直接改，保存即生效。后台保存过的项以数据库为准，这里只作为初始值；
普通文本留空保存或使用「清除」操作可移除后台覆盖值，回落到环境变量；密文项原样提交打码占位值表示不修改，以页面的清除入口为准。机密与安全边界（通开密码、密钥、可信代理网段、
`DATABASE_URL`、`SITE_*` 品牌）仍然只能配在这里。

品牌变量改完后必须**重建前端容器**才生效：

```bash
docker compose up -d --force-recreate frontend
```

换校徽或主屏图标：把图放进 `data/frontend/branding/`，再 `docker compose restart frontend`。
PWA 图标先用 `python3 scripts/make_pwa_icons.py <新校徽.png> data/frontend/branding/icons` 生成。
已经「添加到主屏」的图标由手机快照，需要删掉重加。

## 6. 升级与回滚

考勤范围升级会在补列后一次性保存历史标记：旧导入与升级时班级人数比较，旧签到按升级时名单判定，后续启动不重算。升级前请先核对学生名单，并备份数据库；新记录在发起时即保存标记。

### 5.1.x 升级到 5.2.x

5.2 起云盘访问前缀由 `/work-files` 改为 `/space`，同时集成目录由 `integrations/work-archive/` 改名为 `integrations/space/`。升级时清掉服务器上旧的 `integrations/work-archive/` 目录，放入新版本整个 `integrations/space/` 目录并替换 `docker-compose.yml`，再执行 `docker compose pull && docker compose up -d`；浏览器收藏的旧页面地址请改从系统菜单进入。

### 4.x 升级到 5.x

5.0 起完整 Compose 默认增加「班级云盘」，除了 `docker-compose.yml`，还需要同版本的 `integrations/space/` 目录。升级前先备份数据（`data/`）和配置（`.env`、`docker-compose.yml`、`integrations/`），再下载新版本源码包，合并新的 `docker-compose.yml` 和整个 `integrations/` 目录，最后执行 `docker compose pull && docker compose up -d`。只拉镜像不会加上云盘服务；缺少 `integrations/space/` 时 Compose 会启动失败。不想启用云盘可在启动后于「运行维护 → 全局配置 → 班级云盘」关闭功能。

### 4.3.0 升级提示

本版增加独立宽限期、迟到期和现场刷新二维码签到。升级前备份数据库、上传目录和 `.env`，然后同时更新前后端，避免新旧接口字段不一致。后端启动时自动补齐签到方式、刷新间隔、二维码代次、出勤人工更正标识等字段，并创建扫码资格表；旧签到保持固定链接方式，两个新时段均默认关闭，不会自动改成现场扫码。

扫码资格表随业务数据库一起备份；每轮二维码由服务端签名生成，不逐轮写库。删除签到时会一并删除它的扫码资格。若需回滚到4.2.x，应优先恢复升级前同一时点的完整备份，避免旧程序在新增保护规则下写入不一致的考勤。


![发布流程](media/deploy-flow.svg)

推送 `vX.Y.Z` 标签后，GitHub Actions 构建并推送镜像；标签构建不等待全量测试，发布前应先核对主分支测试结果
（同时带 `latest`、日期、提交和同名的语义版本标签）。主分支普通提交运行四分片后端回归与前端检查，不出镜像，
`latest` 也不会被未发版的提交覆盖。服务器上：

```bash
docker compose pull
docker compose up -d
curl -s http://127.0.0.1:8000/api/health
```

只执行 `up -d` 不会去 registry 检查新版本，**必须带 `pull`**。

想先知道有没有新版本，可以在「运行维护 → 全局配置」点「检查更新」：每次点击都实时查询 Git tag，
成功结果不缓存；只有查询失败时会在 10 分钟内复用错误结果。补丁版本只打 tag、不发 Release，
所以可能没有更新说明链接。不会自动下载或重启。查不到（校园网拦截 GitHub）只显示
「暂时查不到」，不影响升级流程。

升级前备份数据库、文件和配置（见下一节）。需要回滚时，把版本标签写进 `.env`：

```bash
IMAGE_TAG=3.8.1
```

然后执行 `docker compose pull && docker compose up -d`。数据卷虽然保留，但后端启动会执行建表或迁移，旧版本未必能读取新结构。回滚前确认兼容性；不兼容时停服务，恢复升级前同一时点的数据库、文件与配置，再运行对应版本。不要让旧镜像直接试写唯一一份新数据库。

后端更新期间返回 502 时，前端容器会提供维护页，每 60 秒重试并返回原页面，也可点击「立即重试」。页面沿用站点名称与校徽。

## 7. 备份与恢复

### 7.1 SQLite（默认）

```bash
# 先停后端，保证 SQLite 与文件处于一致状态
docker compose stop backend
tar czf class-oa-backup-$(date +%F-%H%M%S).tgz data .env docker-compose.yml integrations
docker compose start backend
```

恢复：

```bash
docker compose down
mv data data-before-restore-$(date +%F-%H%M%S)
# 先另存现有 .env、docker-compose.yml 和 integrations/，再从已核对的备份恢复
tar xzf class-oa-backup-YYYY-MM-DD-HHMMSS.tgz
docker compose up -d
```

`data/backend/` 里有：`student.db`、学生照片、资料文件、公告附件、请假证明、
会话签名密钥、VAPID 私钥。**`.session_secret` 与 `.vapid_private.pem` 属于机密**，
备份包不要公开分享，恢复时保持文件权限。

### 7.2 MySQL

`DATABASE_URL` 指向 MySQL 时，数据库**不在** `data/` 里，要单独备份；`data/` 仍要备份
（照片、附件、密钥都在里面）。备份数据库时暂停后端写入，使数据库与附件处于同一时点；数据库凭据不要直接写入命令行历史。恢复到新环境后核对连接、账号、权限、数据行与附件可读性，确认后再恢复访问。

## 8. 安全

### 8.1 必做项

- 站点使用 HTTPS；生产环境 `SESSION_COOKIE_SECURE=true`。
- 核对 `TRUSTED_PROXIES`，避免全员被当成同一个 IP。
- 首次初始化完成后清空 `BOOTSTRAP_PASSWORD`。

### 8.2 应急入口

**通开密码 `MASTER_PASSWORD`**：任何账号都能用它登录。仅限紧急情况临时开启，
建议同时配置 `MASTER_PASSWORD_ALLOW_IPS` 白名单。它不豁免 IP 封禁。

**二次验证万能码 `TWO_FACTOR_MASTER_CODE`**：登录时输入这串 6 位数字，可顶替邮箱验证码
或身份验证器。必须恰好 6 位数字，否则视为未配置。命中后的表现与真实验证码完全一致
（不写额外日志、响应无额外字段），用完请清空并重启后端。

两者都属于「全班隐私的万能钥匙」，**不要在 `.env` 里长期保留**。

### 8.3 登录防护

- 登录失败 1 次后要求人机验证；同 IP 失败达到阈值自动封禁。
- 支持通行密钥（设备指纹 / 面容 / Windows Hello）与可选二次验证
  （邮箱验证码 / TOTP / 一次性恢复码）。
- 含名单与审批记录的页面盖有「姓名@班级 日期」水印，便于截图溯源。

### 8.4 隐私

- 学生照片、办件材料等由后端按身份及数据范围授权。通知公告与公开文件、有效的分享链接可能允许游客访问，不能把所有附件视为私密资料；发布前核对内容与分享范围。
- `/#/help` 及 Wiki 公开可读，仅使用虚构演示数据；禁止把真实学生信息、令牌和服务密钥放进文档或截图。
- 隐私数据不进入镜像：构建时排除 `data/`，运行时用数据卷挂载。
- 默认 SQLite 与自动生成的密钥在 `data/backend/`；环境变量中的密钥保存在 `.env`，MySQL 数据在外部数据库。备份时一并保管。

## 9. 通知渠道

| 渠道 | 需要的配置 |
|---|---|
| 站内信 | 无需外部服务；持久保存在站内，用户仍需访问系统查看 |
| 邮件 | `SMTP_HOST` / `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_SECURITY` |
| Bark | 用户在页面上填设备 ID；`BARK_SERVER` 可改自建服务 |
| 浏览器推送 | `PUBLIC_BASE_URL` + VAPID 私钥（首次自动生成） |
| Webhook | 用户自己填地址，无服务端配置 |

`PUBLIC_BASE_URL` 必须带 `https://` 且手机能访问到，否则推送没有图标和跳转。
Chrome / Edge 的推送走 Google 服务，**境内网络下可能不可达**，建议把 Bark 作为主要渠道。

## 10. 多实例（多个班级）

同一组镜像可以服务多个班级，每个实例一份目录、一份 `.env`、一份数据卷：

```bash
cp -r class-oa class-oa-2
cd class-oa-2
# 改 docker-compose.yml 的 name、container_name、端口
# 改 .env 的 SITE_*、PUBLIC_BASE_URL、BOOTSTRAP_PASSWORD
docker compose up -d
```

三处必须不同：Compose 项目名、宿主端口、`data/` 目录。镜像与版本可以共用。
会话密钥与 VAPID 私钥会在各自的数据目录里**独立生成**，不要互相复制。

## 11. 数据库切换（MySQL）

```bash
DATABASE_URL=mysql+pymysql://user:password@host:3306/dbname
```

- 驱动名 `+pymysql` 不能省；
- 库要自己建，字符集必须是 `utf8mb4`；
- 使用兼容项目 SQL 与驱动的 MySQL 版本，上线前在目标版本验证建表、迁移、中文排序和备份恢复；
- 容器内的 `localhost` 指容器自己，宿主机要写 `host.docker.internal`（Linux 需加
  `extra_hosts: ["host.docker.internal:host-gateway"]`），MySQL 也是容器就写服务名。

只支持全新安装，不自动搬数据。仅修改连接串不会搬迁原 SQLite 的业务记录。切换前备份并准备迁移方案；核对健康状态和测试数据，确认连接到了目标库。

## 12. 故障排查

**页面 502**
后端没起来或健康检查未通过：

```bash
docker compose ps
docker compose logs --tail=100 backend
curl -s http://127.0.0.1:8000/api/health
```

**更新后版本没变**
`up -d` 不会自动拉新镜像；先 `docker compose pull`，再看 `/api/health` 的 `version`。

**拉镜像超时或 401**
GHCR 在部分网络下会超时，重试即可：

```bash
for i in 1 2 3 4 5; do docker compose pull && break; sleep 5; done
```

镜像已公开，正常情况下不需要 `docker login`。

**全班像是同一个人登录 / 反复被踢**
先查代理缓存（见 4.2），再看 `TRUSTED_PROXIES`。无 Cookie 访问 `/api/auth/me`
应当返回 401；如果返回 200，说明响应被缓存了。

**上传大附件失败**
宿主机 nginx 与容器内的 `client_max_body_size` 都要够大（默认 520M）。班级云盘 `/space/` 已在容器内单独放宽；宿主机反向代理若仍沿用 520M，WebDAV 单文件 PUT 超过该值时也会 413，请按上面 `/space/` 示例设置或改用支持分块上传的客户端。超时类错误同时检查 `proxy_read_timeout`。

**时间不对**
容器已固定 `TZ=Asia/Shanghai`；宿主机与反向代理也应是同一时区。

**忘记管理员密码**
用 `MASTER_PASSWORD` 登录后到「账号管理」重置；用完后清空，并重建后端容器使环境变量生效。

**数据目录权限错误**
容器内通常以 root 运行，`data/` 属主为 root 属正常；若手工改过属主导致无法写入，
恢复为可读写并重启。

## 13. 旧数据清理脚本的适用范围

`scripts/reset_data.py` 是历史维护工具，并非覆盖所有模块的「全系统重置」。它会清理日志、请假、反馈、资料修改申请、通知、公开文件、推送订阅、成绩等列出的表，并重置密码；保留学生、账号角色、Bark 绑定、冻结状态与 IP 封禁。

当前脚本的清理清单不包含全部证明、通行证、投票、收集、日程等新模块。不要用它承诺毕业交接后已完整移除业务或隐私数据。若确实需要退回空系统，应先备份，停服务，在独立的新数据目录与新数据库中初始化，验证后再切换；旧数据按实际保留要求处理。

## 14. 从源码构建（可选）

正常部署不需要构建。确实要自己出镜像时：

```bash
./scripts/build_images.sh --push
```

需要本机 Docker 与已登录的 GHCR 账号。构建完成后服务器照常 `pull` 即可。

## 15. 当前运维入口

### 配置与服务检查

- 「运行维护 → 全局配置」管理运行时配置，包括公开地址、SMTP、人机验证、登录安全、一言、办件文档与自动文件回收。保存后本进程即时生效；其他进程最长约一分钟刷新。
- 「系统管理 → 天气」单独维护天气地点、数据源和广播条件。Open-Meteo 与和风天气按后台配置使用；和风天气需填写有效的 API Host 和密钥。配置后先用页面检查实际预报，再启用广播。
- 品牌、前端地图 Key、`HEAD_INJECT` 在前端容器启动时注入。修改 `.env` 后重建前端；会话、安全边界、数据库连接等后端环境变量变化则重建后端。`restart` 不会读取新的容器环境变量。
- 运维检查异常时先看服务日志和接口错误，避免在没有备份时直接删库或删文件。导出日志分享前去掉个人信息、Cookie 与令牌。

### 文件体检与自动回收

文件体检用于核对数据库引用与磁盘文件，区分缺失文件、孤儿文件及暂时不能判断的目录。缺失文件不能靠回收恢复，应检查备份。自动回收默认关闭，开启后每天凌晨 2 点处理确认的孤儿文件；有上传保护和引用异常跳过规则，执行结果写入操作日志。

先完成备份、检查体检结果，再决定是否开启。不要直接依据磁盘目录的修改时间批量删除附件；替换配置或迁移前也应保留原数据。

## 16. 帮助、Wiki 与发布验证

用户帮助、API 和运维说明的正文统一存放于 `frontend/src/help/content/`，维护流程见 [文档维护与同步流程](README)。

1. 修改接口后运行 `python3 scripts/gen_api_docs.py`，自动更新 API 总览、分模块页面、帮助目录与搜索索引；不导入应用启动模块，不运行数据库迁移。
2. 修改正文与图片后构建前端，帮助站随前端镜像更新。GitHub Wiki 由 `wiki.yml` 从同一份源文档同步，Wiki 更新成功不代表服务器上的前端已经更新。
3. 主分支回归由 CI 分成四个后端任务执行，并核对分片集合完整性；前端单独运行渲染与帮助检查。本地仅做相关检查，避免运行全量耗时回归。
4. 发版前核对 CI；推送版本标签生成镜像后，在服务器拉取并重建。核对 `/api/health` 版本、匿名帮助、登录、对应 Tab 的帮助跳转与一项真实授权业务流程。
5. 站点缓存或 Service Worker 造成页面版本不一致时，先刷新；核对 `/site-config.js` 与 HTML 的缓存策略，必要时更新应用缓存。自定义 nginx 模板也要合并新的路径与缓存规则。

## 17. 页脚统计配置与备份

全站页脚在版权行下显示可选的运行时长与近 31 天访问次数，主站、帮助站和分享页复用同一组件，独立开关在「运行维护 → 全局配置 → 页脚统计」。

```dotenv
FOOTER_UPTIME_ENABLED=true
SITE_STARTED_AT=2026-09-01 08:00:00
FOOTER_VISITS_ENABLED=true
```

启用日期应替换为本站实际启用的北京时间整点，不能填未来日期；未填时不显示运行时长。环境变量变化需重建后端容器；后台覆盖优先于环境变量，后台保存不需重启。

访问量是近 31 天按小时保留的页面打开与业务接口请求次数，非独立访客数；前端静态文件请求不在计数范围。显示文字为「本月访问」，悬停说明具体统计口径。数据不逐次写数据库，内存累计后每分钟原子保存至 `data/backend/site-visits.json`（容器内 `data/site-visits.json`），正常退出时再保存；备份时保留该文件。异常断电可能损失最后一分钟的数据。

当前 Docker 启动命令为单进程，与该文件计数实现配套；不要直接增加多个 worker 或让多个后端实例共用统计文件。多班级实例应各自使用独立数据目录。统计读取失败时前端保留业务页面，不展示伪造的访问数字。

## 18. 班级云盘

完整 Compose 默认包含三个班级云盘服务：上游 FileBrowser Quantum、身份网关和初始化容器。云盘界面和 WebDAV 只通过本站 `/space/` 提供，不向宿主机发布独立端口；分享、公开访问和云盘 API 令牌路径仍由网关拒绝，WebDAV 需通过账号 + 访问令牌（Basic 密码或 Bearer）或通开密码认证。

### 数据与密钥

- `data/backend/cloud-drive/` 保存 Quantum 数据库、缓存和个人/共享空间文件；其中 `projects/` 是实际文件目录。
- `data/backend/cloud-drive-secrets/.sync_secret` 在首次启动时随机生成，权限为 `600`，只挂载给 OA 后端的读取路径和云盘网关。重启继续复用，不写进 `.env`，也不挂载给 Quantum。
- 两个目录都位于 `data/backend/` 下，按现有流程整体备份即可。不要只恢复数据库而遗漏 `projects/`，否则账号权限与文件目录会不一致。
- 删除 OA 账号时，后端先删除 Quantum 个人空间目录，再删除 Quantum 账号。销毁失败会保留账号并暂停云盘授权，下次成功同步后重试，不会把旧个人目录交给后来重建的同名账号。

### 账号、权限与配额

OA 启动、初始化完成以及账号新增、删除、角色和冻结状态变化后会自动同步 Quantum 账号、分组、作用域和配额。同步失败不会阻塞 OA，但云盘身份接口会拒绝请求，直到管理员重新进入云盘或后续账号变更完成一次成功同步。

默认个人空间为普通账号 200 MB、班委及以上 1 GB；公共、工作、支部、管理和公告空间各 10 GB。支部空间只对当前学生档案中政治面貌为“共青团员”的账号开放；修改政治面貌或批量导入后会自动重算作用域和 `oa-league` 分组。管理员始终获得五个共享空间的全部权限，并在 Quantum 中保留最高管理权限。管理员可在「运行维护 → 全局配置 → 班级云盘」关闭功能或调整限额。关闭后文件保留；再次开启会立即重新同步。当前没有单文件固定 50 MB 限制：网页按约 10 MB 分块上传，网关的 50 MB 限制只约束单个请求，文件总量受空间配额约束。所有文件类型都允许保存，系统不做病毒扫描。

### 更新与故障排查

更新 Quantum 时先检查其许可证和安全公告，再更新 `docker-compose.yml` 中的固定版本并执行 `docker compose pull && docker compose up -d`。升级前备份 `data/backend/cloud-drive/`，同时保留账号数据库和密钥文件，避免只换其中一侧。

云盘不可用时先检查 `cloud-drive`、`cloud-drive-gateway` 和 `backend` 的健康状态。若同步曾失败，修复服务后由管理员打开一次班级云盘即可重试；不要手工删除 `.sync_secret` 后只重启其中一个容器。浏览器预览网页、SVG 和 XML 时会使用沙箱 CSP；对外层反向代理仍应保留同源 iframe 响应头和上传/超时限制。


## 扫描运行库的 CDN 与 CSP

浏览器扫描使用锁定的 `@aiif/docscan@0.1.1` 与 `onnxruntime-web@1.31.1`。核心模块随前端构建；模型、OpenCV 和 WASM 按 `cdn.jsdmirror.com → cdn.jsdmirror.cn → cdn.bring.cool → jsd.onmicrosoft.cn → cdn.jsdelivr.net` 加载。所有镜像共用 SHA-384 摘要，摘要由 `frontend/scripts/scan-assets.mjs` 从 lockfile 安装的包生成；只缓存通过校验的字节。不能为某个失败镜像取消校验。

前端 `security-headers.conf` 的 `connect-src` 已加入上述域名对应的 `/npm/@aiif/docscan@0.1.1/` 与 `/npm/onnxruntime-web@1.31.1/` 路径，、本机待上传文件 blob: 预览所需的 `blob:`，以及 OpenCV.js 内嵌 wasm 以 data: URI 加载所需的 `data:`；`script-src` 不新增镜像、`blob:` 或内联权限。经验证的 OpenCV 在后台线程运行，复用现有地图所需的 `unsafe-eval`。使用单线程 WASM，不需要全站启用 COOP/COEP。

**若宿主机反代隐藏上游 CSP 并另设策略，升级时必须同步这些 `connect-src` 路径，同时保留原来的 `frame-ancestors` 嵌入白名单。** 不要只改容器然后假定宿主机已生效，也不要追加一份更宽 CSP 试图覆盖旧策略（浏览器会同时执行各策略）。修改后校验 Nginx、重载，并在公网检查响应头与实际扫描。

`HEAD_INJECT` 不再自动放开 `unsafe-inline` 或任意 HTTPS 脚本。同源统计脚本无需修改策略；确需内联脚本时应单独配置 nonce/哈希。1班的既有统计、回放及控制台嵌入应在上线验收中继续验证。

升级扫描依赖时需同时更新 npm 精确版本、资源生成脚本的版本表和 CSP 路径，执行 `npm ci`、`node scripts/scan-assets.mjs`、构建及扫描专项验证。第三方许可与声明随站点保留在 `/licenses/scan-runtime.txt`。

QQ 镜像头像由后端请求固定的 `gravatar.cdn.xzzo.cn`，前端只请求本站当前用户头像接口，无需新增跨域脚本权限。默认关闭，不访问镜像；用户在账户设置里打开「使用 QQ 头像」或点刷新时才拉取一次，并把图片缓存在 `data/qq_avatars`（可用 `QQ_AVATAR_DIR` 覆盖，备份需包含该目录），之后一直使用缓存。首次登记会向镜像提供 QQ 号；连续失败最多尝试 5 次，仍失败则自动关闭开关并回到个人档案照片。

### 办件处理图片的原图管理

办件采用处理后的图片时，原始文件以同目录 `.original` 与 `.original.json` 配对保存，无需数据库迁移。备份应覆盖整个附件目录；替换、撤销、学生删除与文件体检均同步处理配对文件。只有管理员可下载处理前原图，下载列表以「（原图）」区分；办件附件导出也包含对应原图。历史材料不补造副本。

原图与处理图同次上传，宿主机和容器的请求体上限都应核对为520M；业务单文件大小限制保持有效。
