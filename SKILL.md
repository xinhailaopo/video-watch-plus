---
name: "video-watch-plus"
description: "看视频与听声音：把视频/GIF/录屏同时翻译成「可核算的图版序列」与「可信度经过检验的音轨结论」，产出带时间戳的观看交付。视觉侧 ffmpeg 逐帧量测（切点/冻结/运动/像素突变/静音）→ 骨架优先采样 → 图版与位置映射 → 画面文字裁切放大读取；听觉侧先做声学侦察判定有无语音，再做 ASR 转写并做幻觉证伪；最后三路证据互校。含 Windows 一键环境安装与上游 vw.py 的两处 Windows 缺陷修补。Invoke when 用户要求看视频/看动图/分析录屏/GIF 拆帧/视频里发生了什么/某时刻画面是什么/把视频里的文字或语音转写出来/这条音轨里有没有人说话。"
---

# video-watch-plus — 看视频与听声音

把连续时间轴同时翻译成两份**可核算**的东西：一份是**离散图版序列**（给只有单帧视觉能力的模型），
一份是**经过检验的音轨结论**（语音 / 音乐 / 静音，以及可信的转写）。

**核心机理**：ffmpeg 看全部帧（零 token），我看其中几十帧，二者靠**时间戳**缝合；
声学层用纯物理量先判"有没有人声"，再让 ASR 回答"说了什么"。

**交付目标**：给出**人能用的观看结论**（完整描述 + 细节 + 带时间节点的转写），不是抖动审计。

本文件写给**执行这个技能的智能体**：下文"我"即执行者。

---

## 两条铁律（违反其一，结论就会是编的）

### 铁律一：图版里的文字一律不采信

实测两次：3×3 图版里 16px 的时间码我"读"出了九个不同值（回原图裁切放大后发现九格字面全同）；
另一次我"读"出一组结构规整的标题，放大后发现画面上根本没有这些字。

> **视觉在分辨率不足时不报"读不到"，它渲染一个合理内容。**

### 铁律二：音频域同样会幻觉，而且形态更隐蔽

实测：对一段**纯 BGM** 视频关掉 VAD 强制出字，Whisper 对三个**互不重叠**的时间窗输出了
**完全相同**的伪造字幕，而模型自报的 `no_speech` 概率高达 0.44–0.74。

> **没有语音时，ASR 会拿最常见的模板句填空。转写文本非空 ≠ 有语音。**

判定规则：**只要发现互不重叠的时间窗输出了相同文本，无论多通顺，一律判为幻觉。**

## 入口约定（不是铁律）：默认走本 skill，插件工具按需补位

机器上可能还装了 `video_index` / `video_zoom` / `video_storyboard` 这类插件工具。**默认从本 skill 开工**
（量测、声学侦察、幻觉证伪只有这里有），但**哪边顺手用哪边**——不必为了守规矩多绕一跳，
也不必因为工具表里摆着就改用插件当主力。

例外情形（这些直接调插件，不用先跑本 skill 的对应步骤）：

- 要整片格点时间轴（第 k 格 = 第 k 秒）→ `video_index`
- 某处字太小、需要区域放大 → `video_zoom`
- 只知道"大概在中间讲过某概念" → `video_locate`

两条底线仍然生效：**插件雪碧图里的小字一律不回读**（铁律一同等适用），
**插件给的抽帧不能替代声学侦察与幻觉证伪**（铁律二）。

---

## 环境

```powershell
# Windows 一键装（ffmpeg 完整构建 + ImageMagick 7 便携版 + 用户级配置 + 环境变量）
powershell -ExecutionPolicy Bypass -File scripts\setup-windows.ps1 -VwPy vendor\vw.py
python vendor\vw.py doctor
```

macOS / Linux：`brew install ffmpeg imagemagick` 或 `apt install ffmpeg imagemagick`，
再把 `vendor/vw.py`、`scripts/audio_probe.py` 的 ffmpeg 路径指过去即可。

音频侧可选依赖：

```bash
pip install faster-whisper "av<19" numpy
```

> **`av<19` 不能省。** faster-whisper 1.2.1 调用 `av.open(..., metadata_errors=...)`，
> 而 PyAV 19 已移除该参数，装最新的 av 会在转写时直接 `TypeError`。
> 国内环境还需 `HF_ENDPOINT=https://hf-mirror.com` 与 `HF_HUB_DISABLE_XET=1`
> （后者是因为 huggingface_hub 默认走 Xet 传输，其域名不可达会报 401）。setup 脚本已写好这两个变量。

文字识别（可选，**只在信息长在字里时才装**）。**装进独立 venv，别装进系统 Python**：

```powershell
python -m venv "$env:USERPROFILE\.video-watch\venv"
& "$env:USERPROFILE\.video-watch\venv\Scripts\python.exe" -m pip install rapidocr_onnxruntime -i https://pypi.tuna.tsinghua.edu.cn/simple
```

