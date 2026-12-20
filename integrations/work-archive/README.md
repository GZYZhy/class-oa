# 工作存档本地试接

可选的 FileBrowser Quantum 试接，适用于本地开发。Quantum 镜像和 Nginx 单独运行，OA 仍是登录入口。存档所用目录应独立于 OA 的数据库及上传目录。

1. 准备一个独立存档目录，新建 `projects/awards` 和 `projects/handover` 两个子目录，确保启动 Quantum 的 UID/GID 有读写权限。
2. 启动 OA 后端时设置 `OA_WORK_ARCHIVE_ENABLED=1`，并用 `OA_WORK_ARCHIVE_ADMIN_IDS` 指定允许管理 Quantum 的 **OA 用户表 ID**（逗号分隔）。账号还须具有 OA 管理员角色。未指定的管理员依旧按普通用户访问存档。建议使用演示数据库。
3. 从仓库根启动容器，`ARCHIVE_OA_PORT` 默认是 `8000`，需要时改成当前后端端口。

   ```sh
   ARCHIVE_STATE=/绝对路径/工作存档 ARCHIVE_UID="$(id -u)" ARCHIVE_GID="$(id -g)" \
     docker compose -f integrations/work-archive/compose.yml up -d
   ```

4. 用 `VITE_WORK_ARCHIVE=1 npm --prefix frontend run dev` 启动前端。如果后端端口不是 8000，同时设置 `OA_DEV_API_TARGET=http://127.0.0.1:实际端口`。登录后从「班级事务 → 工作存档」进入。部署模板通过 Docker Desktop 的 `host.docker.internal` 访问宿主机后端。
5. 在 Quantum 的用户管理中，为需要操作的用户设置每个存储源的权限，并在访问管理中授权对应目录。Quantum 用户名使用 OA 登录名，学生为学号，域外账号为其登录名；进入 OA 的「工作存档」页可查看姓名对照。默认创建的两个演示源独立授权，新用户没有目录访问权。指定为存档管理员的 OA 账号打开「工作存档」页时，会自动获得两个演示目录的访问权。

Quantum 不对宿主机发布端口，代理仅绑定 `127.0.0.1:5188`。首版仅提供 OA 登录后的网页访问。WebDAV、公开分享和用户 API 令牌入口关闭。换版、回收站、集中审计、生产反向代理均待评估。容器重建时保留 `ARCHIVE_STATE`，要保留文件权限需一同保留其中的 Quantum 数据库及当前配置。
