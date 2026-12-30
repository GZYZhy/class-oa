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

## 日程订阅的 Python 组件

| 软件 | 核验版本 | 许可证与权利声明 | 安装包中的文件 |
| --- | --- | --- | --- |
| [icalendar](https://pypi.org/project/icalendar/) | `7.3.3`，项目锁定 | BSD-2-Clause。Copyright (c) 2012-2013, Plone Foundation | `LICENSE.rst` |
| [python-dateutil](https://pypi.org/project/python-dateutil/) | `4.0.0` | BSD-3-Clause 适用于全部代码，部分贡献同时按 Apache-2.0 授权。完整版权声明与贡献者名单随包附带 | `LICENSE`、`AUTHORS.md` |
| [tzdata](https://pypi.org/project/tzdata/) | `2026.6` | Apache-2.0。Copyright (c) 2020, Paul Ganssle (Google)；Copyright (c) 2026, Stan Ulbrych | `LICENSE`、`licenses/LICENSE_APACHE` |
| [typing-extensions](https://pypi.org/project/typing-extensions/) | `4.16.0` | PSF-2.0。完整权利声明随包附带 | `LICENSE` |

后端镜像通过 pip 安装这些组件，许可文件位于对应的 `*.dist-info/licenses/` 目录。
`icalendar` 依赖 `python-dateutil` 和 `tzdata`，在 Python 3.12 中也依赖项目已在使用的
`typing-extensions`。表中的间接依赖版本来自本次 Python 3.12 安装核验，每次构建以实际解析版本为准。

第三方组件清单会随依赖调整更新。新增其它随项目分发的第三方软件时，也应在此记录名称、
固定版本、来源、许可证和必要的版权声明。
