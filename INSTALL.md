# 安装微信表情技能

只做单张表情、整套静态表情或上架配图，装[基础合集](README.md#一键安装)就够了。需要拆九宫格或沿用 Seedream 工作流时，再加对应的独立技能。

| 仓库 | 安装内容 | 数量 |
|---|---|---|
| [wechat-sticker-skills](https://github.com/ALEXYIMING/wechat-sticker-skills) | `wechat-sticker-transparent-240` 和 `wechat-sticker-banner-cover-icon` | 2 |
| [wechat-sticker-transparent-240-grid](https://github.com/ALEXYIMING/wechat-sticker-transparent-240-grid) | 九宫格拆图和母片拆分 | 1 |
| [seedream-wechat-sticker-pack](https://github.com/ALEXYIMING/seedream-wechat-sticker-pack) | Seedream 预检、离线处理和打包 | 1 |

## 直接交给 Agent 安装

要一次安装全部 4 个技能，复制下方整段给支持本地技能和文件操作的 Agent。只需要其中一部分时，删去不需要的仓库行。

```text
请把以下 GitHub 仓库 main 分支中的微信表情技能安装到当前 Agent 的用户级技能目录。
https://github.com/ALEXYIMING/wechat-sticker-skills 取 wechat-sticker-transparent-240 和 wechat-sticker-banner-cover-icon 两个子目录。
https://github.com/ALEXYIMING/wechat-sticker-transparent-240-grid 取仓库根目录，技能名同仓库名。
https://github.com/ALEXYIMING/seedream-wechat-sticker-pack 取仓库根目录，技能名同仓库名。
先核对已有同名技能，跳过相同版本，保留本地修改。安装后验证各自的 SKILL.md、脚本和依赖，列出实际路径和缺项。只安装，不提交生成任务，不读取 API 密钥。
```

## 自己在终端安装

首次安装时使用 Git 和自带 npx 的 Node.js。本次验证使用 Node.js 22.23.1 和 skills 1.11.0。该版 CLI 要求 Node.js 22.20.0 或以上，可用 `node --version` 检查。若看到 `EBADENGINE`，可切换到兼容的 Node.js 版本，或用下方的内置安装器。命令中的 `-g` 作用于当前用户的所有项目，`-a` 选择 Agent。两个 `-y` 分别让 npx 和技能安装器自动确认。已有同名技能时请先核对来源并备份自己的修改。[CLI 参数说明](https://github.com/vercel-labs/skills/blob/main/docs/commands.md)

**Codex 全套**。复制整块运行即可。只要某个仓库，可以只复制对应的一行。

```sh
npx -y skills add ALEXYIMING/wechat-sticker-skills -g -a codex -y
npx -y skills add ALEXYIMING/wechat-sticker-transparent-240-grid -g -a codex -y
npx -y skills add ALEXYIMING/seedream-wechat-sticker-pack -g -a codex -y
```

**Claude Code 全套**

```sh
npx -y skills add ALEXYIMING/wechat-sticker-skills -g -a claude-code -y
npx -y skills add ALEXYIMING/wechat-sticker-transparent-240-grid -g -a claude-code -y
npx -y skills add ALEXYIMING/seedream-wechat-sticker-pack -g -a claude-code -y
```

**只装合集中的一个技能**。以下以 Codex 为例。Claude Code 用户将 `codex` 换成 `claude-code`。

只装表情本体。

```sh
npx -y skills add ALEXYIMING/wechat-sticker-skills --skill wechat-sticker-transparent-240 -g -a codex -y
```

只装上架配套。

```sh
npx -y skills add ALEXYIMING/wechat-sticker-skills --skill wechat-sticker-banner-cover-icon -g -a codex -y
```

**只给一个项目用**。先进入目标项目根目录，去掉 `-g`。这条命令把两个基础技能安装到当前项目的 `.agents/skills/`。

```sh
npx -y skills add ALEXYIMING/wechat-sticker-skills -a codex -y
```

**使用其他 Agent**。在终端交互选择技能、目标 Agent 和安装范围。只想看可用技能时，在命令末尾加 `--list`。

```sh
npx skills add ALEXYIMING/wechat-sticker-skills
```

## 没有 Node.js 时

**Codex 内置安装器**。直接把下面一句发给提供 `$skill-installer` 的 Codex，无需运行终端命令。

```text
请用 $skill-installer 从 ALEXYIMING/wechat-sticker-skills 的 main 分支安装 wechat-sticker-transparent-240 和 wechat-sticker-banner-cover-icon 两个子目录，跳过已安装项，检查安装结果并告诉我实际路径。
```

两个独立仓库的 `SKILL.md` 都在根目录。用内置安装器时，指定仓库路径为 `.`，技能名为完整仓库名。合集则要指定两个子目录。不要把整个合集当成一个技能安装。

**手动安装**。在 GitHub 点击 **Code → Download ZIP** 后解压。合集取出两个技能子目录，独立仓库将解压目录改为完整仓库名，去掉末尾的 `-main`。把需要的目录完整放入 Agent 的技能目录，确保结构是 `技能目录/技能名/SKILL.md`，同级保留 `scripts/`、`references/` 等配套文件。不要重复套一层目录。

## 确认安装结果

用 npx 做用户级安装后，按工具选择一条命令查看列表。项目级安装去掉 `-g` 并在项目目录中查看。

```sh
npx -y skills list -g -a codex
```

```sh
npx -y skills list -g -a claude-code
```

- Codex 的 npx 用户级安装通常在 `~/.agents/skills/`，项目级在 `.agents/skills/`。参见 [Codex 的技能发现规则](https://developers.openai.com/codex/skills/)。
- Claude Code 的 npx 用户级安装通常在 `~/.claude/skills/`。Codex 内置安装器默认使用 `$CODEX_HOME/skills/`，未设置时通常为 `~/.codex/skills/`。使用自定义路径时以安装输出为准。
- 只选一种方式即可。若技能没有出现，先确认安装位置、目录层级和同名副本，再新开对话或重启 Agent。可向 Agent 发送「请列出可用的微信表情技能和各自用途，不要调用生图工具」。
- 若要更新，先确认安装方式、检查本地修改并备份，然后按原来的范围重跑该仓库的安装命令。只装过一个技能时保留 `--skill`。内置安装器遇到同名目录会停止，请先核对差异并保留旧版。

## 运行脚本前检查依赖

安装技能只会取得工作流和脚本。用来执行脚本的 Python 环境还要有对应依赖。可以让 Agent 在项目虚拟环境中检查缺项，避免修改系统 Python。

| 操作 | Python 依赖 |
|---|---|
| 静态图导出、上架配套、Seedream 离线处理 | Pillow |
| 固定文字层、GIF 合成和逐帧检查 | Pillow、NumPy |
| 九宫格拆图和 OpenCV 视频转换 | Pillow、NumPy、OpenCV |

只需静态功能时，在已激活的虚拟环境里运行 `python3 -m pip install "Pillow>=9.1"`。需要全套本地处理能力时可以运行下列命令。已有可用 `cv2` 时去掉最后一个包。

```sh
python3 -m pip install "Pillow>=9.1" numpy opencv-python-headless
```

例如在 `wechat-sticker-transparent-240` 目录运行 `python3 scripts/prepare_transparent_stickers.py --help` 可以检查静态导出入口。生成新图取决于宿主提供的模型工具。Seedream 付费生成还需要单独配置的生成器和授权，安装及本地验证都不需要提交付费任务。
