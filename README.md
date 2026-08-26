# WeChat Sticker Skills / 微信表情 Skills

AI agent skills for creating WeChat sticker packs and platform-ready sticker assets.

这是一组用于制作微信表情包的 AI Agent Skills，覆盖表情生成、透明背景处理、微信开放平台配套物料制作、尺寸压缩校验，以及浅色/深色模式下的可读性检查。当前以 SKILL.md 结构组织，可被支持该结构的 agent 直接使用，也可以被其他 agent 作为流程说明和脚本资源复用。

## 中文说明

### 这个仓库有什么

本仓库包含两个 agent skill：

- `wechat-sticker-transparent-240`
- `wechat-sticker-banner-cover-icon`

它们适合用在微信表情包制作流程里，尤其是：

- 批量生成 16 张或更多微信静态表情。
- 输出 `240x240` 透明 PNG。
- 保留中文主题字、手绘动态线和表情特效。
- 生成微信开放平台需要的横幅、封面、聊天页图标、赞赏引导图和赞赏致谢图。
- 检查文件尺寸、Alpha 通道、透明四角、文件大小。
- 处理“黑夜模式下看不清”的上架驳回问题。

### Skill 1: `wechat-sticker-transparent-240`

用于生成或处理微信表情主体图。

它会：

- 为每个表情单独生成图片。
- 使用绿幕或纯色键控背景，之后本地去背景。
- 输出 `240x240`、RGBA、透明 PNG。
- 检查中文是否准确、主体是否完整、四角是否透明。
- 对黑色线稿表情增加深色模式可读性检查。

典型用途：

```text
使用 $wechat-sticker-transparent-240 生成这套 16 张微信表情，输出 240x240 透明 PNG，并检查深色模式可读性。
```

### Skill 2: `wechat-sticker-banner-cover-icon`

用于制作微信开放平台配套物料。

它会生成：

- 详情页横幅：`750x400`
- 表情封面：`240x240` 透明 PNG
- 聊天页图标：`50x50` 透明 PNG
- 赞赏引导图：`750x560`
- 赞赏致谢图：`750x750`
- 表情专辑介绍：80 字以内
- 赞赏引导语：5 到 15 字

典型用途：

```text
使用 $wechat-sticker-banner-cover-icon 根据这套表情制作微信开放平台配套物料，并撰写专辑介绍和赞赏引导语。
```

### 安装方法

如果你的 agent 环境支持 `SKILL.md` 风格的本地 skills，可以把两个 skill 文件夹复制到对应的 skills 目录。以 `~/.codex/skills` 为例：

```bash
mkdir -p ~/.codex/skills
cp -R wechat-sticker-transparent-240 ~/.codex/skills/
cp -R wechat-sticker-banner-cover-icon ~/.codex/skills/
```

如果你使用的是自定义 `CODEX_HOME`：

```bash
mkdir -p "$CODEX_HOME/skills"
cp -R wechat-sticker-transparent-240 "$CODEX_HOME/skills/"
cp -R wechat-sticker-banner-cover-icon "$CODEX_HOME/skills/"
```

安装后，重启你的 agent 应用，或在支持的环境里重新加载 skills。

### 使用方式

安装完成后，在支持 skills 的 agent 对话里直接点名 skill：

```text
[$wechat-sticker-transparent-240] 生成一套 16 张沙雕日常反应表情，输出透明 PNG。
```

```text
[$wechat-sticker-banner-cover-icon] 基于这套表情生成横幅、封面、图标、赞赏引导图和赞赏致谢图。
```

也可以直接说需求，让支持 skill 触发的 agent 根据描述调用对应 skill：

```text
这套微信表情在黑夜模式下看不清，帮我做一个可上架的修正版。
```

### 深色模式规则

微信表情上传预览和聊天页会有深色模式。透明底表情如果只是“纯黑线稿 + 透明背景”，在黑色背景下会几乎消失，容易被驳回。

这两个 skills 已加入深色模式规则：

- 黑色线稿角色优先处理成“白色/米白主体 + 黑色线条”。
- 黑色中文主题字需要加贴近笔画的浅色托底。
- 不默认使用白色方形底、云朵底或厚贴纸外圈。
- 交付前要查看黑底预览。

### 目录结构

```text
wechat-sticker-skills/
├── README.md
├── wechat-sticker-transparent-240/
│   ├── SKILL.md
│   ├── agents/openai.yaml
│   └── scripts/prepare_transparent_stickers.py
└── wechat-sticker-banner-cover-icon/
    ├── SKILL.md
    ├── agents/openai.yaml
    └── scripts/prepare_wechat_assets.py
```

