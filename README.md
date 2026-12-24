# Modular Terminal Cloud

端-边-云三层里的**云**：一台内网私有云。接收多个边节点上报的**日聚合**，
做跨边对比、AI 解读和隐私审计。方向相反——它不看单个用户，只看群体。

## 界面（1900×1040）

| 总览 | 边与设备 | 设备详情 |
|---|---|---|
| ![总览](docs/screenshots/overview.png) | ![边与设备](docs/screenshots/edges.png) | ![设备详情](docs/screenshots/devices.png) |
| **对比** | **AI 报告** | **隐私审计** |
| ![对比](docs/screenshots/compare.png) | ![AI 报告](docs/screenshots/reports.png) | ![隐私审计](docs/screenshots/privacy.png) |

![暗色总览](docs/screenshots/dark-overview.png)

![管理员登录](docs/screenshots/login-dark.png)

截图按 1900×1040 截；亮色是默认，暗色走 `[data-theme="dark"]`，首次打开跟随系统。
页面按标准 M3 宽松密度自然纵向滚动；1024px 起桌面可用，smoke 检查顶栏、关键区块、控制台无报错与 1024/1900 下无横向溢出。

## 边、云两仓的分工

| | 云（本仓） | 边（另一仓） |
|---|---|---|
| 位置 | 内网私有云 | 局域网内一台管理节点 |
| 面向对象 | 多个边节点，每个边下面若干台设备 | 3 台终端（1 台带屏 + 2 台无头） |
| 数据粒度 | 日聚合，没有逐条记录 | 5 分钟窗口的假名聚合 |
| 身份 | 管理员口令（可选 TOTP），会话是签名 cookie | 设备证书 + 配对码，MQTT 走 mTLS |
| 存储 | Postgres 16 + Redis 7 | SQLite，设 `EDGE_DB_KEY` 走 SQLCipher |
| 队列 | RQ 跑三类文档任务；清理、备份、恢复演练由 worker 的排期线程触发 | 无队列，发件箱表 + 退避重试 |
| 分析 | 跨边对比、AI 解读、隐私审计 | 趋势、7×24 时段矩阵、词云、窗口级 z 异常 |
| 告警 | 日聚合；2 小时没有上报算边掉线 | 5 分钟窗口；15 分钟没有批次算数据过期 |
| 入口 | 443 管理台、8443 mTLS 收报、8088 本机明文 | 8001，默认只绑 127.0.0.1 |
| 备份 | 每天 `pg_dump` 留 14 天，周日加密副本，每月恢复演练 | 每天一份 SQLite 快照，留 7 份 |
| 保留期 | 日聚合 730 天、文本 365 天 | 聚合 180 天、文本 365 天 |
| 架构文档 | §6 云端 | §5 边缘节点 |

两边共用一份 `orpi.edge.report.v1` 契约：**边仓拥有它**，云仓 vendor 一份副本，
`scripts/sync_contracts.py --check` 两边都跑。改字段的顺序是先改边仓、再同步云仓，
反过来会漂移。

架构文档 v2.3 里 §5 写边、§6 写云，所以两个仓的「逐条对照」表条目不同，
写法一样：一条对应一个编号，写清要求、现状和怎么验。两边都如实标出没做的部分，
不把「驱动已内置但默认没开」写成「已支持」。

## 每个页面回答一个问题

前端与边仓同一套：Vue 3 + Vite + ECharts，Material 3 token + `@material/web` 标准控件 + 自写 Expressive 外壳；亮色默认，顶栏右上角可切暗色，ECharts 与拓扑跟随换主题；标准宽松密度，页面自然滚动，1024px 起桌面可用。

| 页面 | 它回答的问题 | 关键内容 |
|---|---|---|
| 总览 | 现在有没有事，先处理哪一条？ | 首屏 6 块图：全网拓扑（带边名、设备悬停、可缩放）、近 7 天完整率、各边每日入库、指标覆盖、边在线率、告警 Top5；右栏待处理（确认/静音）与本周报告摘要 |
| 边与设备 | 问题出在哪个边、哪台设备？ | 两级下钻：点边筛设备，点设备进详情（趋势/日热力/词云/建议流） |
| 对比 | 谁跑得不一样？ | 同指标跨边指数（首日 = 100）、末日指数与变化 |
| AI 报告 | 机器怎么看这一周？ | 报告列表、生成状态（模型生成/规则兜底）、findings、动作、模型与 token；可按原区间重新生成 |
| 隐私审计 | 云到底拿到了什么？ | k 值分布、被抑制桶数、原始字段拦截、字段白名单、审计日志 |
| 设置 | 管理员口令怎么设？ | 设/改/关口令与可选的 TOTP 动态码；没设时控制台对内网开放 |