之后所有 OCR 都显式调那个解释器，不要 `import rapidocr` 到系统 Python 里：

```powershell
& "$env:USERPROFILE\.video-watch\venv\Scripts\python.exe" scripts\ocr_pass.py 帧目录\ 结果.jsonl
```

> ⚠️ **为什么必须隔离**（2026-12-08 实测）：rapidocr 拉 `numpy 2.x` + `opencv-python 5.x`，
> 而系统里的 tensorflow-intel 2.16.1 在 numpy 2 下 import 直接崩：
> `ImportError: cannot import name 'umath' … from 'ml_dtypes' / _finfo.py`。
> 早先的做法是装完再回退 `pip install "numpy==1.26.4" "opencv-python==4.10.0.84"`，
> 但那是「装一次崩一次、再修一次」的循环，而且下次谁 `pip install` 别的包又会被升回去。
> venv 里 numpy 2.5.5 / cv2 5.1.0 随便它，系统 Python 完全不受影响。
> 国内环境先配源再装：`pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple`。
> 另：PowerShell 里用 `>` 重定向 python 的中文输出会写成 UTF-16，读回要依次按 `utf-8-sig → utf-16 → utf-8` 试；内联 `python -c` 带中文和花括号还会被 PowerShell 解析器撕碎，改成写 `.py` 再跑。

---

## 工作流

### 先判信息载体（30 秒，决定后面走哪条）

同一套工具能跑三条路，选错路比选错参数更贵。先看一帧：字是不是成排的。

| 信息主要长在 | 判据 | 主手段 | 可省的 |
|---|---|---|---|
| **字里**（幻灯片/表格/硬字幕/代码） | 一帧能读出成排文字 | 全片 OCR：`ffmpeg -vf fps=1/20` 抽帧 → rapidocr → 跨帧去重得文本层，再抽 2–4 帧整幅复核 | 图版、切点映射 |
| **画面里**（操作/界面/动作/走势） | 文字是配角 | `probe` → `plan` → `grid` → `seq`，小字裁切放大 | OCR（字太小，OCR 会编） |
| **嘴里**（口播/访谈/新闻） | 有声且旁白承载独有信息 | `audio_probe` → `asr`，画面只用来确认场景 | 图版细节 |

两样都有的片子（幻灯片 + 长旁白）就两条都跑：OCR 拿字层，ASR 拿口播层，最后**按时间戳对齐**——
OCR 的每行都能落到具体秒数，ASR 的每句也带时间，二者对齐后才知道"这句话对应哪一页"。

### 视觉侧

```bash
# 1) 量测全片（零 token，先看结构）——切点/冻结/静音/逐秒运动/内容判型
python vendor/vw.py probe 素材.mp4 --out work

# 2) 采样计划（骨架保证盲区有上界）
python vendor/vw.py plan work/timeline.json

# 3) 一张图看全片；随后我用 read_image 看它
python vendor/vw.py grid --media 素材.mp4 --frames 25 --cols 5 --out work

# 4) 读运动（按帧号排序的区域序列）
python vendor/vw.py seq --media 素材.mp4 --times "3.2,3.7,4.2" --out work

# 5) 读字（小字必须裁切放大，这是唯一可信的读字通道）
python vendor/vw.py read --media 素材.mp4 --times "20,45" --region "60,390,1170,570" --out work

# 6) 交付骨架
python vendor/vw.py report work/timeline.json work/shotlist.json --manifest work/manifest.json --out work/report.md
```

档位选择：`grid` 是"要么看全，要么看清"的单向兑换——25 帧铺 5×5 看结构，连续帧铺 6×6 读动作链。

### 听觉侧

```bash
# 7) 声学侦察：先弄清是语音、音乐、纯音还是静音（不依赖语言模型）
python scripts/audio_probe.py 素材.mp4 --json work/audio_probe.json

# 8) 转写 + 幻觉证伪（同时给"开 VAD"与"强制出字"两组结果）
python scripts/asr_hallucination_check.py 素材.mp4 --model small --lang zh
```

**顺序不能颠倒。** 先 7 后 8：如果 7 已经判为"器乐/音乐为主，未见人声特征"，
8 的输出就必须按幻觉处理，不能直接当台词用。

---

## 三路互校（本技能的核心方法）

拿到结论前，把三路证据摆在一起对齐：

| 路 | 来源 | 权威范围 |
|---|---|---|
| **量测** | `vw.py probe`（逐帧，零 token） | **时间**：切点、冻结、静音、运动曲线。先后顺序只信它 |
| **画面文字** | 全分辨率裁切放大后我亲自看 | **文字内容**：字幕、界面文案、文件路径 |
| **音轨** | `audio_probe` + `asr` | **说了什么**；但必须先用声学判"有没有人声" |

