# 本地视频工具：B站 AI 字幕 + 视频内容提取器

仓库包含两个共用同一套本地语音模型/环境的工具：

| 工具 | 做什么 | 入口 |
| --- | --- | --- |
| **B站 AI 字幕（v0.1.0）** | 给没有字幕的B站视频加一层自动生成、跟随播放的本地字幕；切换分P或下一个视频自动续接，不用刷新。 | `start-backend.bat` + 浏览器扩展 |
| **视频内容提取器（v0.3.0）** | 给一个视频链接，生成**不摘要**的内容档案：完整语音转写（含词级时间、置信度）、关键屏幕画面、屏幕 OCR、**B站接口返回的全部弹幕原文及原始 protobuf**、元数据、覆盖范围；默认保留原始音视频流。 | `extract-video.bat` 或 `extract_video.py` |

下文先介绍 **B站 AI 字幕扩展**；视频内容提取器有[单独的详细说明](VIDEO_EXTRACTOR.md)。

> 非哔哩哔哩官方项目。仅供个人学习、无障碍观看等用途使用；请遵守B站用户协议和视频内容的版权要求，不要用本项目批量下载或传播受版权保护的视频、音频或字幕。

## 功能

- **边识别边出字幕**：`faster-whisper` 按语音窗口产出带时间轴的结果，扩展马上显示，不必等整个视频识别完。
- **切换分P不用刷新**：扩展每 400ms 核对 URL 里的 BV 号和 `?p=`。分P变化时取消旧任务，自动为新分P开始。
- **跟随播放器**：字幕由 `video.currentTime` 驱动，支持暂停、拖动进度、倍速和网页全屏。
- **本地缓存**：按“BV 号 + 分P + 语言 + 模型”保存，同一个视频再次打开时直接读缓存。
- **只在本机处理**：后端只监听 `127.0.0.1:8765`，音轨临时下载、识别后删除，不上传音频或字幕，不读取B站 Cookie。
- **简单可改**：纯 JavaScript 的 Manifest V3 扩展 + FastAPI 本地服务；没有构建步骤。

## 环境要求

- Windows 10/11（当前发布包只在 Windows 上测试过）
- Python 3.11 x64
- Microsoft Edge 159+ 或 Google Chrome 159+（开发时验证用的是 Chromium 160）
- 约 1.2GB 空闲磁盘（虚拟环境、模型和可选测试浏览器）
- 第一次识别时建议至少 8GB 空闲内存；使用 CPU int8 推理

macOS / Linux 的核心 Python 代码和扩展本身没有平台绑定，但启动脚本和安装脚本目前只提供 Windows 版本，未做验证。

## 安装（Windows）

```powershell
git clone https://github.com/kkps980/bili-ai-subtitles.git
cd bili-ai-subtitles
powershell -ExecutionPolicy Bypass -File scripts\setup-backend.ps1
```

`setup-backend.ps1` 会创建 `backend\.venv`、安装 `backend\requirements.txt`，再从 `hf-mirror.com` 直接下载 `Systran/faster-whisper-small` 的模型文件到 `backend\data\models\faster-whisper-small`（约 486MB），并逐个校验文件长度和 SHA-256。也可以分两步运行 `setup-backend.ps1` 与 `setup-model.ps1`。

