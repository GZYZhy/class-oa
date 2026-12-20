# 班级云盘

班级云盘使用 FileBrowser Quantum，把文件界面嵌入 OA 的「班级事务 → 班级云盘」。
完整部署由仓库根目录的 `docker-compose.yml` 自动携带，无需另开 Compose 项目。

## 默认部署与运行维护

- Quantum、身份网关和初始化容器随主 Compose 启动；数据保存在
  `data/backend/cloud-drive/`，应和 `data/backend/` 一起备份。
- 功能默认开启。管理员可在「运行维护 → 全局配置 → 班级云盘」关闭功能或调整各空间限额；
  关闭后菜单和 `/work-files/` 直链都不能访问，已有文件不会删除。
- 内部同步密钥由初始化容器首次启动时随机生成到
  `data/backend/cloud-drive-secrets/.sync_secret`，只提供给 OA 后端和云盘网关，不挂载给
  Quantum，也不需要写入 `.env`。默认 UID/GID 均为 1000，可用 `CLOUD_DRIVE_UID`、
  `CLOUD_DRIVE_GID` 调整。
- OA 管理员默认也是班级云盘管理员。旧环境变量 `OA_WORK_ARCHIVE_ADMIN_IDS` 仍可收窄允许
  管理 Quantum 的 OA 用户表 ID；除此之外没有部署时必须填写的云盘开关。

Quantum 账号和空间授权由 OA 自动同步：每人有个人空间（普通账号 200 MB，班委及以上
1 GB）；全体可读写公共空间；班委及以上可读写工作空间；共青团员可读写支部空间并加入
`oa-league` 组；仅管理员可读写管理空间；公告空间由全体读取、班委及以上写入。五个共享
空间各 10 GB。用户只配置自己有权限的空间，左侧不会显示无权限入口。

OA 启动、初始化完成以及账号新增、删除、角色、政治面貌和冻结状态变化时会自动对齐
Quantum 用户表、角色组和空间作用域。同步失败不会阻塞 OA 本身，但会暂停云盘授权，避免继续
使用可能过期的权限；管理员再次进入班级云盘或后续账号变更时会重试，完整同步成功后自动恢复。
删除账号时先销毁对应个人空间目录，再删除 Quantum 账号；销毁失败会保留账号并等待下次重试。

各空间会初始化一份 `权限说明.txt`。角色组按层级包含：`oa-class` 表示实际学生（含其中的
班委、管理员），`oa-committee` 表示班委及以上，`oa-league` 表示共青团员，
`archive-admin` 表示云盘管理员，`students-only` 仅包含实际学生中角色仍为普通学生的账号。

## 单独运行网关

本地调试若只启动宿主后端、Quantum 和网关，可从仓库根执行：

```sh
ARCHIVE_STATE="$PWD/data/backend/cloud-drive" \
  ARCHIVE_SECRET_DIR="$PWD/data/backend/cloud-drive-secrets" \
  ARCHIVE_UID="$(id -u)" ARCHIVE_GID="$(id -g)" \
  docker compose -f integrations/work-archive/compose.yml up -d
```

密钥会生成到 `ARCHIVE_SECRET_DIR/.sync_secret`。宿主后端需设置
`OA_WORK_ARCHIVE_SYNC_SECRET_FILE` 指向该文件，并让 `OA_WORK_ARCHIVE_GATEWAY` 指向网关
（默认 `http://127.0.0.1:5188`）。
单独运行模式只把网关绑定到 `127.0.0.1:5188`；主 Compose 不向宿主机发布任何云盘端口。

首版仅提供 OA 登录后的同源网页访问，WebDAV、公开分享和用户 API 令牌入口关闭。
第三方许可与再分发要求见仓库根目录的 `THIRD-PARTY-NOTICES.md`。