对齐规则：

1. **时间只信 manifest**，绝不让视觉印象决定先后。
2. **文字冲突时以画面为准。** 实测：ASR 把画面字幕「大肥鱼」听成「大飞鱼」、
   把「这用户怎么有股味儿啊」整句听错——6 句里错了 3 句。**有画面时画面权威。**
3. **音频判型冲突时以声学量为准**，不以转写文本是否非空为准。
4. 三路都拿不到证据的区段，**明确写"我没有可读信息"**，不要用推断填空。

### 一个可直接复用的独立校验

给合成素材（`scripts/build_testclip.py`）内嵌的画面里烧入了源内时间码，
于是"工具声称的取样时刻"可以和"画面自证的时刻"逐帧对账：

```
seq 条带内源画面显示 00:00.208 / 00:00.708
   → 绝对时刻 3.208s / 3.708s（该段起点 3.0s）
manifest 声称取样于 3.2s / 3.7s
   → 逐帧吻合 ✅
```

**任何一次交付都值得做一次这种"自证对账"**——它比重复跑一遍更能发现时间戳映射错误。

---

## 落库：看完的东西必须有去处

中间产物只放临时目录，**交付物必须落库**。实测对照：同一支 17 分钟的片子，一次只交付在对话里，
两周后只剩"记得看过"；另一次写进知识库并带来源行，直接成了可复用资产。

| 放什么 | 放哪里 | 必须带 |
|---|---|---|
| 原始素材 | `<知识库>/99_raw/video/` | BV 号或直链、下载日期、清晰度 |
| 帧 / 图板 / OCR 文本 | `<知识库>/99_raw/video/work_<id>/` | 生成命令（能重跑） |
| 结论 | `<知识库>/06_output/` 或 `notes/videos/` | 标题、来源链接、发布与抓取日期、版本号 |

**中间产物可以删，结论不要只活在聊天气泡里。** 没有知识库的场合，至少在答复末尾写一行
"素材：<BV 号>《标题》（发布日期）"，让下一次能找回同一个源。

## 长任务：先说预算，再阻塞

`probe` 和 ASR 会静默跑几分钟，期间**没有任何输出**。实测一次 17 分钟的视频，
`probe` 240s + ASR 600s，中间约 10 分钟看起来像卡死，用户直接中断了——作业本身没死，
中断后仍能接着跑，但体验上"无输出 = 挂了"。

规则：

- **预计超过 3 分钟的命令，先报一句"要跑 N 分钟，等它"，再执行**；
- 并行用后台作业，等待前后各说一次它在做什么、还剩几件；
- 用户中断后不要重跑，先查作业状态（`job_output`），能续就续。

## 与 dsh-video-storyboard 插件的关系（若本机装了）

该插件有三样本 skill 没有的能力：`video_index`（雪碧图 + "第 k 格 = 第 k 秒"的秒数表，
是整片时间坐标系）、`video_zoom`（指定区域放大）、`video_locate`（按描述定位）。
本 skill 的 `grid` 是**等间隔盲抽**，没有格点秒表；裁切放大要手写 `--region`。

按入口约定：**默认走本 skill**（量测 + 声学 + 幻觉证伪是它给不了的部分），
但需要"坐标系""放大""定位"时直接调插件，不用先跑本 skill 的对应步骤；
**不要两套抽帧/看图工具同时当主力**——同等能力摆在两处，判断成本会高于它省下的时间。
（实测：本 skill 的脚本经 `pwsh` 一跳可达；插件工具若在抽屉里要三跳，若已提升到工具表则同样一跳。）

三个工具的典型用法：

| 什么时候才调 | 调哪个 | 拿到后 |
|---|---|---|
| 长视频要整片时间轴、要按"第几秒"索引 | `video_index` | 只当**地图**用，格子里的小字一律不回读（铁律一） |
| 某一句字幕/表格/刻度看不清 | `video_zoom` | 回原图裁切或 `zoom`，不要靠图版猜 |
| 只知道"大约在中间讲过某个概念" | `video_locate` | 得到时间段后仍走本 skill 的取帧与 OCR |

---

## 已知边界（不得越界承诺）

- 运动靠**按帧号排序的帧序列**读；真限制是**时间混叠**（间隔 4 帧 ≈ 只能看清 0.1–0.5s 级动作）
- 小字必须裁切放大；**整帧或图版里直接"读出"的文字可能是编的**
- 「全片覆盖」与「看清每个字」物理上不可兼得（756×756 一张图约 346 token，单图上限 384）
- 声学侦察**只回答"像不像人声"**，不回答"说了什么"；它也不能识别音乐曲名或说话人
- ASR 的 OCR/ASR 类输出都是机器产物，同音错字常见
- 浏览器实时观看是**另一条路**：能拿到弹幕/标签/评论等语境层，但**采样粗且拿不到音频**。
  需要精确取证时仍应落盘。

