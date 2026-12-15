# WeChat Sticker Skills · 微信表情技能

两个可独立安装的 Agent 技能，分别负责聊天表情和上架配套。脚本只在本地处理已有素材。绘制新图需要宿主提供生图能力，安装本仓库不会提交生成任务、上传素材或调用付费服务。

## 一键安装

**发给 Agent 安装**。把下面整段复制到支持文件操作的 Agent 对话框里。

```text
请从 https://github.com/ALEXYIMING/wechat-sticker-skills 安装微信表情技能。
选择两个子目录 wechat-sticker-transparent-240 和 wechat-sticker-banner-cover-icon，安装到当前 Agent 的用户级技能目录。
同名版本先核对，保留本地修改。检查 SKILL.md、脚本和依赖，告诉我安装路径和用法。只做安装检查，不生成图片或视频。
```

**终端安装**需要 Git 和带 npx 的 Node.js。按工具选一条即可，命令会安装到用户目录并自动确认。已有同名技能请先备份本地修改。

**Codex**

```sh
npx -y skills add ALEXYIMING/wechat-sticker-skills -g -a codex -y
```

**Claude Code**

```sh
npx -y skills add ALEXYIMING/wechat-sticker-skills -g -a claude-code -y
```

成功时会列出 2 个技能。新开对话，发送「请检查 `$wechat-sticker-transparent-240` 和 `$wechat-sticker-banner-cover-icon` 的脚本是否可用，先不出图。」未识别时重启 Agent 后再试。

想只装一个技能、一次装齐四个技能或不用 Node.js，请看[安装指南](INSTALL.md)。

## 选用技能

| 需要什么 | 使用哪个技能 | 主要产物 |
|---|---|---|
| 按角色参考逐张制作、续作、补图，或只做去底 | [微信表情透明 240](wechat-sticker-transparent-240/SKILL.md) | 240 和 500 透明 PNG、浅深底预览、逐图检查记录 |
| 固定字幕、姿势图集合成、已有视频转 GIF | [动画与验收](wechat-sticker-transparent-240/references/layered-gif-workflow.md) | 独立文字层、透明 GIF、逐帧预览与播放页 |
| 专辑上架、补件、只换图标或只写文案 | [微信表情上架配套](wechat-sticker-banner-cover-icon/SKILL.md) | 横幅、封面、50 像素图标、赞赏引导和致谢、专辑介绍及赞赏语 |

## 脚本依赖

安装技能和运行导出脚本是两步。请在运行脚本的 Python 3 虚拟环境中按需安装依赖。静态 PNG 和上架配图只需 Pillow。分层文字和动画还需 NumPy。视频解码可选 OpenCV，或同时安装 FFmpeg 与支持有损压缩的 gifsicle。九宫格视频拆分需要 OpenCV。

```sh
python3 -m pip install "Pillow>=9.1"
# Optional for captions, animation review and MP4 input
python3 -m pip install numpy opencv-python-headless
```

## 让 Agent 执行

- `用 $wechat-sticker-transparent-240 按第一张图固定角色、第二张参考笔触。续做 4 张无字表情，先给静态图和动画提示词。`
- `用 $wechat-sticker-transparent-240 检查现有 GIF 的手指、文字和首尾衔接，不生成新动画。`
- `用 $wechat-sticker-banner-cover-icon 只换聊天图标，保留已定稿的封面和文案，检查 50 像素深浅底效果。`

## 使用现有文件

以下示例从仓库根目录运行。通过 npx 安装后，从对应的技能目录运行时，去掉命令中 `scripts/` 前的技能目录名。替换成自己的原图路径，每次使用新输出目录。