如果还要使用**视频内容提取器**（关键帧 + OCR + 全量弹幕），再运行一次：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup-extractor.ps1
```

然后双击 `extract-video.bat` 粘贴视频链接，或运行：

```powershell
backend\.venv\Scripts\python.exe extract_video.py "https://www.bilibili.com/video/BV1cK4y1L7Am/?p=64"
```

输出在 `outputs/<视频ID>/`，建议先看 `timeline.md`。详见 [VIDEO_EXTRACTOR.md](VIDEO_EXTRACTOR.md)。

### 作为 DSH 插件使用（让其他会话也能调用）

`dsh-plugin/` 是一个 DeepSeek Harness 插件包（Host + Client）：给当前 DSH profile 的所有会话增加模型工具 **`extract_video_content`**，同时在 DSH **设置 → 视频提取器** 里增加一个可视化页面。插件本体很薄：校验参数、串行排队、调用本仓库的 `extract_video.py`。Agent 路径只把结果摘要和文件路径返回给模型，GUI 路径则显示进度和结果预览；两者共用同一个任务队列，都不会把全文/弹幕塞进模型上下文。

- 在 DSH 的插件管理页选择“添加插件/从本地目录安装”，目录选 `<repo>/dsh-plugin`；或让有插件管理工具的会话执行 `plugin_manager install_bundle` 指向该目录。
- **直接点页面操作**：打开 DSH 设置，选择“视频提取器”。粘贴链接、选择语言/画面/弹幕/保留原始媒体等选项，点“开始提取”；页面显示当前阶段、进度、用时和可展开日志，完成后显示统计、提示和输出路径，并可切页预览时间线、逐字稿、弹幕、屏幕文字和关键帧总览。页面有“打开输出文件夹”和“复制输出路径”按钮。
- 安装后在一个新会话里直接说：“用 extract_video_content 提取这个视频链接：https://…” 即可。也可以显式指定 `language`、`includeVisual`、`includeOcr`、`includeDanmaku`、`keepMedia`、`videoHeight`、`maxFrames`、`outputDir`。
- 插件把任务输出放到 `outputs/<视频ID>/`（默认保留原始媒体流，可关闭），返回 `timeline.md`、`transcript.md`、`danmaku.md`、`README.md`、`manifest.json` 的绝对路径。
- 运行前提：本仓库位于插件的父目录，且 `backend\.venv` 与模型已安装；若把插件搬到别处，在插件配置里设置 `projectDir`（可选 `pythonPath`）。详细说明见 [dsh-plugin/README.md](dsh-plugin/README.md)。
- 由于要跑本地 CPU 语音识别，工具调用会等待完成，可能需要几十秒到数分钟；同一插件的多个调用会在本机串行执行，避免多个会话同时抢 CPU。

### 加载浏览器扩展

1. 打开 Edge 的 `edge://extensions`，或 Chrome 的 `chrome://extensions`。
2. 打开页面上的“开发人员模式”。
3. 点击“加载解压缩的扩展”。
4. 选择仓库里的 **`extension` 子文件夹**（里面能直接看到 `manifest.json`），不要选仓库根目录。

加载完成后，在B站页面刷新一次，让扩展注入当前页面。之后就不需要再刷新了。

## 使用

1. 双击项目根目录的 `start-backend.bat`。看到 `Application startup complete` 表示本地识别服务已启动；窗口要一直开着，按 `Ctrl+C` 或关闭窗口即可停止。
2. 打开普通B站视频，例如 `https://www.bilibili.com/video/BVxxxxxxxxxx/?p=1`。播放器右上角会出现一个 **AI 字幕** 胶囊按钮。
3. “自动开始字幕”默认打开，并且默认识别语言是“中文”；打开视频或切换分P后会自动开始，不用点按钮或刷新。第一次识别通常要十几秒才出现第一批字幕，之后分批更新。
4. 点击播放器上的 AI 字幕胶囊可展开面板：查看进度、停止生成、重试、重新生成，或打开设置。
5. 点击扩展的工具栏图标可切换：自动开始、识别语言（中文 / 自动检测 / English / 日本語 / 한국어）、字幕字号。

如果 FluentRead 等扩展也在为B站视频生成字幕，建议先在它的菜单里关闭视频字幕，避免两套字幕叠加并争抢 CPU。

## 实测参考

开发机：Intel Core Ultra 5 125H（14 核 / 18 线程，纯 CPU）、31.5GB 内存、Windows，使用随附的 Whisper Small 模型。