## 快速开始

```bash
python3 -m pip install -r requirements.txt
# 先起 Postgres 16 与 Redis 7（可以用 compose 只起这两个）
# 它们现在都要口令：口令写在 docker/.env，原生模式也从环境变量读
export CLOUD_DB_PASSWORD=… CLOUD_REDIS_PASSWORD=…   # 与 docker/.env 里的一致
docker compose -f docker/compose.yml up -d postgres redis
./run.sh                       # 默认空库；要演示：CLOUD_DEMO=1 CLOUD_AUTOSEED=1 ./run.sh
# http://127.0.0.1:8002
```

服务控制台（启停、健康检查、日志，云 8102）：

```bash
./tools/service-launch/launch.sh
```

前端（Vue 3 + Vite + ECharts，手写 Material 3 token）：

```bash
cd web && npm install && npm run dev     # http://127.0.0.1:5173，/api 代理到 https://localhost
node tests/smoke.mjs http://127.0.0.1:5173   # 逐页冒烟：顶栏、区块、控制台、1024/1900 无横向溢出
python3 scripts/icons.py                 # 加了新图标才跑：重抽子集字体 + 名字表
```

图标是 Material Symbols 的子集（约 18 KB），全量字体不进仓库。`<Icon name="settings" />`
写在源码里，`scripts/icons.py` 扫源码重新生成 `public/fonts/` 与 `src/lib/icons.js`。

整套（caddy + web + api + worker + postgres + redis + ollama）：

```bash
cd docker
# 先在 .env 里设两个必填口令（.env 已被 gitignore，只留本机）：
#   CLOUD_DB_PASSWORD=…      CLOUD_REDIS_PASSWORD=…
# 没配会被 compose 的 ${VAR:?} 直接拒绝启动；已有 pgdata 卷上换口令
# 要先进库改角色：docker compose exec postgres psql -U cloud -c "ALTER USER cloud WITH PASSWORD '…'"
docker compose up -d --build
docker compose ps              # api / worker / postgres / redis 全部 healthy

# 要跑本地模型时按卡型加一个覆盖文件（默认不起 ollama）
docker compose -f compose.yml -f compose.nvidia.yml --profile ai up -d   # NVIDIA/CUDA
docker compose -f compose.yml -f compose.amd.yml    --profile ai up -d   # AMD/ROCm
```

AMD 覆盖用环境变量适配不同 RDNA 卡：`OLLAMA_VIDEO_GID`/`OLLAMA_RENDER_GID`（默认 44/992）、`HSA_OVERRIDE_GFX_VERSION`（默认空，gfx1101 可设 11.0.1）；通用 Ollama 设置由 `OLLAMA_MODELS_HOST_DIR`、`OLLAMA_BIND`/`OLLAMA_PORT`、`OLLAMA_RESTART` 控制；入口由 `CLOUD_BIND_ADDR`、`CLOUD_EXTRA_HOSTS` 控制。覆盖文件可写进 `docker/.env` 的 `COMPOSE_FILE=compose.yml:compose.amd.yml`（相对 `docker/` 目录）。

单测用 `pip install -r requirements-dev.txt` 后直接 `python3 -m unittest discover -s tests -t .`：
`pgserver` 会拉起一个临时 Postgres，不需要 sudo 或 docker；`CLOUD_QUEUE_SYNC=1` 让任务就地执行。

登录口令在网页「设置 → 管理员登录」里设（可再开 TOTP 动态码）。也可以先用环境变量给个初始值：

```bash
export CLOUD_ADMIN_PASSWORD='换成你的口令'
export CLOUD_ADMIN_TOTP='用 python3 -c "from cloud import auth;print(auth.secret_hint())" 生成'
# 库里还没凭据时 env 才起作用；设置页保存过一次后以库为准
```

