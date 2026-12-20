# 工作存档本地试接

可选的 FileBrowser Quantum 试接，适用于本地开发。Quantum 镜像和 Nginx 单独运行，OA 仍是登录入口。存档所用目录应独立于 OA 的数据库及上传目录。

1. 准备一个独立存档目录，新建 `projects/personal`、`projects/public`、`projects/work`、`projects/management`、`projects/announcement` 五个子目录，确保启动 Quantum 的 UID/GID 有读写权限。个人空间会按 OA 登录名建立独立子目录。
2. 启动 OA 后端时设置 `OA_WORK_ARCHIVE_ENABLED=1`、`OA_WORK_ARCHIVE_SYNC_SECRET=同步密钥`，并用 `OA_WORK_ARCHIVE_ADMIN_IDS` 指定允许管理 Quantum 的 **OA 用户表 ID**（逗号分隔）。账号还须具有 OA 管理员角色。未指定的管理员依旧按普通用户访问存档。建议使用演示数据库。
3. 从仓库根启动容器，`ARCHIVE_OA_PORT` 默认是 `8000`，需要时改成当前后端端口。`ARCHIVE_SYNC_SECRET` 与 OA 后端的 `OA_WORK_ARCHIVE_SYNC_SECRET` 保持一致，`ARCHIVE_SYNC_USER` 填一个已配置的存档管理员 OA 登录名。

   ```sh
   ARCHIVE_STATE=/绝对路径/工作存档 ARCHIVE_UID="$(id -u)" ARCHIVE_GID="$(id -g)" \
     ARCHIVE_SYNC_SECRET=请换成长随机串 ARCHIVE_SYNC_USER=管理员学号 \
     docker compose -f integrations/work-archive/compose.yml up -d
   ```

4. 用 `VITE_WORK_ARCHIVE=1 npm --prefix frontend run dev` 启动前端。如果后端端口不是 8000，同时设置 `OA_DEV_API_TARGET=http://127.0.0.1:实际端口`。登录后从「班级事务 → 工作存档」进入，Quantum 直接嵌入菜单页内容区域。部署模板通过 Docker Desktop 的 `host.docker.internal` 访问宿主机后端。
5. Quantum 账号和空间授权由 OA 自动同步：每人有个人空间（普通账号 200 MB，班委及以上 1 GB）；全体可读写公共空间；班委及以上可读写工作空间和公告空间；仅管理员可读写管理空间；四个公共空间各 10 GB。用户只配置自己有权限的空间，左侧不会显示无权限入口。

OA 启动、初始化完成以及账号新增、删除、角色和冻结状态变化时会自动对齐 Quantum 用户表和角色组。账号同步失败不会阻塞 OA；下次进入工作存档页时会再次对齐。

各空间会初始化一份 `权限说明.txt`。上述限额可在 OA 的「运行维护 → 全局配置 → 工作存档空间限额」修改，保存后立即同步到 Quantum。

默认角色组按层级包含：`oa-class` 表示实际学生（含其中的班委、管理员），`oa-committee` 表示班委及以上，`archive-admin` 表示指定的存档管理员。另有独立组 `students-only`，仅包含实际学生中角色仍为普通学生的账号，不含班委、管理员和域外账号。

Quantum 不对宿主机发布端口，代理仅绑定 `127.0.0.1:5188`。首版仅提供 OA 登录后的网页访问。WebDAV、公开分享和用户 API 令牌入口关闭。换版、回收站、集中审计、生产反向代理均待评估。容器重建时保留 `ARCHIVE_STATE`，要保留文件权限需一同保留其中的 Quantum 数据库及当前配置。
