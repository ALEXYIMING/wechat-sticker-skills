# WeChat Sticker Skills

Codex skills for making WeChat sticker assets.

This repository contains two local Codex skills for generating, processing, and packaging WeChat sticker images. They are designed for real delivery work: generate images, remove chroma-key backgrounds, resize to platform specs, validate transparency, and check visibility in both light and dark mode.

## Skills

### `wechat-sticker-transparent-240`

Generate or process a full set of WeChat sticker PNGs.

It is useful when you need:

- `240x240` transparent PNG stickers.
- Chinese sticker text preserved accurately.
- Green-screen or white-background removal.
- Batch sticker generation from detailed prompts.
- Final checks for alpha channel, transparent corners, and visible subject.
- Dark mode readability fixes for black line-art stickers.

Important rule: transparent stickers that use black line art must still be readable on dark backgrounds. The skill now prefers a white or off-white character body with black line art, plus a close light backing behind black text when needed.

### `wechat-sticker-banner-cover-icon`

Generate WeChat Open Platform supporting assets for a sticker pack.

It covers:

- Detail page banner: `750x400`.
- Sticker cover: `240x240` transparent PNG.
- Chat icon: `50x50` transparent PNG.
- Appreciation guide image: `750x560`.
- Appreciation thanks image: `750x750`.
- Sticker pack description and appreciation copy.

The skill also checks that transparent cover and icon assets remain readable in dark mode.

## Install

Copy the skill folders into your Codex skills directory:

```bash
mkdir -p ~/.codex/skills
cp -R wechat-sticker-transparent-240 ~/.codex/skills/
cp -R wechat-sticker-banner-cover-icon ~/.codex/skills/
```

Then restart Codex or reload skills if your environment supports it.

## Example Prompts

Generate a full sticker pack:

```text
Use $wechat-sticker-transparent-240 to generate 16 WeChat stickers from these prompts. Output 240x240 transparent PNGs and check dark mode visibility.
```

Create supporting platform assets:

```text
Use $wechat-sticker-banner-cover-icon to create the banner, cover, chat icon, appreciation guide, appreciation thanks image, and copy for this sticker pack.
```

Fix dark mode rejection:

```text
These stickers were rejected because black line art disappears in dark mode. Use $wechat-sticker-transparent-240 to make a dark-mode-safe version.
```

## Notes

- These skills use chroma-key background removal instead of assuming transparent generation is reliable.
- Source images and final transparent images should be saved separately.
- For black line-art stickers, avoid plain black-on-transparent output. It may look fine on white upload pages but fail in WeChat dark mode previews.
- The bundled scripts handle resizing, alpha validation, compression, and basic file checks. Human visual review is still required for text accuracy, character consistency, and dark mode readability.