## 安全默认值（必读）

- **没设口令时管理接口是开放的**：`/api/v1/*`（`ingest` 另走证书/令牌）谁都能调，
  页面顶部会提示「未设管理员口令」。云默认只绑内网，上生产前务必设口令并确认
  没有端口转发。要锁上就在设置页设口令，或先给 `CLOUD_ADMIN_PASSWORD` 一个初始值。
- **登录**：设好口令后网页会先出现登录页；可再开 TOTP 动态码（设置页里点
  「生成密钥」拿到 base32 密钥）。会话是 HMAC 签名 cookie，浏览器关掉即失效；
  经 Caddy 访问时按 `X-Forwarded-Proto` 加 `Secure`（容器里 scheme 恒为 http）。
- **库优先于环境变量**：设置页写进 `auth_config` 的凭据优先；环境变量只在库里
  还没有凭据时生效，在设置页关掉登录后 env 也不会再把它打开。
  忘了口令：`docker exec mt-cloud-db psql -U cloud -d cloud -c "DELETE FROM auth_config"`。
- **动态码只能用一次**：登录成功的时间步记进 `counters.admin_totp_step`，同一
  30 秒窗口里再拿同一个码登录会被 401 挡掉（`auth.login` 审计里是 `totp_replay`）。
- **失败锁定按来源 IP**：单 IP 10 分钟内错 5 次锁 10 分钟（回 429），另有一个
  全站 50 次/10 分钟的兜底；换 IP 重试也照样受限。
- **边上报告要身份**：走 8443 时，Caddy 把已验证客户端证书的 CN 传给 api，
  api 要求它与载荷里的 `edge_id` 一致；不经 mTLS 的路径要配 `CLOUD_EDGE_TOKEN`。
  本机 curl 调试上报可临时设 `CLOUD_DEMO_OPEN=1`，它只放开 `ingest`，不再影响管理接口。
- **443 只绑内网**：compose 用 `${CLOUD_LAN_IP}:443`，换网段要改 `.env` 里的
  `CLOUD_LAN_IP`。换不了的机器留空就退回 `0.0.0.0`，此时务必确认没有端口转发。
- **备份加密要有密钥**：`docker/.secrets/backup.key`（0600）挂在 worker 里，
  路径由 `CLOUD_BACKUP_KEY_FILE` 指过去。缺了它每周加密副本会失败并写审计，
  `/health` 的 `backup.encrypt_fail` 会计数。
- **加密副本不留明文**：gpg 加密后先解到 `/dev/null` 验一遍，确认能读才删掉
  同目录的 `*.dump`；恢复演练优先用最新的 `.gpg`，先解密到临时文件再
  `pg_restore`，用完连临时目录一起删。
- **证书 SAN 跟着访问方式走**：`scripts/make_certs.py` 把 `CLOUD_DOMAIN` 与
  `CLOUD_ID`、`CLOUD_LAN_IP`、`CLOUD_DNS`（后三个配了才加）一起写进 443 站点
  证书的 SAN，内网 IP 用 IPAddress SAN。
- **换网段只重签服务器证书，别跑 `make_certs.py`**：那个脚本会新生成一颗 CA，
  跑一次等于换信任根 —— 边的 `EDGE_CLOUD_CA` 指纹、mDNS 的 `ca_fp`、8443 的
  trust_pool 全对不上。用 `scripts/resign_server_cert.py`（沿用现有 CA），再
  `docker compose up -d --force-recreate caddy`。
- **浏览器第一次打开会报证书不受信**：cloud-ca 是私有 CA，名字对得上但系统不认。
  把 `docker/certs/cloud-ca.crt` 导入系统或浏览器的受信根（Chrome/Edge 在
  `chrome://settings/certificates` → 授权机构 → 导入；Firefox 有独立存储），
  或者用 `curl --cacert docker/certs/cloud-ca.crt` 先确认链路是好的。
- **按 IP 访问需要默认 SNI**：浏览器和 curl 对 IP 字面量不发 SNI，Caddy 在
  `:443` 上有多站点时选不到站点会直接回 internal error。Caddyfile 顶部的
  全局块用 `default_sni` 兜住，改域名时一起改。