```sh
python3 wechat-sticker-transparent-240/scripts/prepare_transparent_stickers.py \
  原图/01-收到.png 原图/02-等等.png --pack --sizes 240 500 --out-dir 成品-01

python3 wechat-sticker-banner-cover-icon/scripts/prepare_wechat_assets.py \
  --icon 原图/图标.png --cover 原图/封面.png --previews --out-dir 配套-01

python3 wechat-sticker-transparent-240/scripts/prepare_transparent_gifs.py \
  视频/01-收到.mp4 --duration 4 --out-dir 动图-01
python3 wechat-sticker-transparent-240/scripts/sticker_animation.py review \
  动图-01/01-收到-240x240-透明.gif --out-dir 逐帧检查-01 --duration-ms 4000
```

- **静态图**优先保留原生 Alpha。纯绿或品红幕默认只移除与边缘连通的底色。查看 `audit.json` 和 `previews/` 中的重复图、放大、触边、疑似残色和可读性提示。旧版不加 `--pack` 的平铺命名仍可用。
- **封闭幕色**可能是手指间隙，也可能是绿色配饰。对照原图或原片，确认前景没有相近颜色后，才在静态或视频命令中追加 `--remove-enclosed-for 01-收到`。按文件主名指定，可重复，不能带扩展名。处理前后用不同目录。复杂实景和烘焙棋盘格需另行分离。
- **视频**按帧保留移动前景。检查 `转换汇总.json` 的 `possible_key_residue` 和实际画面。[视频说明](wechat-sticker-transparent-240/references/animation-video-workflow.md)列出局部黑块、补边和已有参考图的处理条件。成品目标为 240×240、全帧含透明、无限循环、严格小于 500000 字节。审查绑定成品 SHA-256。播放和循环接缝需实际观看。
- **上架配套**支持单项或组合。横幅 750×400 JPG，封面 240×240 和图标 50×50 透明 PNG，赞赏引导 750×560 JPG，致谢 750×750 JPG。专辑介绍最多 80 字，赞赏语 5–15 字。传入图片并加 `--previews` 可查看 `预览/检查.json` 和对应的双底、赞赏对照图。
- **深色模式**下容易丢失黑色线稿。优先在角色内部做浅色填充，或仅贴字形添加薄浅色托底。检查原尺寸的表情和图标。技术通过、视觉验收、用户确认和平台审核分开记录。

## English

### Quick install

Use the **Codex** or **Claude Code** command above for a first-time user installation. It requires Git and Node.js with npx. Choose one command, back up any edits to existing skills first, and start a fresh chat after installation. See the [installation guide](INSTALL.md) for project scope, dependency checks and manual setup.

The local scripts work offline. Image generation depends on the host’s actual tools and permissions.

- **Individual stickers** — `Use $wechat-sticker-transparent-240 to make four text-free stickers from this character reference. Export 240 and 500 px PNGs and review both light and dark backgrounds.` Use native transparency when available. The default matte protects enclosed details. The optional `--remove-enclosed-for STEM` applies only to the named green or magenta screen source after visual inspection.
- **Animation** — `Use $wechat-sticker-transparent-240 to convert my existing MP4 and inspect the delivered GIF frame by frame.` Review the exact file, including the loop seam. Fixed text layers require a suitable local font. Generation and paid retries need separate authorization.
- **Listing assets** — `Use $wechat-sticker-banner-cover-icon to replace only the 50 px icon and preview it at actual size.` A full set includes the banner, cover, icon, two distinct appreciation scenes and two copy fields. A partial request produces only the requested items and selected checks.

Use the shell examples above from the repository root. Replace the input paths and choose fresh output directories. Pillow handles static exports. NumPy is needed for captions and animation. Use OpenCV for MP4 decoding or install FFmpeg and gifsicle for the alternate encoder. Each script accepts `--help`.

## 本地测试 · Offline tests

```sh
python3 -B -m unittest discover -s wechat-sticker-transparent-240/tests
python3 -B -m unittest discover -s wechat-sticker-banner-cover-icon/tests
```

Tests create temporary fixtures. Set `STICKER_TEST_FONT` to a local CJK font if necessary. Tests report skips when a font or the optional MP4 codec is unavailable. The tests do not call a model or submit stickers for review.
