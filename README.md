# 链接解析下载器 by简单魔改版

基于 [MoyerZhang-Claude/link-downloader](https://github.com/MoyerZhang-Claude/link-downloader) 修改了 Windows 版。

- 在「设置 → 下载」新增「重名时自动重命名」开关，默认开启。视频、音频和图片重名时依次另存为 `_1`、`_2`，保留原文件。
- 新增 `标题_作者` 和 `作者_标题` 两种文件名格式。文件名最多 200 个字符（含编号和扩展名），优先保留作者名，按 Windows 10 的路径长度限制自动缩短标题。
- [安装 X 油猴脚本](https://raw.githubusercontent.com/ThreeAurora/link-downloader/main/userscripts/x-to-link-downloader.user.js)。打开电脑版（可缩到托盘），按住 Alt 左键点击 X 帖子，默认解析后自动下载。可在「设置 → 下载」关闭自动下载。
- X 动图默认同时保存原始 MP4 和原尺寸 GIF，可切换为仅 GIF、仅 MP4 或 1 MB GIF。
- 窗口标题、程序文件和快捷方式加上 `by简单魔改版`。

<details>
<summary>原项目使用条款、权利人联系与致谢</summary>

## 使用条款与免责声明

- **用途范围**：本项目主要用于技术研究、学习与个人备份。用户仅可处理其本人依法享有合法权利或已取得权利人明确授权的内容。
- **禁止侵权**：严禁利用本工具下载、复制、保存、传播或以其他方式使用侵犯他人著作权、商标权、隐私权、个人信息权益或其他合法权益的内容。
- **用户责任**：用户应自行确认内容来源、授权范围、相关平台规则及适用法律，并对自己的使用行为依法承担相应责任。本工具不授予用户任何第三方内容的下载、复制、传播或使用权。
- **免责声明**：本软件按“现状”提供，不保证解析结果、下载内容或相关服务持续可用、准确或适用于特定目的。任何免责声明均不排除适用法律规定不得排除的责任。
- **许可证说明**：本项目代码目前采用 GPL-3.0。代码的使用、修改和再分发权限以仓库根目录的 [LICENSE](LICENSE) 为准；本声明不改变 GPL-3.0 已授予的权利。

## 权利人联系

如果您认为本仓库中的任何内容侵犯了您的合法权益，请发送邮件至 **[sen532231@gmail.com](mailto:sen532231@gmail.com)**。请尽可能在邮件中说明涉嫌侵权的具体内容、权利依据及有效联系方式，以便核实处理。

## 图标与致谢

- 这个软件的代码几乎都由 [Claude](https://claude.ai) 编写。图标「星芒落点」和界面风格是向 Claude 致敬的原创设计，不是 Anthropic 的官方作品，本项目与 Anthropic 没有官方关系。
- 视频解析来自 [yt-dlp](https://github.com/yt-dlp/yt-dlp)，网盘部分来自同一作者的 [PanDL 网盘下载器](https://github.com/MoyerZhang-Claude/cloud-drive-link-parsing)。
- 各平台的 logo 是各自的商标，只用来标识对应的分区。

</details>

## 许可证

本项目以 [GNU 通用公共许可证 第 3 版（GPL-3.0）](LICENSE) 开源，Copyright (C) 2026 MoyerZhang-Claude。

- 可以自由使用、修改、再分发，也可以收费分发；
- **分发修改过的版本（包括换个名字、加个界面重新发布）时，必须同样以 GPL-3.0 公开完整源代码**，并保留原作者署名和本许可证；
- 本软件不附带任何担保。

用到的第三方组件各自遵循自己的许可证：yt-dlp（Unlicense）、PySide6 / Qt（LGPL-3.0）、anacrolix/torrent（MPL-2.0）、
FFmpeg（GPL-3.0，仅电脑版随包）、Chaquopy（MIT）等。