- **mDNS 由宿主发布**：容器里广播的是容器 IP，边发现不到。跑一次
  `./scripts/install_avahi.sh`（它会读 `CLOUD_ID`、`CLOUD_DOMAIN` 和 cloud-ca 指纹，
  写 `/etc/avahi/services/orpi-cloud.service`）。没装 Avahi 时静态地址兜底。
- **备份不许进仓库**：`backups/` 是 gitignore 的，CI 也会拦 `*.dump`/`*.gpg`/`*.bak`。
  历史里曾经提交过一批明文 dump，已经从当前树移除；旧提交里仍能翻到，彻底清理要重写历史。
- **443 不代理 Ollama**：`/ollama/*` 只在 `127.0.0.1:8088` 上可用，443 明确 403。

## 静态加密（可选，生产建议）

```bash
# 本机演示：loop 文件；生产换 --device /dev/sdX
sudo scripts/setup_encrypted_volume.sh --file /var/lib/mt-cloud.img --size 20G
# 按输出在 docker/.env 里加 CLOUD_PGDATA=/srv/modular-terminal-cloud
cd docker && docker compose up -d postgres
```

脚本只做 LUKS + ext4 + mount，不会搬现有 `pgdata`；先 `pg_dump` 再导入。备份仍然是 gpg AES256，和卷加密是两回事。

## 数据流

```
边节点 ── POST /api/v1/ingest/edge-report ──▶ 云
              │  出现 user_id / subject / values 直接 422
              │  telemetry_daily 里 k<5 的行按行丢弃（计数 + 审计）
              ▼
        telemetry_daily   日聚合，唯一事实来源
        advice            建议文本
        word_freq         jieba 词频
        ai_reports        AI 解读（同输入 24 h 内复用）
        audit             每次摄取、登录与导出留痕
        alert_state       人工动作（确认/静音），告警本身由 telemetry_daily 现算
```

幂等键 `(edge_id, report_id)`；重复投递返回 `duplicate: true` 且不写库。

**指标字典来自数据，不是常量。** 边在日聚合里带上 `module_id / label / unit / table`，
云把它们一起入库；`/api/v1/meta` 由 `SELECT DISTINCT metric` 生成，
所以换模块之后前端下拉框、AI 措辞、对比页都会自动多出新指标。

## 已实现的功能

| 能力 | 说明 | 验证方式 |
|---|---|---|
| 摄取与幂等 | 原始字段 422、k<5 按行丢弃、重复投递不写库 | `tests/test_ingest.py` |
| 管理员登录 | 口令 + TOTP（RFC 6238）+ HMAC 会话 cookie；同一时间步只成功一次 | `tests/test_auth.py`，含 RFC 测试向量 |
| AI 模式 B（默认） | 本地 Ollama，模型 `qwen3.5:9b`；不可用或输出不合契约就退回规则模板 | `tests/test_ai.py` |
| AI 模式 A | 公有 API（`qwen3.5`），只发 k≥5 聚合，月度 token 预算熔断；接口上的 `mode` 要 `CLOUD_ALLOW_MODE_SWITCH=1` 才切得动 | `tests/test_ai_public.py`，用本地假 API |
| 报告缓存 | 同 scope + 周期 + 输入摘要 24 h 内复用 | `tests/test_ai.py` |
| 词云 | jieba 分词 + 停用词 | `cloud/ai.py`、线上页面 |
| 动态指标字典 | 标签/单位跟着上报走，不写死 | `/api/v1/meta` |
| 保留期清理 | L2 日聚合 2 年、L3 文本（建议/词频/报告）1 年，按天删 | `cloud/jobs.py` |
| 每日全网报告 | 24 h 没有新报告就补一份 | 同上 |
| 隐私审计 | k 分布、抑制计数、拦截计数、字段白名单、导出留痕 | `tests/test_ingest.py` |
| 告警状态机 | 日聚合 z 推出的告警，确认、静音、取消静音都写审计 | `tests/test_alerts.py` |
| 公网最小暴露 | 8443（边→云 mTLS 口）只放行 `/ingest/edge-report` 与 `/health`，其余 403；`/ollama/*` 只在内网站点 | `docker/Caddyfile`，实测见 `scripts/verify_exposure.sh` |
| mDNS 广播 | 云广播 `_orpi-cloud._tcp`（v/id/port/ca_fp），边据此发现云 | `cloud/mdns.py`，容器内实测 `on: true` |
| 演示模式 | `demo` 与构建号随 `/health` 暴露，侧栏底部标注「演示数据」；seed 写审计 | `cloud/seed.py`、`cloud/api.py` |