| 项目 | 结果 |
| --- | --- |
| 首次加载语音模型 | 约 3.7 秒（后端启动时后台预加载） |
| 6 分 25 秒视频的首批字幕 | 启动识别后约 16 秒（含取音轨、VAD、模型计算） |
| 完整识别 6 分 25 秒音频 | 无其他负载约 4 分 12 秒；浏览器同时播放时约 5 分钟 |
| 同一视频第二次打开 | 约 0.04 秒命中本地缓存 |
| 真实页面切换分P | 点击右侧选集切换 P5 → P6 → P64，页面没有重新加载；约 1 秒内为分P自动开始新任务 |
| 流式产出 | 约 30 秒时已生成 11 条字幕，此时整段 11 分 24 秒还远未识别完 |

速度取决于 CPU 和其他程序的占用。首次识别时字幕是在追赶播放的：播放到 1.5× 时大致能保持领先或跟上，1× 会更宽裕；如果同时运行很多重任务导致字幕落后，可以暂停几秒等它追上。完整识别后缓存命中是瞬时的。

**准确度预期**：这里使用的是追求速度的 `Whisper Small`，不是逐字校对。中文课堂内容大体可读，但专业名词常出现同音错字。可用 `BILI_ASR_MODEL` 指向更高质量的 faster-whisper 模型目录，或用 `BILI_ASR_HOTWORDS` 给术语提示。大模型更准，但首次识别更慢，可能追不上 1× 播放。

### 已验证的范围

开发时用独立的 Chromium 配置加载扩展，实际操作了真实B站页面：

- 打开P5时自动开始并命中缓存；暂停到指定时间时字幕为对应句子，拖动进度字幕后自动更新。
- 在真实右侧“视频选集”中点击下一个分P：URL 在页面内变化，JS 标记确认文档没有重新加载；旧字幕状态被新任务替换，新分P自动开始；识别尚未完成时已经能读到新生成的短句。
- 再点击另一个更短的分P：同样无刷新切换，完成后字幕正常叠加，状态胶囊显示已完成。

端到端脚本在 `tests/e2e_extension.py`，它是联网的可选开发测试，不属于 CI。

## 工作原理

```mermaid
flowchart LR
    A[B站视频页] -->|BV号 + 分P| B[扩展 background.js]
    B -->|127.0.0.1:8765| C[本地 FastAPI 后端]
    C --> D[yt-dlp: 取当前分P音轨]
    D --> E[faster-whisper: VAD + 逐窗识别 + 词级时间戳]
    E -->|每识别完一个窗口就更新 cues| B
    B --> F[content.js: 按 video.currentTime 显示悬浮字幕]
    E --> G[本机字幕缓存]
```

1. **身份**：`content.js` 从当前 URL 算出一对稳定的 `(BV号, p)`。不依赖刷新，也不依赖B站页面事件。
2. **获取音轨**：后端用 `yt-dlp` 获取当前分P的最好音轨（只下载音频，默认不需要 ffmpeg）。只接受 `www.bilibili.com/video/BV…` 或 `av…` 链接。
3. **本地识别**：`faster-whisper` 的 CTranslate2 引擎在 CPU 上用 int8 推理，启用 VAD 和 word timestamps。每个识别窗口的结果实时加入任务快照。
4. **字幕整理**：`captioner.py` 按中文/英文显示宽度与时长拆成短句，保留词级起止时间，处理轻微重叠并写入 SRT/VTT。
5. **显示与缓存**：`content.js` 把字幕层放在 Shadow DOM 中，持续按 `video.currentTime` 二分查找当前字幕；完成后写入 `backend/data/cache`。同一视频下次打开时直接加载缓存。

## 目录

