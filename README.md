# 拍摄飞机助手 · LiveryTrace

自托管的拍机工具（布局适配手机竖屏、横屏与桌面）：**按机场查出当天值得拍的彩绘/稀有飞机**、**判断当前使用跑道与光线**、整理涂装库。

## 功能

| 页面 | 做什么 |
|---|---|
| **看板** `/` | 选机场 + 日期（今天/明天/昨天），列出全部航班；「只看彩绘 / 稀有」开关**在浏览器里即时过滤**（不再回后端）；同时查看到达与起飞时，列表按「到达（落地）／起飞（离港）」两组分区显示。卡片带实拍图、注册号、机型、航司、时刻（当地 + UTC）。看板结果缓存到 SQLite，**缓存时长在设置里可改**，源站临时不可用时回退到上一份缓存。侧栏还有「跑道与机位」摘要和「当前空域」实时统计。 |
| **图鉴** `/catalog` | 379 架彩绘机的展柜式名录：搜索彩绘名/航司/注册号、左右轮播、键盘与滑动操作、点开看详情（含缺失字段说明、图片来源标注、示例航班带快照日期）。页面顶部可一键「同步官网名录」直接向飞常准案例页抓取最新清单。 |
| **机位** `/spots` | 跑道几何 + 实时风况 → 推荐使用中的跑道端与逆风分量，附日出日落；机位**由你自己在地图上选点保存**（不再自动推算坐标）。 |
| **当前空域** `/airspace` | 以机场为中心（默认 100 km、可选 50–200）在地图上显示在空飞机实时位置，命中涂装库的标红并列入右侧「在空彩绘机」；半径、刷新间隔、底图图层都可改，支持手动「刷新位置」与按间隔自动刷新。数据来自 adsb.lol 与飞常准 ADS-B，注册号缺失时按航班号历史推测并标「推测」。 |
| **涂装库** `/liveries` | 注册号 ↔ 涂装的自维护库（内置 41 条种子，可一键把图鉴 366 条全部并入，当前 379 条），可增删改；支持 **JSON 导入/导出**（导出即备份，导入可合并或覆盖，带新增/更新/跳过预览）。 |
| **日志** `/logs` | 每次对外请求的 provider / URL / 状态码 / 耗时 / 错误原因，支持按源与关键词筛选、只看失败、实时刷新；密钥不落日志。 |
| **设置** `/settings` | 每个数据源的开关、优先级、超时、接口地址、密钥，带「测试连接」；**多用户与权限**（管理员 / 只读）；改自己的密码；底图切换；看板缓存时长、空域半径与自动刷新间隔；清缓存。 |

## 快速开始（Docker）

```bash
cp .env.example .env        # 可选：填密钥 / 换镜像源
docker compose up -d --build
# 打开 http://localhost:80
```

**默认账号 `admin` / 密码 `admin`**，登录后请立刻到「设置 → 账号与安全」修改。只在本机调试时可以设 `LT_AUTH=off` 关掉登录。

**多用户**：管理员在「设置 → 用户与权限」里建账号、改角色、重置密码、删号。角色只有两种——

- **管理员**：全部权限（含涂装库、日志、设置）
- **只读**：只能看 **看板 / 图鉴 / 机位 / 空域** 四个页面

**配置**：配置、缓存、涂装库、日志都在 `./data`，重建镜像不丢。

存储位置都可以用 `.env` 调：

| 变量 | 默认 | 作用 |
|---|---|---|
| `LT_DATA_VOLUME` | `./data` | 宿主机上的数据目录（配置 / SQLite / 缓存） |
| `LT_PORT` | `80` | 映射到宿主机的端口 |

容器内还支持 `LT_DATA_DIR` / `LT_DB_PATH` / `LT_PHOTO_DIR` / `LT_TRACK_CACHE_DIR` 精细改路径；当前实际生效的路径可以在「设置」页底部和 `/api/health` 的 `paths` 里看到。

> 国内网络构建慢时，在 `.env` 里取消 `NPM_REGISTRY`、`PIP_INDEX_URL` 两行注释。

## 本地调试

```bash
# 后端
cd backend
python -m venv .venv && .venv/Scripts/activate     # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple/
uvicorn app.main:app --reload --port 8000

# 前端（另开一个终端）
cd frontend
npm install --registry=https://registry.npmmirror.com
npm run dev        # http://localhost:5173 ，/api 已代理到 8000
```

Vite 开发端口也是同源代理，登录 Cookie 直接可用；需要从局域网别的机器访问时用 `npm run dev -- --host`。

## 数据源