### 最近补的

- **群体分析开关真的传到云**：`edge-report.v1` 的 `privacy` 带 `group_analysis`，云按边存进 `edges` 表；关掉的边，日聚合、建议、词频、告警、对比、AI 摘要都不再参与查询，总览只保留在线/健康计数并标出是哪条边关的。
- **对比页支持多设备**：`GET /compare?metric=&scope=devices`，前端可切「按边 / 按设备」，都按首日归一为 100。
- **GPU 不锁厂商**：`/health` 同时识别 NVIDIA 与 AMD；`docker/compose.nvidia.yml` / `docker/compose.amd.yml` 两个覆盖文件分别接 CUDA 与 ROCm。AMD 覆盖用 `OLLAMA_VIDEO_GID`/`OLLAMA_RENDER_GID`（默认 44/992）适配不同发行版的 GID，RDNA 卡不在 ROCm 支持列表时可设 `HSA_OVERRIDE_GFX_VERSION`（如 gfx1101 用 11.0.1）；模型目录、端口、重启由 `OLLAMA_MODELS_HOST_DIR`、`OLLAMA_BIND`/`OLLAMA_PORT`、`OLLAMA_RESTART` 控制。
- **模型自检与 SHA256 清单**：首次看到模型就把 digest 写进 `data/model_manifest.json`，`/health` 的 `model` 报 `expected` / `digest` / `match`；设 `CLOUD_OLLAMA_SHA256` 时以环境变量为准。模型换了而清单没更新会显示 `match=false`。compose 把宿主 `data/` 挂到 `/app/data`，容器以 `APP_UID/APP_GID`（默认 1000）运行，清单才写得进去。Ollama 请求补了 `think:false` 与 `num_predict:1000`。
- **报告生成状态**：`ai_reports.status` 记 `ok`（模型生成）或 `fallback`（规则兜底），列表与详情都显示，token 一并展示。
- **公网边界有自检了**：`scripts/verify_exposure.sh` 拿 cloud-ca 签的边证书连 8443，逐条验证「两条路由通、其余 403、不带客户端证书连不上」，
  顺带反证 443 的内网管理 API 没被一起挡住。改 Caddyfile 之后跑一次就知道有没有多开。
- **公网两条路由限速**：`ingest` 60 次/分、`health` 120 次/分，按客户端 IP，超了 429。
- **管理员登录锁定**：按来源 IP 记失败，10 分钟内错 5 次锁 10 分钟，锁定期间也回 429，写入 `auth.login` 审计；动态码一个时间步只成功一次。另有一个全站 50 次/10 分钟的兜底。
- **群体分析默认关**：`privacy.group_analysis` 缺字段按「没同意」处理（边表默认 FALSE），演示数据在 `seed.py` 里显式打开并写 `consent.demo` 审计。
- **原始字段上报会告警**：拒收的同时，`/overview` 的 `alerts` 里会出现一条 `kind=raw_payload` 的系统级告警（只看最近 24 小时，不另建表）。
- **模式 A 不能从接口切**：`POST /ai/reports` 的 `mode` 只有 `rules` 随时可用，`local`/`api` 要部署方设 `CLOUD_ALLOW_MODE_SWITCH=1`，否则 400 说明理由。
- **总览重做**：首屏 6 块图（带边名的全网拓扑、近 7 天完整率、各边每日入库、指标覆盖、边在线率、告警 Top5）+ 右栏待处理与摘要；拓扑可缩放、设备悬停出名字。
- **报告列表去重**：同 `(scope, scope_id, 周期, 任务)` 只返回最新一份。
- **演示心跳**：只有 `CLOUD_DEMO=1` 时，`is_demo` 边才由 `jobs.demo_heartbeat()`
  每 15 分钟补一条收件记录，只动 `last_seen` 与 `reports`。默认关。
