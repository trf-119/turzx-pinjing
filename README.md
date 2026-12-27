# TURZX 屏境 v1.1.0

面向 **5 英寸 TURZX（Turing Smart Screen，480×800）副屏** 的 Windows 桌面监控与主题工作台。提供浏览器可视化编辑器、18 套完整主题、横竖屏布局、硬件遥测、游戏 FPS、网易云音乐歌词与丰富的动态矢量效果。

> **原作者与上游署名**
>
> 本项目是 **[TURZX Studio](https://github.com/brunoalbertdf-oss/turzx-studio)** 的衍生版本。
>
> - 上游项目与原作者：**[brunoalbertdf-oss](https://github.com/brunoalbertdf-oss)**
> - 上游 MIT 许可证版权人：**TorcZera**
> - 衍生版本汉化、重构与持续维护：**Niku**
>
> 本仓库不是上游官方仓库。原项目采用 MIT 许可证，原始版权声明完整保留在 [LICENSE](LICENSE)，更多署名见 [NOTICE.md](NOTICE.md)。上游葡萄牙语 README 保存在 [README.upstream.pt-BR.md](README.upstream.pt-BR.md)。

![18 套主题主屏预览](docs/screenshots/18-themes.png)

## 下载与安装

前往本仓库的 [Releases](../../releases/latest) 下载：

- `TURZX.1.1.0.exe`：Windows x64 中文安装程序
- `TURZX.1.1.0.zip`：对应版本源码
- `SHA256SUMS.txt`：发布文件校验值

运行安装程序并按向导完成安装。程序未进行商业代码签名，Windows SmartScreen 可能显示未知发布者提示。安装后浏览器会打开本地编辑器 `http://127.0.0.1:8777`，系统托盘会显示 TURZX 屏境图标。

## v1.1.0 新增

- **主题化整点报时**：每个整点的 00–04 秒（共 5 秒）临时显示当前主题整点大屏，默认全局覆盖所有普通屏、音乐屏、游戏屏与固定显示，结束后回到原屏幕且不改变轮播位置。
- **18 套主题独立报时设计**：配色、字体、窗格、标语、动态背景、矢量图案各不相同；支持横屏与竖屏自适应。
- **报时可关闭**：设置 → 自动触发 → 整点报时，可选择“全局显示（当前主题）”或“关闭”。
- **默认全局整点显示**：整点 00–04 秒直接覆盖当前场景，5 秒后无缝回到此前的普通、音乐或游戏屏幕。

## v1.0.2 修复

- **全部 18 套主题均具备游戏与音乐触发屏**：补齐此前缺失的森林主题游戏屏“游戏战局”；现在每套主题都为 1 个游戏触发屏、1 个音乐触发屏，二者均不进入普通轮播，只在对应场景自动切入。
- **旧配置自动补全**：启动和导入配置时补齐缺失的触发屏，并继续尊重用户在各主题中的显式删除记录。

## v1.0.1 修复

- **修复孤独摇滚主题不自动显示音乐屏**：音乐触发优先按明确的 `theme_role=music / auto_on_music` 选择，不再把名为“舞台中心”的状态屏误判为音乐现场；设置页音乐目标下拉框同步修正，网易云和其他播放器回环两条路径均已覆盖。
- **修复网页主题名称显示不全**：主题卡片标题允许自然换行，为右上角恢复按钮预留空间；悬停提示现在同时显示完整主题名、主题说明与包含的屏幕。
- **记住正在使用的主题**：主题选择、皮肤和启用屏幕立即保存；重启后从上次主题的主屏继续，旧版只有主题皮肤的配置也会自动识别。
- **修复网易云后台歌词模式信息丢失**：缩小到托盘、迷你播放器或桌面歌词后，继续通过隐藏主窗标题恢复歌曲与歌手，并补齐专辑、封面、时长、歌词和持续推进的播放进度。
- **修复后台歌词偏慢**：连续单调时钟模式不再套用像素进度线的 0.25 秒量化补偿，歌词换行与后台音频保持同步。
- **歌词同步校准**：设置 → 自动触发中可即时提前或延后歌词 ±2 秒，50 ms 步进、自动保存、一键归零，便于针对不同网易云版本微调。
- **修复高 DPI 网易云进度线识别**：适配 2576×1408 PrintWindow 截图和透明黑边，前台播放时能够读取真实进度并锚定歌词，不再错误退回累计估计时间轴。

## v1.0.0 主要功能

- **18 套完整主题、113 个屏幕**：苹果、极简、极客、赛博霓虹、森系自然、暖阳日落、高达、EVE、孤独摇滚、EVA、黑客、水墨山河、TRON、心之怪盗、命运石实验室、Nothing 点阵、复古麦金塔、战术小队。
- **横屏与竖屏双布局**：每套内置主题同时生成 800×480 横屏布局与 480×800 竖屏布局，切换方向不会丢失另一套排版。
- **统一监控图形**：带标题、参考网格、双层面积和呼吸端点的走势图；带刻度与高光的进度条；圆形仪表盘；超长走势图仅按长度自动转换为进度条。
- **避免重复信息**：同屏同值只保留一种当前值图形；图表上方或旁边已有实时数值时自动省略重复标题；宽高比达到 10:1 的过长曲线改为进度条，紧凑曲线保持原样。
- **场景隔离**：FPS 只在游戏触发屏显示；歌曲、歌手、专辑、封面、播放进度、歌词和音乐律动只在音乐触发屏显示。
- **网易云音乐歌词**：三行大字、专辑封面、实时进度、翻译、简体转换、超长句滚动、重启恢复和窗口最小化同步。
- **完整硬件监控**：CPU/GPU 温度、占用率、频率、功耗、显存、风扇、内存、磁盘、上下行网速、延迟、抖动与丢包；支持 Afterburner/RivaTuner 与内置 PresentMon 方案。
- **浏览器编辑工作台**：屏幕与控件可视化编辑、图层、撤销/重做、数据变量搜索、主题复制与自定义、配置导入导出、音乐/游戏触发选择。
- **动态视觉**：主题背景动效、CPU/GPU 与硬件矢量徽标、音乐极光山峦、天气矢量图标、64 频段音乐分析。
- **长期运行设计**：固定 30 FPS 目标节拍、增量刷新、组件缓存与低负载系统托盘驻留。

### 界面预览

| 系统运行简报 | 极客硬件遥测 |
| --- | --- |
| ![系统运行简报](docs/screenshots/brief-landscape.png) | ![极客硬件遥测](docs/screenshots/geek-landscape.png) |

| 竖屏系统运行简报 | 竖屏极客主机遥测 |
| --- | --- |
| ![竖屏系统运行简报](docs/screenshots/brief-portrait.png) | ![竖屏极客主机遥测](docs/screenshots/geek-portrait.png) |

## 数据位置

- 用户配置、媒体、字体、日志与备份：`%APPDATA%\TURZX 屏境`
- 兼容旧目录：`%APPDATA%\TURZX Studio`
- 本次公开发布前自动备份：`%APPDATA%\TURZX 屏境\backups\`

## 从源码运行

需要 Windows 10/11、Python 3.10+。

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python app.py
```

打开 `http://127.0.0.1:8777`。

## 构建 Windows 程序与安装包

```powershell
py -m pip install pyinstaller
py -m PyInstaller --noconfirm --clean --windowed --name "TURZX 屏境" --icon assets\icon.ico --collect-data opencc --add-data "web;web" --add-data "assets;assets" --add-data "tools;tools" --add-data "third_party;third_party" --add-data "codex-rejected-cas.pem;." --hidden-import tray --hidden-import pystray._win32 app.py
```

安装程序使用 Inno Setup 6 编译 `..\installer.iss`。

## 许可证与第三方组件

- 项目代码采用 MIT 许可证，原始版权声明：Copyright (c) 2026 TorcZera。
- PresentMon、OpenCC、Pillow、NumPy、pystray 等第三方组件遵循各自许可证，相关声明保存在源码与发行包中。

## 上游与致谢

感谢 **brunoalbertdf-oss** 创建并开源 TURZX Studio，感谢上游版权人 **TorcZera** 及所有贡献者。TURZX 屏境在此基础上增加了中文界面、完整主题重设计、横竖屏适配、场景隔离、歌词同步增强与 Windows 安装程序。