| 能力 | 源 | 需 Key | 覆盖 | 说明 |
|---|---|---|---|---|
| 时刻表 | **飞常准 Aviation MCP** | 是 | 任意日期 | `ai.variflight.com` 的 MCP（JSON-RPC）服务，`searchFlightsByDepArr` 按机场查直飞航班，含机型与计划/实际起降；按积分计费 |
| 时刻表 | Flightradar24 `airport.json` | 否 | 今日起数日 | **所有请求都必须经 `proxy` 中转**（默认 `https://r.jina.ai/`，支持 `{url}` 占位符），不直连——直连会被 Cloudflare 403 |
| **实时空域** | **adsb.lol（免密钥）** | **否** | 当前时刻 | 社区 ADS-B，零配置即可查机场周边在空飞机；欧洲/北美密，中国大陆稀疏 |
| **实时空域** | **飞常准 ADS-B 开放接口** | **是** | 当前时刻 | `POST /api/auth/token` 换 accessToken，`POST /api/aircraft-position/in-circle` 拉机场周边飞机；只返回位置/高度/航班号 |
| **跑道** | **OSM Overpass** | 否 | 全球 | 取 `aeroway=runway` 几何、编号、长度、方向，缓存 30 天 |
| **风况** | **Open-Meteo** | 否 | 全球 | 10 米风、阵风，缓存 10 分钟；用来算逆风分量选跑道 |
| 照片 | Planespotters | 否 | 全球 | 缩略图与大图下载到本地缓存，离线也能显示 |

同一能力内按「优先级」串行降级，未配置密钥的源直接跳过，每次尝试都写进 `/api/logs`。

**FR24 必须走代理**：所有 FR24 请求都经设置里的 `proxy` 中转（默认 `https://r.jina.ai/`，支持 `{url}` 占位符），不再直连——直连会被 Cloudflare 403。代理不可达时会在日志页明确报错，并冷却 5 分钟再试。其余数据源一律直连，HTTP 层默认 `trust_env=False`（环境变量里的 `HTTP_PROXY/HTTPS_PROXY` 不会劫持上游请求，除非显式 `LT_ALLOW_ENV_PROXY=1`）。

### 飞常准 Aviation MCP 怎么配

1. 到 <https://ai.variflight.com/keys> 创建 API Key（新用户有体验额度，按积分计费）；
2. 设置页 → 数据源 → **飞常准 Aviation MCP 时刻表**，填入 API Key 并「测试连接」——测试只调用免费的 `tools/list`，会告诉你是否连通、是否包含 `searchFlightsByDepArr`；
3. 或写进 `.env`：`VARIFLIGHT_AI_KEY=...`。