- **边关掉群体分析后，这里只收到在线/健康计数**：边侧挡在 `/overview` 与词云，云不替它补，也不会凭空出现分设备走势。
- **截图重截**：`docs/screenshots/` 是 1900×1040 的新版，README 里六页并排。


## 告警怎么判定、怎么关掉

一条告警不是「一天越界」，而是**一段连续越界的日子**：一段只算一条。
不合并的话，一次持续一周的偏移会刷出七条，列表就没法看了。

| 级别 | 判定 |
|---|---|
| 严重 | 段内有两个相邻日子的 `\|z\| ≥ 2.5`；或某个边 2 小时没有上报 |
| 注意 | 单日 `\|z\| ≥ 2`，但没到严重的程度 |

人工只有两个动作，恢复是自动的：

| 状态 | 怎么进来 | 效果 |
|---|---|---|
| 待处理 | 新的一段越界日 | 进首屏「待处理」，按严重度排序 |
| 已确认 | 点「确认」 | 留在列表里，视觉降级，不再计入首屏结论 |
| 已静音 | 点「静音」，选 1h / 8h / 24h / 7d 并填理由 | 条目变灰，显示理由与到期时间，可取消静音 |
| 已恢复 | 后续日子回到 `\|z\| < 2` | 读取时自动推出，不需要人工关 |

确认、静音、取消静音都写 `audit`：谁、什么时候、对哪一条、理由是什么。
静音不带理由会被 422 挡掉——审计里写不出「为什么」的静音等于没写。

## 隐私边界

云端**没有**原始记录，也没有假名 subject：

| 云端有 | 云端没有 |
|---|---|
| 日聚合 `mean / slope / z / n_samples / k` | 逐条读数 |
| 建议文本 | 用户名、用户 ID |
| 抑制计数（只有数量） | 被抑制的内容 |
| 词频 | 设备序列号、地理位置 |

`k < 5` 的行在端侧已经不产生，边也不会转发；云侧与边同一口径**按行丢弃**
（计入 `suppressed_buckets` 并写 `ingest.suppressed` 审计），同批合格的桶照常入库。
模型校验里的 k 门槛保留着，作为最后一道断言：真漏过来就是 422 并记 `ingest.invalid`。

## API

完整定义见 [`contracts/openapi/cloud.yaml`](contracts/openapi/cloud.yaml)，运行时 Swagger 在 `/api/docs`。

公网只应暴露两条：`/api/v1/ingest/edge-report` 与 `/api/v1/health`。
管理台与 Ollama 仅内网——`docker/Caddyfile` 就是这么配的，其余路径在 8443 上直接 403。

**公网入口是 8443**（要求 cloud-ca 签发的客户端证书）。443 是内网管理台和前端，别映射到公网。
`scripts/verify_exposure.sh` 用 `docker/certs/` 里 cloud-ca 签的边证书逐条实测：

```
[PASS] 健康检查可达（200）        [PASS] 上报路由可达，交给 api 判令牌与载荷（422）
[PASS] /api/v1/overview 被挡（403） [PASS] /api/v1/edges 被挡（403）
[PASS] /api/v1/privacy/audit 被挡（403） … [PASS] 不带客户端证书连不上（要求 mTLS）
[PASS] 内网入口的管理 API 照旧（200）
```

这两条按客户端 IP 限速（收报 60 次/分、健康检查 120 次/分），超了回 429；
管理员登录按来源 IP 记失败，10 分钟内错 5 次锁定 10 分钟，锁定期间同样回 429。

