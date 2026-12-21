# 视频转文字（原视频内容提取器）

> 给一个视频链接，把里面说的话转成可读、可复制的文字。**只保存文字**，不保存音频、视频、图片或弹幕，也不生成摘要。

## 为什么只保留文字

这个工具的目标是省时间：没空逐段看的视频，先转成文字稿快速读完；需要时也可以把全文交给 AI 继续提问。原始音频、视频、关键帧和弹幕占空间、下载与识别也更慢，默认全部去掉。

## 输出

默认在 `outputs/<视频ID>/` 下只写这些文件：

```text
transcript.txt     识别出的全部文字，纯文本，每句一行；可直接阅读、复制给 AI
transcript.srt     带时间轴的字幕文件，可拖进支持 SRT 的播放器或编辑器
transcript.vtt     网页用字幕文件
manifest.json      很小的技术清单（标题、来源、统计、文件大小和 SHA-256）
```

**不会写入** `media/`、`frames/`、`raw/`、`danmaku.*`、`screen-text.md`、`timeline.md` 或 `README.md`。

音频只下载到 `backend/data/work/videopack_*/` 作为识别用的临时文件，识别结束（或失败/取消）后自动删除；不会复制进输出目录。不会下载视频流，也不进行抽帧、OCR 或弹幕请求。

## 安装（Windows）

在仓库根目录运行一次：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup-backend.ps1
```

它会创建 `backend\.venv`、安装 `backend\requirements.txt`，并下载/校验 `faster-whisper-small` 模型（`backend\data\models\faster-whisper-small`，约 464MB）。不再需要 RapidOCR、OpenCV 或关键帧依赖。`playwright` 现在是运行时依赖，用于抖音支持；它直接调用本机已安装的 Edge 或 Chrome，不需要另外下载测试浏览器。

## 使用

双击根目录的 `extract-video.bat`，粘贴视频链接回车；完成后会打开只含文字稿的输出文件夹。或者在 PowerShell 中运行：

```powershell
backend\.venv\Scripts\python.exe extract_video.py "https://www.bilibili.com/video/BV1cK4y1L7Am/?p=64"
```

指定输出目录或语言：

```powershell
backend\.venv\Scripts\python.exe extract_video.py "https://..." --out outputs\my-note --language auto
```

命令行参数：

```text
url                              视频链接（B站普通视频/分P已实测；抖音链接已支持；其它 yt-dlp 单视频）
--out DIR                        可选输出目录；默认 outputs/<视频ID>/，已存在则自动加 _2、_3...
--language zh|auto|en|ja|ko      语音识别语言，默认 zh
--model PATH_OR_NAME             可选：换用其它 faster-whisper 模型
--threads N                      可选：CPU 线程数
--open                           完成后打开输出文件夹
```

## 实测

用一个 6 分多钟的教程分P测试：只生成 `transcript.txt`、`transcript.srt`、`transcript.vtt` 和 `manifest.json`，总共几 KB 文本；输出目录里没有任何媒体或图片。`manifest.json` 记录原始语音段/短字幕条数、字符数、语言、覆盖率、低置信段数与文件哈希，GUI 和 Agent 工具会读取它并返回摘要与路径。

`transcript.txt` 保留 ASR 整理后的全部短句，不省略句子；`transcript.srt` / `.vtt` 保留逐句时间轴。低置信段只在清单计数与界面里提示，不插入文字内容中。

## 工作流程

1. **读取元数据**：B站等站点由 `yt-dlp` 探测；抖音则由本机 Edge/Chrome 无头打开视频页，读取页面自己的 `aweme/detail` 数据。两者都不下载成品媒体到输出目录。
2. **临时音轨**：下载当前视频/分P的音轨到临时工作目录（通常为 m4a），仅用于识别。抖音使用响应中的纯音频流（约 23MB/16 分钟），比下载整段视频小得多。
3. **本地识别**：`faster-whisper` 的 CTranslate2 引擎在本机 CPU 上用 int8 推理，启用 VAD 与词级时间戳；`captioner.py` 整理成短句与 SRT/VTT。
4. **只写文字**：`transcript.txt` 取所有短句的纯文字（无时间戳、无元信息头部）；同时写 SRT/VTT 和很小的 manifest。
5. **清理**：临时音轨和临时目录在 `finally` 中删除；输出目录不保存任何音视频或图片。

不会上传音频或文本。它只处理公开可访问的单个视频；不支持直播、播放列表、付费课程或 DRM 内容。抖音路径使用一次性的无头浏览器会话（临时配置、不读取你的浏览器登录状态）；若抖音触发验证或要求登录，可在网页里填写可选的 Cookie。填写的 Cookie 只保留在当前任务内存，用于该次任务的浏览器页面和音频请求，不写入文件、输出目录或日志。不抓取B站弹幕或平台自带字幕列表。

### 抖音链接说明

支持抖音视频分享短链（`v.douyin.com/...`）、`www.douyin.com/video/<数字ID>`，以及带 `modal_id=<数字ID>` 的链接；会先把它们解析成单个视频页再转写。只给 `www.douyin.com/jingxuan` 这样的推荐页没有指定视频，页面会提示改用单个视频链接。抖音页面若弹出验证/CAPTCHA 或要求登录，可能暂时失败。提取器只取该视频的标题、作者、时长与临时音轨，不保存 cookies 或详情 JSON。

## 速度与准确度

- CPU 转写通常需要几十秒到数分钟，取决于视频长度、CPU 与模型。6 分钟教程的转写约几十秒到几分钟；一次性长视频会按完整时长累积。
- 默认 `Whisper Small` 追求速度，中文课堂内容通常可读，但专业术语可能出现同音错字。可用 `--model` / `BILI_ASR_MODEL` 指向更大的 faster-whisper 模型，或用 `BILI_ASR_HOTWORDS` 提供术语提示（更慢）。
- 低置信段只是机器置信度提示，不等于事实错误；发重要内容给 AI 之前，建议快速扫读或用 `transcript.srt` 回看原视频核对关键段落。
- 无语音、音乐为主的视频可能只得到很少文字或空结果；`transcript.txt` 会明确写“没有识别出语音内容”。

## 浏览器图形页面（主要入口）

桌面上已经放好 **视频转文字** 快捷方式（开始菜单里也有）。双击图标，会在默认浏览器打开 `http://127.0.0.1:8790/`；若服务还没启动，它会用 `pythonw.exe` 在后台启动，不显示代码窗口。也可以在仓库里双击 `start-text-gui.bat`（有启动窗口，可按 `Ctrl+C` 停止）。快捷方式丢失时，重新运行 `powershell -ExecutionPolicy Bypass -File scripts\create-desktop-shortcut.ps1` 即可。

