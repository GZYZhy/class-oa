# 班级云盘

班级云盘使用 FileBrowser Quantum，把文件界面嵌入 OA 的「班级事务 → 班级云盘」。
完整部署由仓库根目录的 `docker-compose.yml` 自动携带，无需另开 Compose 项目。

## 默认部署与运行维护

- Quantum、身份网关和初始化容器随主 Compose 启动；数据保存在
  `data/backend/cloud-drive/`，应和 `data/backend/` 一起备份。
- 功能默认开启。管理员可在「运行维护 → 全局配置 → 班级云盘」关闭功能或调整各空间限额；
  关闭后菜单和 `/work-files/` 直链都不能访问，已有文件不会删除。
- `CLOUD_DRIVE_SYNC_SECRET` 只供 OA 与云盘网关内部同步。正式部署建议在 `.env` 中换成
  随机长串；默认 UID/GID 均为 1000，可用 `CLOUD_DRIVE_UID`、`CLOUD_DRIVE_GID` 调整。
- OA 管理员默认也是班级云盘管理员。旧环境变量 `OA_WORK_ARCHIVE_ADMIN_IDS` 仍可收窄允许
  管理 Quantum 的 OA 用户表 ID；除此之外没有部署时必须填写的云盘开关。

Quantum 账号和空间授权由 OA 自动同步：每人有个人空间（普通账号 200 MB，班委及以上
1 GB）；全体可读写公共空间；班委及以上可读写工作空间和公告空间；仅管理员可读写管理空间；
四个公共空间各 10 GB。用户只配置自己有权限的空间，左侧不会显示无权限入口。

OA 启动、初始化完成以及账号新增、删除、角色和冻结状态变化时会自动对齐 Quantum 用户表
和角色组。账号同步失败不会阻塞 OA；管理员再次进入班级云盘时也会重试。

各空间会初始化一份 `权限说明.txt`。角色组按层级包含：`oa-class` 表示实际学生（含其中的
班委、管理员），`oa-committee` 表示班委及以上，`archive-admin` 表示云盘管理员。
`students-only` 仅包含实际学生中角色仍为普通学生的账号。

## 单独运行网关

本地调试若只启动宿主后端、Quantum 和网关，可从仓库根执行：

```sh
ARCHIVE_STATE="$PWD/data/backend/cloud-drive" \
  ARCHIVE_UID="$(id -u)" ARCHIVE_GID="$(id -g)" \
  ARCHIVE_SYNC_SECRET=请换成长随机串 \
  docker compose -f integrations/work-archive/compose.yml up -d
```

此时后端需设置相同的 `OA_WORK_ARCHIVE_SYNC_SECRET`，并让
`OA_WORK_ARCHIVE_GATEWAY` 指向该网关（默认 `http://127.0.0.1:5188`）。
单独运行模式只把网关绑定到 `127.0.0.1:5188`；主 Compose 不向宿主机发布任何云盘端口。

首版仅提供 OA 登录后的同源网页访问，WebDAV、公开分享和用户 API 令牌入口关闭。
第三方许可与再分发要求见仓库根目录的 `THIRD-PARTY-NOTICES.md`。