---

## 与 browser-skill 配合：看现场 + 做取证

本技能与 [`@wxg-prc-cpg/browser-skill-dsh-plugin`](https://www.npmjs.com/package/@wxg-prc-cpg/browser-skill-dsh-plugin)
（底层 [Tencent/BrowserSkill](https://github.com/Tencent/BrowserSkill)）是**互补**关系，不是替代：

| | browser-skill（实时） | 本技能（落盘） |
|---|---|---|
| 下载 | 不需要 | 需要 |
| 取帧 | 按调用节奏采样，间隔不匀 | 任意时刻精确取帧 + 逐帧量测 |
| **声音** | ❌ **拿不到**（截图采不到音频） | ✅ 声学侦察 + ASR |
| 读小字 | 受截图分辨率限制 | 裁切放大（唯一可信通道） |
| **独有能力** | **弹幕/标签/评论/相关推荐/登录态/可交互** | 可复现、可核算的取证交付 |

> **落盘路回答"发生了什么"；实时路回答"这件事在什么语境里"。**

**什么时候该切到实时路**：量测或转写都拿到了、但结论里出现"我不知道为什么"的时候。
实测一次：画面与音轨都只显示"角色化作星点消失"，**为什么消失**只存在于一条弹幕里；
画面的"蓝发→橙发"具体在指代什么，也是页面标签点明的。

**caveat**：browser-skill 的链路是 `bsk` CLI + 本地 daemon + 浏览器扩展 + dsh 插件四件套，
每台机器都要配一次，且有若干只有踩过才知道的坑（PATH 归属、daemon 无法从沙箱进程树分离、
默认 10 分钟空闲自退、浏览器没开导致 `0 browsers connected`）。
完整清单见 [`references/with-browser-skill.md`](references/with-browser-skill.md)。

---

## 关于安装：请让 agent 来做

本技能的安装路径上有一堆**只有踩过才知道**的细节（PATH 究竟是谁的 PATH、
`av<19` 的版本区间、HF 镜像与 Xet 传输、ffmpeg 必须验 7 个滤镜……）。
照着文档一处处试的成本远高于把仓库直接交给 agent：

> 「按 `SKILL.md` 把环境装好，装完跑 `vendor/vw.py doctor` 和 `scripts/build_testclip.py` 验收，
> 把踩到的坑补进 `references/`」

理由是 agent 能读源码验证（本仓库两处 Windows 缺陷就是读 `escape_filter_path()` 源码
+ 写对照实验定位的）、能在失败处继续挖、并且能把过程固化成 `scripts/setup-windows.ps1` 这种可复现脚本。

**必须由人做的只有一件事**：浏览器扩展的安装与授权（browser-skill 上游明确要求用户本人完成）。

> ⚠️ `patches/vw-windows-fixes.patch` 修的两处缺陷是**环境相关**的 ——
> ffmpeg 版本/构建、ImageMagick 是 dll 版还是 portable 版、系统区域设置，都会影响是否触发。
> 先按 `references/windows-setup.md` 里的自查命令确认**你这台机器的表现属于哪一种**，再决定打不打补丁。

---

## 本仓库相对上游的改动

本技能是 [`CFITCorporation/video-watch-skill`](https://github.com/CFITCorporation/video-watch-skill)（MIT，© 2026 CFITSec）
的衍生作品。`vendor/` 下的 `vw.py` 是上游代码**加上两处 Windows 缺陷修补**，其余为新增。

| 新增 | 说明 |
|---|---|
| `scripts/audio_probe.py` | 声学侦察。**新增能力**：整条链路原本只有 ASR，而 ASR 在无语音音轨上会幻觉 |
| `scripts/asr_hallucination_check.py` | 幻觉证伪（开/关 VAD 对照 + 重复模板句检测） |
| `scripts/build_testclip.py` | 生成**带已知基准真值**的验收素材 |
| `scripts/setup-windows.ps1` | Windows 一键环境（含 7 个必需滤镜的逐项校验） |
| `patches/vw-windows-fixes.patch` | 上游 `vw.py` 的两处 Windows 缺陷修补（**环境相关**，详见 `references/windows-setup.md` 开头的自查说明） |
| `references/verification.md` | 三路互校 playbook 与两类幻觉的完整记录 |
| `references/with-browser-skill.md` | 与 browser-skill 配合：分工表、8 步工作流、启用前提与四个实测坑 |
| `verification/` | 带真值对照的实测记录 |

详细用法与踩坑记录见 `references/`；上游工具的完整手册见 `vendor/` 内上游自带的 `SKILL.md` 说明（本文件已覆盖必要部分）。
