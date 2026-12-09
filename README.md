# 口试训练台 · Oral Exam Console

**v1.0.0** · 由 **Boris Wang** 依据「英语大练兵」要求设计

按你的 45 分钟考试结构做的本地训练系统：**听力复述 → 10 分钟宣讲 → 客户问答**，三段都计时、录音、转写、出诊断。

- 录音、转写、语速/停顿/清晰度：**全在本机**（faster-whisper CPU）
- 内容评语、语言修正、客户追问：DeepSeek（文本出网，音频不出）
- 地址：**http://127.0.0.1:8770**（只绑本机）

---

## 学员账户

打开 8770 先选学员。默认账号：

| 名字 | 初始密码 |
|---|---|
| **boris** | **oral2026** |

- 进去后在「设置 → 学员账户」可以改密码（原密码留空 = 首次设置）
- 右上/左侧底栏显示当前学员，点「退出」换人
- 登录页可以「新建学员」，新学员密码可留空（本机自用场景）

数据隔离：每个学员一条独立目录，互不可见。

```
data\users\u_default\        boris
data\users\u_xxxxxxxx\       其他学员
    trainer.sqlite3          练习记录
    vocab.json               生词本
    pitches.json             宣讲材料
    recordings\              录音
```

**共用**的只有：新闻素材库 `data\news\`、词义缓存 `data\words.json`、DeepSeek key `.env`。

安全边界：这是「本机多学员」的锁，不是互联网级认证——cookie 用 HMAC 签名、密码 sha256 存储，但没有 HTTPS，别把 8770 暴露到公网。

删掉一个学员 = 删除它那整个目录（`data\users\<id>`），连同记录和录音一起消失。

## 启动

```powershell
cd D:\english-speech
.\scripts\start-console.ps1     # 只起训练台
.\scripts\start-all.ps1         # 训练台 + 发音打分（OpenPronounce 8771）
```

关掉浏览器不等于关服务；要停就 `Get-NetTCPConnection -LocalPort 8770 | % { Stop-Process -Id $_.OwningProcess -Force }`。

---

## 三段怎么用

### 1. 听力复述（10′）

1. 选一条素材（已预置 3 条 5 分钟的 NPR 新闻）
2. 点「开始播放」，只听一遍，倒计时按音频时长走
3. 听完 → 20 秒准备 → 自动开始录音，**5 分钟**，说满 automatic 停
4. 提交后 20-40 秒出诊断：

| 输出 | 含义 |
|---|---|
| 要点覆盖 6/9 | 每条「必须提到的事实」命中没有，漏掉的逐条列出 |
| 事实错误 | 你说错了什么、原文是什么（例如把 "at least 18 months" 说成 "about 18 months"） |
| 观点结构 | 立场 / 理由 / 例子 三样齐不齐，strength 评级 |
| 语言修正 | 引用你的原话 → 问题 → 更自然的说法 |
| 语速 / 填充词 / 最长停顿 | 本地测的，不看模型 |

快捷键：录音页 **空格** = 开始 / 停止。

### 2. 宣讲（15′ = 10′ 讲 + 5′ 缓冲）

**题库模式**（默认 10 题）：牛扒、所在城市、一件艺术品、你的公司、技术方案、项目复盘、产品发布、你的岗位、一次旅行、你敬佩的人。每题自带中文提示、英文原题、7–8 个「必须讲到的要点」。点「开始宣讲」直接进计时。

**自备材料**：上传 `txt / md / docx / pdf`，或直接把稿子粘进去 → 系统自动提取要点和分段建议 → 讲完按这些要点打分。

两种模式都是：顶部显示当前段落与倒计时，每讲完一段点「下一段」，总时长到 **10:00 硬停**并自动提交。

出诊断：**要点覆盖 x/y（逐条列出，命中的引用你的原话）**、每段实际用时 vs 目标、结构（开场/过渡/收尾）、客户视角评价、客户最可能追问的 3 个问题。

### 3. 客户问答（15′）

1. 选评委人设：CTO（技术细节）、采购（价格/竞品）、运维（半夜坏了谁修）、总监（时间线/风险）
2. 可选把某份宣讲材料带进去，评委会问"这方案对我们意味着什么"
3. 每题：点录音 → 说 60-90 秒 → 提交 → 转写 + 下一问（自动朗读）
4. 「结束并复盘」出：分数、B1/B2/C1、做得好的、丢分的、语言修正、客户信任感、完整对话

倒计时 15 分钟到点自动结束。

---

## 字幕与生词本

听力页点「CC 字幕」才显示原文（默认隐藏，听完再看更接近考场）：

- 衬线字体，按句排版，播放时**逐词变色**：未读灰蓝 → 已读亮蓝白 → 当前词琥珀高亮
- **点任意单词**弹出卡片：IPA、词性、中文、英英释义、在这句里的意思、例句
- 卡片底部「＋ 加入生词表」，加入后左侧导航「生词本」显示数量

生词本（`#vocab`）支持搜索、发音（Edge TTS 朗读单词）、删除；存在 `data\vocab.json`，不会因为重启丢失。查过的词缓存在 `data\words.json`，同一个词第二次点秒开。导出有三种：**Word / PDF**（A4 打印版，页头是学员名、导出时间、词数；每词带音标、中文、英文释义、原句）和 **CSV**（给 Excel）。

