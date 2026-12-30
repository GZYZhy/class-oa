# 第三方软件与许可

本项目的公开镜像、发布包或默认 Compose 部署可能使用下列第三方软件。
第三方软件继续遵循其原许可证；本项目的《附加条款》不追加到这些软件及其许可证上。

## FileBrowser Quantum

- 软件：FileBrowser Quantum
- 固定版本：`v2.1.0-stable`（容器镜像标签 `2.1.0-stable-slim`）
- 项目地址：<https://github.com/gtsteffaniak/filebrowser>
- 权利声明：Copyright 2018 File Browser contributors
- 许可证：Apache License 2.0
- 许可证正文：仓库根目录的 [LICENSE](LICENSE)；它与上游
  `v2.1.0-stable` 的 Apache License 2.0 正文相同
- 锁定版本的上游许可文件：
  <https://github.com/gtsteffaniak/filebrowser/blob/v2.1.0-stable/LICENSE>

项目在 Compose 中直接使用上游发布的官方镜像，只通过独立容器、代理和运行时配置接入，
没有修改 Quantum 二进制。该版本的上游仓库没有单独的 `NOTICE` 文件。

若以后自行构建、修改或随离线安装包分发该镜像，应继续附带 Apache License 2.0 正文、
保留版权与许可声明，并标明修改过的文件；分发者不得暗示上游作者为修改版背书。

## icalendar

- 固定版本：`7.3.3`
- 项目地址：<https://pypi.org/project/icalendar/7.3.3/>
- 权利声明：Copyright (c) 2012-2013, Plone Foundation
- 许可证：BSD 2-Clause，正文随 Python 安装包的 `LICENSE.rst` 分发

第三方组件清单会随依赖调整更新。新增其它随项目分发的第三方软件时，也应在此记录名称、
固定版本、来源、许可证和必要的版权声明。