- 在页面里粘贴视频链接、选择识别语言，点“开始转文字”；遇到需要登录或验证的链接时，可在 **Cookie（可选填）** 框中粘贴浏览器复制的 Cookie 请求头（如 `SESSDATA=...`）。它只用于当前任务，不写入文件、输出或日志；留空就按公开页面尝试；
- 实时显示阶段、进度、用时和运行日志，可取消任务；
- 完成后**全文直接显示在页面中央**，点“复制全文”即可粘贴给 AI；**默认不向磁盘写入文字稿文件**；
- 只有点页面里的 **“生成文字稿”** 按钮时，才会在 `outputs/<视频ID>/` 写入 `transcript.txt`、`transcript.srt`、`transcript.vtt` 和很小的 `manifest.json`，并显示“打开输出文件夹”“下载 TXT”；重复点击不会重复生成；
- 侧栏保存本次服务运行期间的最近转写记录，点击即可重新查看。

这是一个独立的本地网页，不依赖 DSH：服务端 `backend/videopack/webgui.py` 只绑定 `127.0.0.1:8790`，前端在 `backend/videopack/webui/`，没有外部 CDN、字体或脚本。转写时的临时音轨和内部临时文字稿放在 `backend/data/work/`，读出内容后立即删除；`outputs/` 在点击“生成文字稿”之前保持为空。服务已在运行时再次双击快捷方式只会重新打开页面；要停止隐藏服务可结束 `pythonw.exe`，或改用 `start-text-gui.bat` 启动后按 `Ctrl+C`。若端口被占用，可运行 `python backend\videopack\webgui.py --port 8791 --open`。

浏览器页面和下面的 DSH 插件只是两个入口，最终都调用同一个 `extract_video.py`，输出同样的纯文字稿。

## DSH 插件与内置设置页面（备用）

仓库的 `dsh-plugin/` 同时提供：

- **设置 → 视频转文字 / Video to text** 页面：输入链接、选语言、看进度和日志、取消、完成后预览并复制全文、打开输出文件夹（这个 DSH 内置入口会直接保存文字文件；日常使用以上面的独立页面为准）；
- 所有会话可用的 Agent 工具 `extract_video_content`：参数只有 `url` 和 `language`，返回文字稿/字幕文件路径与统计。

两者调用同一个任务管理器和串行队列。插件安装与配置见 [dsh-plugin/README.md](dsh-plugin/README.md)。

## 文件与测试

```text
extract_video.py              入口
backend/videopack/cli.py      参数解析、流程、临时音频清理
backend/videopack/source.py   yt-dlp 探测与临时音轨下载
backend/videopack/douyin.py   抖音链接的无头浏览器解析与纯音频流临时下载
backend/videopack/transcribe.py  完整 ASR、置信度
backend/videopack/report.py   transcript.txt / SRT / VTT / manifest
backend/tests/test_videopack.py  置信度、元数据、纯文字输出测试
dsh-plugin/                   DSH Host+Client 插件（工具 + GUI）
backend/videopack/webgui.py   浏览器 GUI 的本地 HTTP 服务与任务队列
backend/videopack/webui/      index.html / styles.css / app.js / icon.svg
backend/videopack/webui/video-to-text.ico  快捷方式图标
start-text-gui.bat            双击启动浏览器 GUI 并打开页面
scripts/create-desktop-shortcut.ps1  生成桌面/开始菜单快捷方式
```

```powershell
backend\.venv\Scripts\python.exe -m unittest discover -s backend\tests -q
```

视频转文字的单元测试不联网、不需要模型；`test_server_security.py` 的 7 项需要本地字幕后端在 `127.0.0.1:8765` 运行，否则会跳过。DSH 插件离线冒烟测试：

```powershell
node dsh-plugin/smoke-test.mjs
```

## 边界与许可

- 仅 Windows 脚本已实测；yt-dlp 支持的其它站点走通用路径。
- 建议仅在个人学习、无障碍阅读等用途处理你有权使用的视频；全文可能受版权约束，分享前确认许可。
- 不绕过付费、登录、DRM 或地区限制；不做历史弹幕归档、屏幕 OCR 或画面摘要。
- `outputs/`、`backend/data/`、`.venv`、`.browsers` 都被 `.gitignore` 排除，不会提交到仓库。
