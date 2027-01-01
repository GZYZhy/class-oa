# 第三方软件与许可

class-oa 的 [项目许可](LICENSE) 和 [附加条款](ADDITIONAL-TERMS.md) 适用于本项目有权授权的内容。下列第三方组件依其各自的许可分发，版权和署名见随包文件。

## 随产物交付的文件

| 产物 | 许可与组件清单 |
| --- | --- |
| 前端网站与 `frontend/dist` | `/licenses/third-party.txt`。从实际构建的脚本和 Worker 识别 npm 包，并收录预打包及 CDN 资源的原始许可证、版权声明和 NOTICE。`/licenses/scan-runtime.txt` 保留扫描组件的原始说明。 |
| 后端镜像 | `/usr/share/licenses/class-oa/python.txt`。记录镜像内实际安装的 Python 包、版本、来源及其许可文件，汇总内置字体的许可。原始 Python 包许可仍随安装包保留。 |
| 前端运行镜像 | `/usr/share/licenses/class-oa/alpine-packages.txt` 和 `alpine-repositories.txt`。记录 Alpine 二进制包、版本、许可证、源码包和打包提交。Nginx 原始版权文件位于 `/usr/share/licenses/nginx/`。 |
| 后端运行镜像 | `/usr/share/licenses/class-oa/debian-packages.tsv`。每行依次为二进制包、版本、源码包、源码版本。Debian 包许可和版权位于 `/usr/share/doc/<包名>/copyright`，通用正文位于 `/usr/share/common-licenses/`。 |

前端使用 `npm ci` 按 [npm 锁文件](frontend/package-lock.json) 安装，`npm run build` 生成许可文件。后端构建从 [requirements.txt](backend/requirements.txt) 安装依赖，间接依赖的版本以当次构建结果为准。若已装包省略许可原文，补存核对过的原文于 [前端补充材料](frontend/licenses) 或 [后端补充材料](backend/licenses) 的 `<包名>/<版本>/` 目录。

## 需要单独说明的组件

| 组件 | 来源与许可 |
| --- | --- |
| 浏览器扫描 | [`@aiif/docscan` 0.1.1](https://www.npmjs.com/package/@aiif/docscan/v/0.1.1)、它提供的 OpenCV.js 和 DocAligner 模型按 Apache-2.0 发布。模型的 FP16 转换由上游完成，原始归属和改动说明见供应包的 `NOTICE`、`NOTICE-docaligner.txt`、`NOTICE-opencv.txt` 与 `models/LICENSE`。 |
| ONNX Runtime Web | [`onnxruntime-web` 1.31.1](https://github.com/microsoft/onnxruntime/tree/v1.31.1) 主体为 MIT。随站点交付其上游 `ThirdPartyNotices.txt` 和 WASM 构建补充声明，包括 Emscripten、musl、ONNX 与 Eigen 的来源记录。 |
| PDF.js 和 ECharts | [PDF.js](https://github.com/mozilla/pdf.js) 与 [ECharts](https://github.com/apache/echarts) 主体为 Apache-2.0。清单也保留 npm 包中与 Worker、内嵌资源相关的许可及附带的 `NOTICE`。 |
| 后端 PDF 处理 | [`pypdf` 7.4.2](https://pypi.org/project/pypdf/7.4.2/) 按 BSD-3-Clause 分发，用于水印、校验码和撤销章的叠加及读取。 |
| PDF 字体 | [朱雀仿宋](https://github.com/TrionesType/zhuque) `v0.212` 和[思源宋体](https://github.com/google/fonts/tree/main/ofl/notoserifsc) Regular、SemiBold 均为 OFL-1.1。后两份从可变字体生成静态实例并修改了字重元数据和空格字宽，来源和操作见[字体说明](backend/assets/fonts/README.md)，原文见[朱雀仿宋 OFL](backend/assets/fonts/OFL-ZhuqueFangsong.txt)与[思源宋体 OFL](backend/assets/fonts/OFL-NotoSerifSC.txt)。 |
| 容器基础镜像 | 后端使用 [Docker Official Image `python:3.12-slim`](https://hub.docker.com/_/python)，前端使用 [Docker Official Image `nginx:alpine-slim`](https://hub.docker.com/_/nginx)。CPython 许可随解释器分发。NGINX 为 BSD-2-Clause，[对应版本源码](https://nginx.org/download/)和[官方镜像配方](https://github.com/nginx/docker-nginx)分别由上游提供。镜像还包含各有其许可的 Debian 或 Alpine 包。Node.js 用于前端构建阶段。 |
| Compose 引用的外部镜像 | 云盘辅助服务直接引用 [`nginx:1.28-alpine`](https://hub.docker.com/_/nginx) 和 [`FileBrowser Quantum 2.1.1-stable-slim`](https://github.com/gtsteffaniak/filebrowser/tree/v2.1.1-stable)。Quantum 为 Apache-2.0，Copyright 2018 File Browser contributors。[上游许可原文](https://github.com/gtsteffaniak/filebrowser/blob/v2.1.1-stable/LICENSE)。 |

高德地图 JS API 等由部署方配置并从服务提供方加载。地图接入和账号授权以[高德开放平台协议](https://lbs.amap.com/pages/terms/)为准。
