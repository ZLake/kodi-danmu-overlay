# 从零部署

Danmu Overlay 是 Kodi 客户端插件，不是 NAS 容器，也不捆绑弹幕来源或视频服务器。已有兼容 Danmu API 的用户可跳过第 1 步。

```mermaid
flowchart LR
    A[已授权的弹幕来源] --> B[Danmu API 服务]
    B -->|JSON| C[Kodi 弹幕插件]
    D[本地媒体或独立媒体服务器] -->|视频及原字幕| E[Kodi 播放器]
    C --> F[独立弹幕叠加]
    E --> F
```

## 1. 部署兼容弹幕 API（示例：LogVar Docker）

本项目的实际联调环境使用 [LogVar / huangxd-/danmu_api](https://github.com/huangxd-/danmu_api)。也可以使用其他符合接口约定、且有权访问的服务。示例 Compose 依据上游公开文档编写，不是唯一部署方式；尚未在所有 NAS 品牌实测。

准备运行 Docker Compose v2 的 NAS 或 Linux 主机，下载 [compose.yaml](../examples/logvar/compose.yaml) 和 [.env.example](../examples/logvar/.env.example)，放在同一新目录。在终端：

```sh
cp .env.example .env
chmod 600 .env
mkdir -p config cache
```

编辑 `.env`：

- `LAN_BIND_IP`：**实际 NAS 或 Docker 主机的局域网 IPv4**。示例 IP 不能直接使用。仅限可信局域网，勿做路由器公网端口映射。
- `LOGVAR_IMAGE`：上游镜像。快速验证可用示例标签，验证成功后建议固定镜像版本或 digest；不自动更新容器。
- `DANMU_TOKEN`：普通客户端访问令牌，生成自己的强随机值。
- `DANMU_ADMIN_TOKEN`：管理令牌，生成与普通令牌不同的随机值。两个令牌均可在受信任的主机上分别执行 `openssl rand -hex 24` 生成，禁止使用上游示例默认令牌。

启动：

```sh
docker compose config -q
docker compose pull
docker compose up -d
docker compose ps
```

支持 Compose 项目的 NAS 图形化管理器，也可以创建项目并导入 YAML，设置同一目录下的变量和持久化目录，再启动。界面名称因 NAS 系统和版本而异。此 Compose 映射的容器端口为 9321；若端口占用，可仅调整宿主机端口。

`config` 与 `cache` 持久化保留在服务目录。Compose 环境变量比服务自身配置文件优先；如果更改 `.env` 中的 TOKEN 或镜像标签，应重新创建容器（`docker compose up -d --force-recreate`），而不是只重启旧容器。避免同时在多个位置配置不同令牌。不要将 `.env`、缓存或配置上传到 GitHub。

### 连接验证

从与 Kodi 同一可信 LAN 内的浏览器打开普通访问地址：

```text
http://<NAS-LAN-IP>:9321/<DANMU_TOKEN>
```

应能打开服务页面或返回有效 API 结果。按实际服务版本在界面测试搜索、匹配、获取弹幕；用授权可访问的弹幕内容或自有样本验证。管理页面仅在必要时使用 **ADMIN_TOKEN**，Kodi 只使用普通 TOKEN。服务的来源、过滤、缓存等设置以其官方文档为准。

插件要求 JSON 接口能够正常调用：

| 接口 | 用途 |
|---|---|
| `POST /api/v2/match` | 根据文件名/剧集信息匹配候选 |
| `GET /api/v2/search/episodes` | 备用剧集搜索 |
| `GET /api/v2/comment/{episodeId}?format=json` | 获取弹幕列表（`comments`，含 `p` 与 `m` 字段） |

Kodi 设置中填写基础地址，**不要附加上述接口路径或 `/api/v2`**。HTTPS 服务也可用，证书须正常验证。插件默认数字 IP；如采用反向代理或域名，在设置中显式允许域名。跨不可信网络必须使用 HTTPS，优先 VPN 或受控反向代理，避免暴露 API/管理接口。

## 2. 安装 Kodi 插件

1. 获取发布后的插件 ZIP，复制到 Kodi 文件管理器可访问的位置。
2. Kodi → 设置 → 插件 → 从 ZIP 文件安装，选择 `service.danmu.overlay-<version>.zip`。若 Kodi 禁止第三方 ZIP，只为确认可信的插件启用未知来源选项；安装完成可按需关闭。
3. Kodi → 我的插件 → 服务插件 → Danmu Overlay → 设置，填写上一步的普通 API 基础地址，再启用弹幕。
4. 播放已识别元数据的电影或剧集。观察弹幕与原字幕能否同屏，必要时先用普通滚动类型及默认显示参数验证；空结果时不要反复重试。

现有 Kodi 用户也可继续使用本地库、Jellyfin 等媒体服务器，不必为部署弹幕安装额外媒体服务器。核心插件不要求特定皮肤，控制栏整合是可选功能。参见 [客户端安装、快捷菜单与恢复](INSTALL.zh-CN.md)。

## 3. 故障排查

| 现象 | 检查 |
|---|---|
| 401 / 403 | 普通 TOKEN 是否正确，运行中容器是否仍用旧环境；勿在 Kodi 填 ADMIN_TOKEN |
| 无法连接 | 主机监听地址、宿主机端口、Docker 状态、局域网路由和防火墙；Kodi 设备须能访问服务 |
| 429 / 频繁超时 | 服务器限流和上游网络；等待请求窗口恢复，勿高频重复检索。根据设备数合理配置限流，而非无条件关闭 |
| 连接正常但无弹幕 | 检查授权来源、API JSON 格式、电影/剧集元数据（名称、季、集）；严格匹配不确定内容会安全退出 |
| 域名/HTTPS失败 | 启用允许域名选项，检查 DNS 和证书；不关闭 TLS 校验 |
| 原字幕或视频异常 | 先关闭 Danmu Overlay，确认原始播放是否正常；若是定制皮肤入口异常，停止播放后按恢复步骤还原原皮肤 |
| 切换皮肤或升级 | 可选适配器在停止播放时恢复原 XML，再升级；不在未知布局强制打补丁 |

报告问题时使用[反馈模板](../CONTRIBUTING.zh-CN.md)，仅提供脱敏日志和必要环境信息。API 项目自身未承诺兼容的功能或来源请参照上游，不把第三方服务问题误归给 Kodi 插件。

**参考：** [LogVar 官方仓库 Docker 部署与 API 说明](https://github.com/huangxd-/danmu_api#docker-一键启动-推荐)。模板为对公开文档的适配示例，非本仓库服务端实现。