## 导出报告（Word / PDF）

练习结果页和记录详情页都有「导出 Word」「导出 PDF」。页头是文章标题，下面一行：日期 · 媒体 · 学员 · 练习时间 · 时长；正文依次是结果、要点覆盖（√/× 逐条，命中附原话）、观点、语言修正、升级一句、你的原话、下一步。

A4 版式，直接打印。文件生成在 `data\exports\`，文件名带标题和练习编号。PDF 用系统中文字体（微软雅黑/黑体，缺失时回退 STSong-Light），Word 用微软雅黑。

## 素材

**已预置**：3 条 NPR News Now（每天每小时更新，5 分钟，多话题）。

**每天换新素材**（一条命令，自动下载 + 转写 + 生成要点卡）：

```powershell
.\.venv\Scripts\python.exe scripts\fetch_news.py --feed "https://feeds.npr.org/500005/podcast.xml" --count 2 --source "NPR News Now"
```

**手动加**：素材库 → 上传 mp3/m4a/mp4/wav，或粘贴直链。长播客可以填「只取第 X 秒起、共 Y 秒」，只练中间 5 分钟。

> YouTube 在这台机器上会要求登录验证，所以预置用的是 NPR 播客（直链可用）。BBC 的 RSS `https://podcasts.files.bbci.co.uk/p02nq0gn.rss` 也能直接导。

---

## 分数怎么算

| 环节 | 本地测 | DeepSeek 评 |
|---|---|---|
| 复述 | 要点关键词命中、语速、停顿、填充词、识别置信度 | 覆盖质量、事实错误、观点三要素、语言修正 |
| 宣讲 | 分段用时、每段 wpm、停顿、填充词 | 结构、听众适配、收尾、可能追问 |
| 问答 | 每轮语速、词数、清晰度 | 追问质量、客户信任感、整体 band |

不填 key 也能用，会标注「本地评分」并少掉评语部分。

---

## 每天 45 分钟

| 时间 | 做什么 |
|---|---|
| 0-12′ | 听力复述一条，看完诊断后**重录一遍**（第二遍必须补上漏的点） |
| 12-28′ | 宣讲一遍（10′）+ 看分段用时，改掉超时的那段 |
| 28-43′ | 客户问答 15′，选昨晚那场的同一份材料 |
| 43-45′ | 记录页看一眼三项平均分，只记一个"明天改什么" |

考前两周，把宣讲材料准备到**两份**：一份客户方案，一份"介绍我所在的城市/一件东西"（评委可能指定通用题）。

---

## 隐私

| 内容 | 去哪 |
|---|---|
| 录音文件 | `data/recordings/`，只在本机 |
| 转写文本 | 本机 SQLite（`data/trainer.sqlite3`） |
| 上传给 DeepSeek 的 | 只有转写文字，不含音频 |
| 教练语音（Edge TTS） | 只有那句话的文字 |

关键词在 `.env`（`DEEPSEEK_API_KEY`），不进版本库。

---

## 排错

| 现象 | 处理 |
|---|---|
| 录不到音 | 地址栏左侧麦克风图标放行；`127.0.0.1` 是安全上下文 |
| 提交很慢 | 5 分钟录音转写约 40-60 秒（CPU small.en），正常 |
| 端口被占 | `Get-NetTCPConnection -LocalPort 8770 \| % { Stop-Process -Id $_.OwningProcess -Force }` |
| 日志 | `data\console.err.log` |
| 素材一直 pending | 看日志里的 ffmpeg 报错；`tools\ffmpeg\bin` 必须在 PATH（脚本已处理） |

---

## 目录

```
app/                训练台源码（FastAPI + 原生 JS）
  main.py           路由：复述 / 宣讲 / 问答 / 素材
  coach.py          DeepSeek 提示词（四套 JSON schema）
  news.py           素材导入：转码、截取、转写、要点生成
  scoring.py        本地测量：语速、停顿、覆盖
  static/           前端（index.html / app.js / style.css）
data/               SQLite、录音、素材、日志
scripts/            start-console.ps1、fetch_news.py、测试脚本
tools/ffmpeg/       ffmpeg 静态版
models/hf/          Whisper 权重
vendor/             OpenPronounce（发音打分，可选）
```