```text
extension/                 浏览器扩展（Manifest V3，纯 JS）
  manifest.json
  background.js            访问本地后端的 service worker
  content.js               SPA 身份追踪、自动任务、悬浮字幕、进度面板
  popup.html/js/css        工具栏弹窗
  options.html/js          使用说明与设置
backend/
  server.py                FastAPI 本机服务与 Origin 保护
  jobs.py                  单工作线程队列、任务快照、取消、缓存
  bilibili.py              URL 规范化与 yt-dlp 音轨下载
  asr.py                   faster-whisper 懒加载与逐窗口生成
  captioner.py             字幕拆分、时间轴整理、SRT/VTT
  videopack/                视频内容提取器
    source.py               yt-dlp 探测、音轨/视频流下载、元数据清洗
    transcribe.py           完整 ASR、原始段/词级/置信度
    visuals.py              PyAV 关键帧采样、RapidOCR、屏幕段、总览图
    report.py               timeline/transcript/manifest 等写入
    cli.py                  提取流程编排与命令行
  tests/                   单元测试 + 可选的后端 Origin 在线检查
  requirements.txt
extract_video.py            视频内容提取器入口
extract-video.bat           双击入口：提示输入链接并打开输出目录
requirements-extract.txt    提取器的额外依赖（RapidOCR/OpenCV）
VIDEO_EXTRACTOR.md          提取器详细说明、输出结构与限制
scripts/
  setup-backend.ps1        建 venv、装依赖、下载模型
  setup-model.ps1          从 hf-mirror 直连下载并校验模型
  setup-extractor.ps1       安装提取器额外依赖
start-backend.bat          启动本地后端
tests/
  e2e_extension.py         可选的 Playwright 真实B站页面端到端测试
  check_ui.py              可选的扩展弹窗/设置页冒烟测试
dsh-plugin/                 可选的 DSH 插件：注册 extract_video_content 工具，并提供“设置 → 视频提取器”GUI 页面
```

运行数据默认在 `backend/data/`：`models/` 是模型，`cache/` 是字幕缓存，`work/` 是临时音轨（任务结束自动清理），`logs/` 是日志。整个目录都被 `.gitignore` 排除；**不要提交到仓库**。

## 本地 HTTP API

只监听 `127.0.0.1:8765`，仅用于扩展与排障。没有账号鉴权：这是个人本机服务，不要做端口转发、反向代理或暴露到局域网/公网。后端会拒绝来自普通网页的浏览器 `Origin`，只允许 `chrome-extension://…`、`moz-extension://…` 和本机管理页来源；这能防止你访问的网站偷偷触发本机推理。

- `GET /api/health` → 模型加载状态、版本、是否正忙。
- `POST /api/jobs`，body `{"url":"https://www.bilibili.com/video/BV...?p=5","language":"zh"}`  
  返回任务快照。同一视频、语言、模型已在运行时复用任务；命中缓存时直接返回 done。
- `GET /api/jobs/{id}` → 快照：`state`(queued/running/done/error/cancelled)、`stage`、`progress`、`message`、`transcribedUntil`、`cues`、`error`。运行中 `cues` 也会增长。
- `POST /api/jobs/{id}/cancel` → 协作取消。
- `GET /api/jobs/{id}/subtitles.srt` / `.vtt` → 完整后导出。
- `http://127.0.0.1:8765/docs` → FastAPI 自带接口页。

## 配置

| 环境变量 | 默认 | 说明 |
| --- | --- | --- |
| `BILI_ASR_LANGUAGE` | `auto` | 仅当 API 请求没有传语言时使用；扩展默认传 `zh` |
| `BILI_ASR_MODEL` | `backend/data/models/faster-whisper-small` | 可改为本机其他 faster-whisper 模型目录或名称（如 `medium`、`large-v3-turbo`） |
| `BILI_ASR_THREADS` | 自动（当前机器为 14） | CPU 线程数；风扇太响可调小，例如 `10` |
| `BILI_ASR_BEAM_SIZE` | `5` | 束搜索宽度；设为 1 可能更快，但准确度会下降 |
| `BILI_ASR_HOTWORDS` | 空 | 逗号分隔的领域词，例如 `Kubernetes,kubeadm,kubelet,Pod,Node`，用于引导识别 |
| `BILI_ASR_PORT` | `8765` | 改端口时需同步修改 `extension/background.js` 的 `API_BASE` 与 `extension/manifest.json` 的 `host_permissions` |
| `BILI_ASR_PRELOAD` | `1` | 设为 `0` 可关闭启动时预加载模型 |
| `BILI_AI_MAX_SECONDS` | `14400` | 单个视频允许的最长秒数 |