告警相关：

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/api/v1/alerts` | 待处理 / 已确认 / 已静音的告警（一段连续越界日一条） |
| POST | `/api/v1/alerts/ack` | 确认一条，body 是 `{"key": "..."}` |
| POST | `/api/v1/alerts/mute` | 静音一条，必填时长与理由 |
| POST | `/api/v1/alerts/unmute` | 取消静音 |

## 契约

| 契约 | 位置 | 谁拥有 |
|---|---|---|
| `orpi.edge.report.v1`（边→云） | `contracts/vendor/edge/edge-report@v1.json` | 边仓，本仓 vendor |
| `ai.report.v1`（云内） | `contracts/ai/report.v1.json` | **本仓** |

## 测试

```bash
python3 -m unittest discover -s tests -t . -v
```

**92 个用例**：摄取边界（含 `privacy.personalization` / `group_analysis` 默认关、min/max 拒收、k<5 按行丢弃、`edge_version`、原始字段告警）、多边与多设备对比、GPU 厂商识别、mDNS CA 指纹口径、审计口径、AI 契约与缓存、
模型输出不合契约落模板、建议文本脱敏、TOTP 与会话（RFC 向量、同一时间步不可重放、按 IP 锁定、代理后 cookie 带 Secure）、
公有 API 的成功/失败/超额三条路径与模式切换门禁、本地 Ollama 契约与不可达兜底、模型 digest 写入清单并复用、报告生成状态、显式 period、
告警按日聚合的合并与确认/静音/审计、备份加密后不留明文与「只有 .gpg 也能恢复演练」、幂等收件箱清理写审计、演练/加密失败会重试。

## 基准脚本

`scripts/bench/` 是 §11.3 的采样脚本，**本机没有推理卡，全部未执行**：

```bash
./scripts/bench/bench_9b.sh fleet 5     # 9B 报告 p50/p95 → docs/bench/9b-*.json
DURATION_H=72 ./scripts/bench/bench_72h.sh   # 72 h 健康与内存 → docs/bench/72h-*.csv
./scripts/bench/bench_amd.sh            # ROCm 自检 + 一条最小报告
```

判定标准与结果模板见 [`scripts/bench/README.md`](scripts/bench/README.md)。

## 与架构文档 v2.3 的逐条对照

| 文档条目 | 要求 | 现状 |
|---|---|---|
| §6.1 部署 | Caddy + Postgres + Redis + RQ + Ollama、mDNS、资源限额 | ✅ 七个服务；PG 16、Redis 7 + RQ、worker 跑三类任务；内存限额 PG 2G/Redis 1G/API 1G/worker 1G/Ollama 8G；云广播 `_orpi-cloud._tcp`，`/ollama/*` 仅内网 |
| §6.2 数据模型 | edges/devices/telemetry_daily/advice/ai_reports/word_freq/audit | ✅ 七张表齐全，另加 reports（幂等收件箱）与 alert_state（人工动作） |
| §6.3 AI 分析 | 模式 A/B、四种任务、强制 JSON、失败重试 2 次后落模板、建议文本按不可信数据处理 | ✅ 四种任务都有规则实现；首次 + 重试 2 次仍不过契约就退回 `rules-v1`；建议文本去控制字符、截断并用「」分隔，prompt 明确它是数据不是指令 |
| §6.4 网站 | 五页、两级下钻、多边/多设备对比 | ✅ 五页齐全；报告列表带生成状态与 token；边与设备支持 `边 → 设备详情`；对比页可切「按边 / 按设备」，都按首日归一为 100；Vue3 + Vite + ECharts，自写 M3 token |
| §6.5 API | ingest、overview、edges、devices、series、heatmap、wordcloud、ai/reports、privacy/audit | ✅ 全部实现；`POST /ai/reports` 支持 scope/period/mode/task，另加 meta/compare/daily/auth/alerts |
| §6.6 成本控制 | 24 h 缓存、单次 ≤8k token、输出 ≤1k | ✅ 缓存按「输入摘要 + 任务」；输入超 8k 自动裁剪；`max_tokens=800` |
| §6.7 备份 | 每日 pg_dump 保留 14 天 | ✅ worker 每天 03:00 跑 `pg_dump`（自定义格式 + `pg_restore --list` 校验），保留 14 天；周日另做 gpg AES256 加密副本，验过能解密就删掉明文；每月恢复演练（用最新的 `.dump` 或 `.gpg`——后者先解到临时文件——临时库导入 + 行数比对 + 记 RTO），演练或加密失败隔天重试 |
| §6.8 GPU 降级 | CUDA 不可用切规则模板 | ✅ `/health` 自检 NVIDIA（nvidia-smi/CUDA）与 AMD（rocm-smi/ROCm）；模型 digest 首次出现时记进 `data/model_manifest.json` 并用于比对；两者都没有时模型不可用 → 规则模板，不会留空报告 |

## 仍然没做的

| 方案里的东西 | 现状 |
|---|---|
| GPU（NVIDIA / AMD） | 本机没有可用的推理卡。模型已定 `qwen3.5:9b`（5.6 GB），但没有拉取也没有跑过：CPU 16 核跑 9B 达不到 §6.8 的 p95 ≤30 s，等卡到位再测。NVIDIA 用 `compose.nvidia.yml`，AMD 用 `compose.amd.yml`（ROCm）；本地模型路径目前只用桩服务验了请求与 JSON 契约 |
| 备份落外接 USB 盘 | 路径可配（`CLOUD_BACKUP_HOST_DIR`）；已用独立目录模拟外接盘跑通备份与恢复演练，插真盘只改环境变量 |
| 每周副本的异地存放 | 加密副本已做（gpg AES256），但"拷到另一块盘"属于运维动作，代码只负责生成 |
| 多租户 | 明确不做（方案里也不在范围） |
| 本地模型未跑 | 已定 `qwen3.5:9b`，镜像与模型都没拉；p95 与输出质量等 GPU |
| 性能基线 | 本机 `/overview` p95 200 ms、`pg_dump` 0.3 s；目标机 72 h 未测 |
| Postgres 卷静态加密 | `scripts/setup_encrypted_volume.sh` 支持 loop 文件或真实块设备；默认仍是命名卷，生产要按脚本挂 LUKS 并把 `CLOUD_PGDATA` 指过去（本机只做了 `--dry-run`，没真格式化盘） |

演示数据由 `cloud/seed.py` 生成，**不是真实上报**；默认不写入。要演示用
`CLOUD_DEMO=1 CLOUD_AUTOSEED=1 ./run.sh`，清掉种子边用 `scripts/reset-demo.sh`。

端侧（另一个仓）还缺 §3 的 data_schema / DB API v3、§4 的 HyperVisor 聚合与上报、
§5.10 的 headless、§8 的 device_salt 与 L1-out；云这边收得到契约，但真实终端还发不出来。

演示模式下，另外两个边由 `cloud/jobs.demo_heartbeat()` 每 15 分钟补一次收件记录，
只更新 `last_seen` 与 `reports`，不改日聚合、不伪造告警。接真机时保持 `CLOUD_DEMO=0`（现在的默认值）。

## 本机还能补的，和只能等硬件的

| 项 | 本机能否完成 | 现状 |
|---|---|---|
| 逐设备 MQTT ACL | ✅ 已完成（在边仓） | `scripts/verify_acl.sh`：边 CA 现签证书连 8883，自己前缀能发能收，别人前缀与通配订阅被拒 |
| 性能基线（§11.2 / §11.3） | 能，已测一轮 | 边 `/overview` p95 338 ms、云 `/overview` p95 200 ms、`pg_dump` 0.3 s、各容器内存均低于限额；CPU/72 h 需在目标机复测 |
| 同意开关落地 | ✅ 已完成（在边仓） | 关 `group_analysis` → 边回「样本不足」；关 `personalization` → 报表不带 advice/词频；变更写审计 |
| 公网边界自检 | ✅ 已完成 | `scripts/verify_exposure.sh`：8443 只通两条路由，其余 403，无客户端证书连不上；443 内网照旧 |
| 本地 9B 模型 | 不能 | 无 NVIDIA 显卡，模型 5.6 GB，等 GPU |
| 双网 30 s / 10 用户轮换 / 72 h | 不能 | 需要三台终端 |
| 端侧 §3 / §4 | 不在本仓 | 已分发给端仓 |
| 备份异地 | 不能 | 需要第二块盘 |

## 目录

```
cloud/         API、存储、AI、鉴权、调度、备份
web/           Vue 3 + Vite 前端：M3 token、ECharts、拓扑缩略图
contracts/     ai 契约、示例、OpenAPI、vendor 副本
tests/         摄取 / AI / 鉴权 / 告警
docker/        compose、Caddyfile
scripts/       vendor 契约同步、备份
docs/          截图
data/          运行期数据，不进仓库
```