发音打分单独用 OpenPronounce：http://127.0.0.1:8771 —— 它给音素级的分数和"实际听到的音"，比这里的清晰度指标准。

---

## 部署到另一台机器（含本地 TTS）

### 一、拉代码

```bash
git clone https://github.com/boriswzb/oral.git
cd oral
```

### 二、装依赖

| 系统 | 一条命令 |
|---|---|
| Windows | `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1` |
| Linux / macOS | `bash scripts/setup.sh` |

脚本做五件事：建 `.venv` → 装 `requirements.txt` → 没有 `.env` 就从 `.env.example` 复制一份 → 下载 Piper 离线语音 → 预热 Whisper 模型。

手动等价：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env        # 然后填 DEEPSEEK_API_KEY
```

### 三、模型清单（不在仓库里，要下载）

| 组件 | 用途 | 体积 | 怎么装 |
|---|---|---|---|
| **faster-whisper `small.en`** | 本地语音识别（听写、复述转写） | ≈480 MB | 首次启动自动下到 `models/hf/`；也可先跑 `python -c "from app import asr; asr.warmup()"` |
| **Piper `en_US-lessac-medium`** | 完全离线 TTS | ≈60 MB | `python -m piper_tts.download_voices en_US-lessac-medium --download-dir models/piper` |
| **ffmpeg** | 音频转码、素材截取、wav→mp3 | ≈80 MB | `apt-get install -y ffmpeg`，或放到 `tools/ffmpeg/bin/` |
| **Edge TTS 语音** | 在线神经语音（默认引擎） | 0（在线） | pip 装好 `edge-tts` 即用，需要联网，不需要 key |

> 换更大的识别模型：改 `.env` 里 `TRAINER_ASR_MODEL=medium.en` 或 `large-v3`（后者 ≈3 GB，CPU 上会很慢）。
> GPU：`TRAINER_ASR_DEVICE=cuda` + `TRAINER_ASR_COMPUTE=float16`，需要装好 CUDA/cuDNN。

### 四、本地 TTS 的三种模式

`.env` 里一行开关：

```ini
TTS_ENGINE=auto     # 默认
```

| 模式 | 行为 | 适用 |
|---|---|---|
| `auto` | 先用 Edge TTS（在线、免费、音质最好）；断网或失败时自动退到 Piper | 有网的办公机 |
| `edge` | 只用 Edge TTS，失败就报错 | 明确要求在线语音 |
| `piper` | **完全离线**，只用本地 Piper 模型 | 内网/无外网服务器、演示环境 |

Piper 相关配置：

```ini
PIPER_MODEL=models/piper/en_US-lessac-medium.onnx
# PIPER_BIN=/usr/local/bin/piper      # 不在 PATH 时指定
# FFMPEG_BIN=/usr/bin/ffmpeg
```

说明：Edge TTS 是微软的在线服务（免费、无需 key），**不是本地推理**；需要真正离线发音时用 `TTS_ENGINE=piper`。两者产出的音频都缓存在 `data/tts/`，同一句只合成一次。

### 五、启动

```bash
# Windows
powershell -ExecutionPolicy Bypass -File scripts\start-console.ps1

# Linux / macOS
bash scripts/start.sh

# 或者手动
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8770
```

打开 <http://127.0.0.1:8770>，用 `boris` / 初始密码登录（见仓库里 `data/users.json`；建议登录后立刻在「设置 → 学员账户」改掉）。

### 六、仓库里有什么

- `app/` `content/` `scripts/` `requirements.txt` `README.md`
- `data/news/`：18 条素材（mp3 + `index.json`，含转写、要点、日期、媒体），≈40 MB
- `data/users/u_default/`：生词本（61 词）、练习记录（SQLite）、自备宣讲材料
- `.env.example`：配置模板

### 七、仓库里没有（也不应提交）

| 排除项 | 原因 |
|---|---|
| `.env` | 里面有 DeepSeek API Key |
| `models/` | Whisper + Piper 权重共 5 GB 以上 |
| `tools/ffmpeg/` | 二进制，各平台不同 |
| `data/users/*/recordings/` | 本地录音，≈124 MB，属于个人练习数据 |
| `data/exports/`、`data/tts/` | 可再生成的缓存 |

### 八、安全提醒

- `data/users.json` 里保存的是密码哈希（sha256，未加盐）。**仓库请设为 private**；公开前应删掉该文件并让系统重新初始化。
- 服务默认只监听 `127.0.0.1`。要让别的设备访问，用 SSH 隧道（`ssh -L 8770:127.0.0.1:8770 user@server`）或反向代理加 HTTPS，不要把 8770 直接暴露在公网。