在 `cmd` 里先设置再启动：

```bat
set BILI_ASR_THREADS=10
set BILI_ASR_HOTWORDS=Kubernetes,kubeadm,kubelet,Pod,Node
start-backend.bat
```

## 已知限制与排查

- **仅支持普通视频页**：`www.bilibili.com/video/BV…`（或 av 号）及其分P。直播、番剧、付费课程、受 DRM/地区限制或需要登录的音轨不处理。
- **不导入平台自带字幕**：本扩展的定位是“没有字幕时本地生成”。如果视频本身有平台字幕，可能与原生字幕同时出现，在播放器面板里停止本扩展的字幕即可。
- **全屏**：退出系统原生视频全屏后字幕层会恢复。如果原生全屏进入的是 `<video>` 元素本身而非播放器容器，悬浮字幕可能不可见；这种情况请使用B站播放器内全屏/网页全屏。
- **顺序识别**：从头到尾按窗口顺序处理，不是优先识别当前拖动位置；完成后拖动任意位置都即时对齐。进度落后时先暂停等字幕追上。
- **专业词错字**：见上文的模型说明与 `BILI_ASR_HOTWORDS` / `BILI_ASR_MODEL`。
- **加载扩展报“清单文件丢失或不可读取”**：选错目录了，要选仓库里的 `extension` 子文件夹，而不是仓库根目录。
- **面板提示无法连接本地服务**：确认 `start-backend.bat` 窗口还开着；点击扩展的 ↻ 或面板里的“重试”。如果刚改过后端代码，需要重启后端。
- **端口被占用或被恶意软件占用**：用 `netstat -ano | findstr :8765` 查看监听进程；不要随便把本地服务绑定到 `0.0.0.0`。

## 开发与测试

```powershell
cd backend
.venv\Scripts\python.exe -m unittest discover -s tests -q
```

`test_core.py` 是 8 个纯单元测试；`test_videopack.py` 覆盖提取器的 OCR 行聚合、屏幕去重、置信标记、元数据清洗与 Markdown 渲染；`test_server_security.py` 需要后端正在 127.0.0.1:8765 运行，否则会自动跳过。

可选的浏览器端到端测试：

```powershell
backend\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
backend\.venv\Scripts\python.exe -m playwright install chromium
$env:PLAYWRIGHT_BROWSERS_PATH = (Join-Path $PWD '.browsers')
backend\.venv\Scripts\python.exe tests\e2e_extension.py
```

测试会启动独立临时 Chromium 配置，不会碰你日常的 Edge 配置。它访问真实B站页面，可能因站点改版或网络变化而失败，因此不放进 CI；CI 只跑离线单元测试和语法检查。

## 许可

本项目以 [MIT License](LICENSE) 发布。第三方依赖及其许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。`Systran/faster-whisper-small` 模型的许可为 MIT；模型权重不包含在本仓库中，由安装脚本从镜像下载并校验。

## 致谢

- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) 和 [CTranslate2](https://github.com/OpenNMT/CTranslate2)
- [yt-dlp](https://github.com/yt-dlp/yt-dlp)
- [FastAPI](https://fastapi.tiangolo.com/) / [Uvicorn](https://www.uvicorn.org/)
- [RapidOCR](https://github.com/RapidAI/RapidOCR)（本地屏幕文字识别）
- 以及 Whisper 和 `Systran/faster-whisper-small` 模型作者