服务是标准 MCP（streamable HTTP + JSON-RPC），首次调用会 `initialize` 并复用 `Mcp-Session-Id`。返回值可能是 `application/json` 也可能是 SSE，两种都做了兼容；工具返回的文本若是「说明 + ```json 代码块」也会被解析出航班数组。**没有 Key 时该数据源会被跳过并写明原因，不会编造航班。**

### 飞常准 ADS-B 怎么配

在飞常准开放平台拿到 `clientId` / `secretKey` 后，二选一：

- 设置页 → 数据源 → **飞常准 ADS-B**，填两个字段并保存；
- 或写进 `.env`：`VARIFLIGHT_ADSB_CLIENT_ID` / `VARIFLIGHT_ADSB_SECRET_KEY`。

服务端会缓存 accessToken（TTL = `expiresIn - 90s`），遇到 401 强制刷新并重试一次。错误码映射：401 token 无效、402 余额不足、403 账户不存在、404 接口未启用——都会原文显示在日志页，不会退化成假数据。**未配置凭证时，空域卡只显示「去设置填写凭证」，不会编造飞机。**

## 彩绘是怎么"预测"的

时刻表经常不给注册号，所以分三档，界面用徽章区分，不把猜测当结论：

| 档位 | 依据 |
|---|---|
| **确认彩绘** ★ | 拿到注册号，且命中涂装库 |
| **预测彩绘** ◇ | 没给注册号，但该航班近 45 天的历史注册号命中涂装库（本地 SQLite 累积） |
| **值得关注** · | 稀有/货机机型（747、A340、A380、An-124、C919…），暂无涂装证据 |

排序分 = 机型稀有度 + 涂装命中 50（预测命中 40）+ 货机 10。

### 图鉴名录从哪来

四层合并，缺字段就留空并写进 `missing`，绝不补造：

0. `$LT_DATA_DIR/painted_crawl.json` —— 抓取缓存。图鉴页点「同步官网名录」或 `POST /api/painted/refresh`，服务端会下载 `cmcp.variflight.com` 案例页随包发布的 HTML（`/implementation-cases/painted-aircraft/gallery-recreate.zip`），解析其中的 `const POOL` 数组，归一化后写入该文件，并返回与上次相比的**新增 / 更名 / 换图 / 未变**统计。也可直接跑 `python -m app.services.painted_crawl`。
1. `backend/app/data/painted.seed.json` —— 出厂快照（379 个注册号 / 366 张实拍外链，来源 cmcp.variflight.com 彩绘机案例页）；
2. SQLite 涂装库（本地核实过的条目，会补充航司 / 机型 / 备注）；
3. 可选补充快照 `backend/data/painted_aircraft.json` —— 想加机龄/关联航班时按 `GET /api/painted/status` 返回的 `template` 结构填写；页面会显示「快照 YYYY-MM-DD」徽章，没有快照的条目明确标注「无航班数据」。

> 爬虫只搬官方页面已发布的内容（注册号、涂装名、航司前缀、图片外链），不生成机龄与航班；页面改版或网络失败时接口返回 502 与原因，不会写出空名录。

## 跑道与机位

1. Overpass 拉机场周边 10 km 内 runway 的几何与 `ref`，算出方位与长度；
2. Open-Meteo 取实时风向风速，按**逆风分量最大**选跑道端（静风 <3 kt 时提示由流控决定，侧风 >25 km/h 提示运行限制）；
3. NOAA 太阳位置算法给出太阳方位/高度角与日出日落，用来判断什么时候顺光；
4. **机位不再由几何推算**：坐标由你自己在地图上选点保存，可以写名称、对应跑道、方位、最佳时段和备注。

> 早期版本会按「中心线延长 1.6 km / 接地带侧方 450 m」自动生成机位，但那些点常常落在围界内或不可达，已按需求移除。

## 地图

底图在设置页切换，全部无需付费：OpenStreetMap、CARTO（浅色/深色）、Esri 卫星影像、天地图、高德、腾讯。

- 数据是 WGS-84；选高德/腾讯会自动做 GCJ-02 纠偏（否则偏约 500 m），机位选点反向纠偏，其余底图原样绘制。
- 在中国大陆公开部署时，建议使用天地图/高德/腾讯等合规底图；OSM 系列更适合自用与境外区域查看。

## 接口

除 `/api/health`、`/api/auth/*`、`/api/docs` 外均需登录 Cookie（`LT_AUTH=off` 时不校验）。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/auth/me` | 当前登录状态、是否仍用默认密码 |
| POST | `/api/auth/login` | 登录，下发 `lt_session` |
| POST | `/api/auth/logout` | 登出 |
| POST | `/api/auth/credentials` | 修改自己的用户名 / 密码 |
| GET/POST | `/api/auth/users` | 用户列表 / 新建用户（仅管理员） |
| PATCH/DELETE | `/api/auth/users/{username}` | 改角色或重置密码 / 删除（仅管理员） |
| GET | `/api/board?airport=PVG&date=&direction=both&only_special=1&refresh=0` | 机场看板 |
| GET | `/api/painted?q=国航&airline=&limit=` | 彩绘图鉴名录 |
| GET | `/api/painted/status` | 名录覆盖率、抓取缓存、快照状态、补充快照模板 |
| POST | `/api/painted/refresh` | 抓取 cmcp 彩绘案例页并写入本地缓存，返回差异 |
| POST | `/api/painted/import-to-liveries?dry_run=0` | 把抓到的彩绘机全部写入本地涂装库（不覆盖已核实字段） |
| GET | `/api/adsb/nearby?airport=PVG&radius_km=30&refresh=0` | 机场周边实时飞机 + 彩绘匹配 |
| GET | `/api/airport/{code}/runways?at=&refresh=0` | 跑道、风况、光线、我的机位 |
| POST | `/api/spots` · DELETE `/api/spots/{id}` | 自定义机位 |
| GET | `/api/logs` · `/api/logs/stats` · DELETE `/api/logs` | API 拉取日志 |
| GET | `/api/airports/search?q=上海` · `/api/airports/{iata}` | 机场检索 |
| GET/POST/DELETE | `/api/liveries` | 涂装库增删查 |
| GET | `/api/liveries/export` | 导出涂装库 JSON（附件下载） |
| POST | `/api/liveries/import` | 导入涂装库 JSON（`mode=merge\|replace`，`dry_run` 预览） |
| GET | `/api/adsb/nearby?airport=PVG&radius_km=100&refresh=` | 在空飞机 + 涂装库匹配（缓存 60 秒） |
| GET | `/api/photo?reg=B-2006` | 机照（Planespotters） |
| GET/PUT | `/api/settings` | 配置读写 |
| POST | `/api/settings/test/{provider}` | 数据源连通测试 |
| POST | `/api/settings/cache/clear` | 清缓存 |
| GET | `/api/health` | 健康检查（公开，带 `auth_required`） |

交互式文档：`http://localhost:80/api/docs`

## 目录

```
backend/app/
  api/          board / painted / adsb / runways / livery / logs / settings / airports / auth
  providers/    基类 + fr24 / variflight / variflight_adsb / adsblol / opensky / planespotters / demo
  services/     schedule 降级链、predict 打分、geo 几何、runways 跑道与风况
                painted 名录合并、painted_crawl 官网抓取、painted_import 入涂装库、mcp JSON-RPC 客户端
  data/         机场库（6345 条 + 中文名）、彩绘快照 seed、涂装种子、机型稀有度、国家→时区
  auth.py       PBKDF2 哈希 + HMAC Cookie + 登录限速
frontend/src/
  views/        Dashboard / Catalog / Spots / Airspace / Liveries / Logs / Settings / Login
  components/   MapView / SpotMap / FlightCard / AltitudeChart / PhotoThumb / Lightbox / AirportPicker / TierBadge
```

## 测试

```bash
cd backend
LT_AUTH=off .venv/Scripts/python.exe -m unittest discover -s tests -t .
```

共 48 项，全部离线。覆盖鉴权（哈希、改密失效旧 Cookie、401→登录→200、管理员建号、只读账号写请求 403、最后一个管理员不可删/不可自降权）、MCP 时刻表解析（结构化/文本/代码块）、免密钥 adsb.lol、彩绘名录（条数、缺失字段不造假、官网 HTML 解析与缓存层优先级）、涂装库 JSON 导出/导入（干跑、合并、跳过坏行、导出文件回灌）、跑道几何（方位/逆风选跑道/太阳高度）、看板失败冷却按机场隔离、ADS-B 未配置不造假。

## 常见问题

**容器一直重启，日志里是 `Permission denied` / `unable to open database file`**

镜像自带入口脚本：容器先以 root 启动，把 `/data` 的属主改成运行用户，再降权到该用户跑服务，所以 **`./data` 是 root 建的也能直接用**，不需要手写 `chown`。

要换运行用户（例如宿主是 uid 1000）：

```ini
# .env
LT_UID=1000      # `id -u`
LT_GID=1000      # `id -g`
```

```bash
docker compose up -d        # 入口脚本会按新 UID chown，无需重建镜像
```

如果数据在旧目录里，用 `.env` 指过去即可：

```ini
LT_DATA_VOLUME=/home/ubuntu/LiveryTrace-0.3.0/data
```

> 注意：不要再给 service 加 `user:`，那会让入口脚本无法修正挂载目录权限。

**容器起来了但浏览器打不开**

- 宿主机端口是 `LT_PORT`（默认 **80**），容器内才是 8000：访问 `http://localhost`。
- `docker port liverytrace` 应显示 `0.0.0.0:80->8000/tcp`。
- 远程服务器需在安全组/防火墙放行该端口；端口被占用就改 `LT_PORT`。
- 先自查服务本身：`curl -I http://localhost:80/api/health` 返回 200 即后端正常。

**`permission denied while trying to connect to the docker API at unix:///var/run/docker.sock`**

当前用户不在 `docker` 组：`sudo usermod -aG docker $USER && newgrp docker`（或重新登录）。

## 已知限制

- **FR24 的 JSON 接口本身被 Cloudflare 护着**：走代理能取到，代理不可用时直连会 403。
- Overpass 公共实例首次查询 20–50 秒（之后缓存 30 天），首屏有骨架屏与说明；机场很新或很小众时可能没有 runway 数据。
- 彩绘名录的**机龄与关联航班**需要额外快照才有，默认不显示也不推测；ADS-B 接口只给位置/高度/航班号。
- 中国大陆上空社区 ADS-B 覆盖稀疏，历史轨迹可能缺失；彩绘预测依赖注册号，时刻表不给注册号时只能给出「预测」档。
- 单容器单进程、SQLite 存储，适合个人/小团队自托管；账号体系是「管理员 / 只读」两级，没有更细的按资源授权，并发很大时需换 Postgres。
- 涂装库靠人工核实维护（照片为准），换涂装的飞机会过时。