### 注意事项

- 这些 skills 默认使用绿幕/纯色键控图，再本地去背景。
- 原始图和最终透明 PNG 应分目录保存，避免覆盖。
- 脚本会处理尺寸、Alpha、压缩和基础校验；已有 MP4 转 GIF 时默认逐帧只移除四边连通背景，最后做 1px 内缩和约 1px 羽化，不用静态参考图全局删动态前景；只有目视确认后才可按指定编号局部清理小型封闭黑块。
- 文字准确性、角色一致性、深色模式观感仍需要人工目视复核。

## English

### What This Repository Contains

This repository contains two AI agent skills for creating WeChat sticker packs:

- `wechat-sticker-transparent-240`
- `wechat-sticker-banner-cover-icon`

They are designed for practical delivery work:

- Generate full WeChat sticker sets.
- Export `240x240` transparent PNG stickers.
- Preserve Chinese sticker text and hand-drawn effects.
- Create WeChat Open Platform supporting assets.
- Validate dimensions, alpha channel, transparent corners, and file size.
- Fix dark mode readability issues that may cause upload rejection.

### Skill 1: `wechat-sticker-transparent-240`

Use this skill to generate or process sticker images.

It can:

- Generate each sticker separately.
- Use chroma-key backgrounds for reliable local background removal.
- Export `240x240` RGBA transparent PNGs.
- Check Chinese text, subject completeness, alpha channel, and transparent corners.
- Improve readability for black line-art stickers in dark mode.

Example:

```text
Use $wechat-sticker-transparent-240 to generate 16 WeChat stickers. Output 240x240 transparent PNGs and check dark mode readability.
```

### Skill 2: `wechat-sticker-banner-cover-icon`

Use this skill to create supporting WeChat Open Platform assets.

It creates:

- Detail page banner: `750x400`
- Sticker cover: `240x240` transparent PNG
- Chat icon: `50x50` transparent PNG
- Appreciation guide image: `750x560`
- Appreciation thanks image: `750x750`
- Sticker pack description under 80 Chinese characters
- Appreciation prompt between 5 and 15 Chinese characters

Example:

```text
Use $wechat-sticker-banner-cover-icon to create the banner, cover, chat icon, appreciation guide image, appreciation thanks image, and copy for this sticker pack.
```

### Installation

If your agent environment supports local `SKILL.md`-style skills, copy both skill folders into its skills directory. For example, with `~/.codex/skills`:

```bash
mkdir -p ~/.codex/skills
cp -R wechat-sticker-transparent-240 ~/.codex/skills/
cp -R wechat-sticker-banner-cover-icon ~/.codex/skills/
```

If you use a custom `CODEX_HOME`:

```bash
mkdir -p "$CODEX_HOME/skills"
cp -R wechat-sticker-transparent-240 "$CODEX_HOME/skills/"
cp -R wechat-sticker-banner-cover-icon "$CODEX_HOME/skills/"
```

Restart your agent app, or reload skills if your environment supports it.

### Usage

After installation, mention the skill in an agent conversation that supports skill invocation:

```text
[$wechat-sticker-transparent-240] Generate a 16-image WeChat sticker pack and export transparent PNGs.
```

```text
[$wechat-sticker-banner-cover-icon] Create the banner, cover, icon, appreciation guide image, and appreciation thanks image for this sticker pack.
```

You can also describe the task directly:

```text
This sticker pack was rejected because it is unreadable in dark mode. Please create a dark-mode-safe version.
```

### Dark Mode Rule

WeChat sticker previews and chat surfaces may use dark mode. A transparent sticker that is only black line art can disappear on a black background.

These skills now follow this rule:

- Prefer a white or off-white character body with black line art.
- Add a close light backing behind black Chinese text when needed.
- Do not default to a white rectangle, cloud-shaped backing, or heavy sticker outline.
- Always review the result on a dark background before delivery.

### Notes

- These skills use chroma-key background removal instead of assuming transparent generation is reliable.
- Source images and final transparent images should be saved separately.
- For supplied MP4-to-GIF conversion, remove only edge-connected background per frame, then apply a one-pixel contraction and approximately one-pixel feather after the final crop; do not use a static reference as a global mask for moving foreground. Small enclosed dark blocks may be cleaned only by an explicitly selected label after visual confirmation.
- Bundled scripts handle resizing, alpha validation, compression, and basic file checks.
- Human review is still required for text accuracy, character consistency, and dark mode readability.
