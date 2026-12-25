<div align="center">
  <img src="assets/icons/app_icon_256.png" alt="CADBatchPDF Icon" width="112" />
  <h1>CADBatchPDF</h1>
  <p><strong>结构/机械工程 CAD（DWG / DXF）极速批量转纯矢量可选中文字 PDF 桌面工具</strong></p>
  <p>
    <img src="https://img.shields.io/badge/Version-1.1.0-1D4ED8?style=flat-square" alt="Version 1.1.0" />
    <img src="https://img.shields.io/badge/License-MIT-059669?style=flat-square" alt="MIT License" />
    <img src="https://img.shields.io/badge/Platform-Windows%20x64-0284C7?style=flat-square" alt="Windows x64" />
    <img src="https://img.shields.io/badge/Python-3.11+-3776AB?style=flat-square" alt="Python 3.11+" />
    <img src="https://img.shields.io/badge/UI-PyQt6-41CD52?style=flat-square" alt="PyQt6" />
  </p>
</div>

<div align="center">
  <img src="docs/images/splash_preview.png" alt="CADBatchPDF Splash Screen" width="600" />
</div>

## 为什么做 CADBatchPDF？

结构与机械设计师在发图外协、工艺评审与归档时，经常需要将几十甚至上百份 `.dwg` / `.dxf` 图纸批量导出为 PDF。常见痛点包括：
- 手动逐张在 CAD 软件中打印极其耗时；
- 普通在线/简易工具导出的 PDF 往往是**光栅图片**或**全转曲路径**，既模糊体积又大，还**无法选中或 `Ctrl+F` 搜索图号与尺寸文字**；
- 国产机械图纸中的 SHX 字体、`0.7` 字宽因子、90° 竖向标注、中文 GBK 编码及 `Ø`/`±`/`°` 符号极易乱码或错位。

**CADBatchPDF** 专为解决上述刚需打造，完全离线本地运行，保护研发图纸隐私安全。

## 核心特性

- **100% 纯矢量 + 真实可选中/可搜索文字**：
  - 几何实体（线段、圆弧、圆、样条曲线、填充、图框、尺寸界线与箭头）全部写入原生 PDF 矢量路径（无限放大锐利，可在 Illustrator / PDF 编辑器中直接编辑）；
  - 自研 `TrueTextRenderPipeline2d` 拦截全部 `TEXT` / `MTEXT` / `ATTRIB` / `DIMENSION` 匿名块文字，通过 PyMuPDF `TextWriter` 嵌入 TrueType 字体子集写入真实 PDF 文本对象，支持直接选中复制与 `Ctrl+F` 搜索。
- **中文机械制图专项还原**：
  - 自动匹配 Windows 国标工程字体（汉仪长仿宋 / 仿宋 / 宋体 / 黑体），自动映射常见 SHX 字体；
  - 精准保留字宽因子（如 `0.7`）、0°/90°/180° 任意角度标注、`\U+XXXX` / `\M+5XXXX` 中文编码、`%%c` (`Ø`) / `%%d` (`°`) / `%%p` (`±`) 与上下偏差公差。
- **双引擎并发架构（开箱即用 + 高保真可选）**：
  - **内置零依赖极速引擎（默认）**：基于 ODA File Converter / LibreDWG 批量解码 + 多核 `ProcessPoolExecutor` 并行渲染，免装 AutoCAD，实测 25 份真实结构 `.dwg` 转换 + 书签合并仅需约 **5 秒**；
  - **可选本机 AutoCAD 无头引擎**：自动检测本机 `accoreconsole.exe`，支持无界面并发打印与 SHX 可选文字增强。
- **软件内置零外部依赖预览器与自动更新（v1.1.0 新增）**：
  - 无需安装 AutoCAD 或任何第三方 PDF 阅读器，点击列表「预览」或双击任意图纸即可在软件内直接查看；
  - 支持转换前 `.dwg` / `.dxf` 实时所见即所得预览（可即时切换黑白/彩色/灰度），转换后直接高分预览单页或带左侧书签目录的合并多页 PDF；
  - 支持光标中心滚轮缩放、高清矢量动态重绘、拖拽平移、90° 旋转、队列上一张/下一张切换及 **`Ctrl+F` 内置文本搜索高亮**；
  - **一键检测更新与静默自动升级**：直连 GitHub Releases，支持启动后台静默检测、进度条流式下载、SHA-256 校验与一键静默覆盖升级并自动重启。
- **高效批量工作流**：
  - 整目录/多文件拖拽导入、自然文件名排序、纯黑白工程出图 / 彩色白底自适应 / 工程灰度一键切换；
  - 支持「逐文件导出同名 PDF」+「一键合并为带图号书签目录（TOC）的多页 PDF」；
  - 支持输出到原目录或保持原文件夹层级，支持 Windows 资源管理器右键菜单一键启动及 `--cli` 命令行批处理。

## 快速开始（源码运行）

### 1. 安装依赖

```powershell
python -m pip install -r requirements.txt
```

### 2. 配置 DWG 解码器（处理 `.dwg` 需要，`.dxf` 无需配置）

推荐安装免费的 **ODA File Converter**（工具会自动检测安装路径）：

```powershell
winget install --id ODA.ODAFileConverter -e
```

也可选择开源的 **LibreDWG**（将 `dwg2dxf.exe` 放入 `PATH` 或 `assets/runtime/libredwg/`）。

### 3. 启动桌面端或命令行模式

```powershell
# 启动图形界面（带工程蓝图启动界面）
python run_app.py

# 命令行批处理模式：批量转换并生成带图号书签的合并多页 PDF
python run_app.py --cli -i "E:\图纸目录" -o "E:\PDF输出" --color monochrome --merge --merged-name "结构图纸合集.pdf"
```

## 构建独立 EXE 与 Windows 离线安装包

需要本机已安装 [Inno Setup 6](https://jrsoftware.org/isinfo.php) 与 `ODA File Converter`：

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_release.ps1
```

构建产物位于：
- 独立绿色目录版：`dist\CADBatchPDF\CADBatchPDF.exe`
- 标准离线安装包：`release\CADBatchPDF-Setup-1.1.0.exe`

## 运行测试

```powershell
$env:PYTHONPATH = "src"
python -m pytest -v tests/
```

## 开源许可与第三方声明

- 本项目源码采用 [MIT License](LICENSE) 开源。
- 第三方依赖库与可选外部解码器许可说明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
