# MdReader 使用说明

MdReader 是一款本地 Windows Markdown 阅读/编辑器。单文件运行，不需要安装 Python，不依赖网络服务。

## 启动与打开文件

- 双击 `MdReader.exe` 启动。
- 将 `.md`、`.markdown`、`.mdown` 或 `.txt` 文件拖到窗口中打开。
- 也可执行 `MdReader.exe "C:\路径\文档.md"`。
- `.txt` 文件仅以纯文本只读方式打开。
- 同时只会运行一个 MdReader 进程；再次启动或双击其他文件时，会在已有窗口中打开新标签。

## 三种视图

| 模式 | 操作 | 内容 |
| --- | --- | --- |
| 阅读模式 | 工具栏阅读按钮 | 仅显示渲染后的文档 |
| 编辑 + 预览 | `Ctrl+E` | 左侧源码、右侧实时预览，可拖动分隔条 |
| 纯编辑 | `Ctrl+Shift+E` | 仅显示源码编辑区 |

打开已有文件时默认进入阅读模式。新建文件时默认进入编辑 + 预览模式。

## 编辑与保存

- `Ctrl+N`：新建。
- `Ctrl+O`：打开。
- `Ctrl+S`：保存。
- `Ctrl+Shift+S`：另存为。
- `Ctrl+Z` / `Ctrl+Y`：撤销 / 重做，历史深度最多 200 步。
- `Tab`：插入 4 个空格。
- 标题或标签中的 `●` 表示当前文档有未保存修改。

新建文件及另存为默认使用 UTF-8 无 BOM。已有 Markdown 文件直接保存时保留原编码、BOM 和 CRLF/LF 换行风格。保存失败时会显示路径与系统原因，并可选择另存为。

文件被外部修改时，MdReader 会询问是否重新加载，不会自动覆盖当前编辑内容。文件被外部删除时，当前缓冲区会保留。

## 预览支持

支持标题、段落、加粗、斜体、删除线、行内代码、带语言标签的代码块、有序/无序/嵌套列表、任务列表、引用、水平线、链接、本地图片、表格和脚注。

- 输入停止约 300 ms 后刷新预览；较重文档自动降低刷新频率。
- 编辑区与预览区按比例双向同步滚动，可通过底部“同步滚动”关闭。
- 本地相对图片以当前 Markdown 文件所在目录为基准。
- 远程图片不会下载；缺失或损坏图片显示占位及路径。
- 原始 HTML 作为普通文本显示，不执行脚本。
- 点击 HTTP/HTTPS 链接时使用系统默认浏览器。
- 鼠标悬停到任一代码块上，右上角会出现浮动的“复制”按钮；点击后代码块的原始源码（含完整缩进和换行）会复制到系统剪贴板，按钮短暂变为“已复制 ✓”。


MdReader 使用 Qt 富文本控件，不以浏览器级 CSS 高保真还原为目标。

## 字体与主题

底部工具栏可分别选择正文字体、代码字体和 10–28 pt 字号。

- `Ctrl+=`：增大字号。
- `Ctrl+-`：减小字号。
- `Ctrl+0`：重置字号。
- 代码字号比正文小 1 pt，且不低于 10 pt。
- 主题支持跟随系统、日间和夜间三种模式。

字体、字号、主题、自动换行、滚动同步、窗口位置和分隔条状态会保存到配置中。

## 托盘与退出

- 关闭窗口或按 `Ctrl+H`：隐藏到系统托盘。
- 托盘菜单“显示”：恢复窗口和文档会话。
- 托盘菜单“退出”：真正结束程序。
- 隐藏时停止预览和外部文件检查，并释放渲染缓存。

退出前如有未保存修改，可选择保存、不保存或取消。

## 设为默认 Markdown 阅读器

在菜单“设置 → 设为默认 .md 阅读器”中执行注册。操作仅写入当前用户的 HKCU，不需要管理员权限。

Windows 10/11 会保护默认应用选择：

1. MdReader 注册 `.md` 打开能力、图标和命令。
2. 如果 `.md` 尚未被其他程序占用，关联可能直接生效。
3. 如果已有其他默认程序，MdReader 会打开 Windows“默认应用”设置，请手动将 `.md` 选择为 MdReader。

MdReader 不写入、复制或删除受 Windows 保护的 `UserChoice` 和 Hash，也不会静默替换其他程序的默认选择。

“设置 → 取消文件关联”只删除 MdReader 自己创建的注册项。如果 Windows 仍保留一个失效选择，请在系统“默认应用”中重新选择其他程序。

## 大文件与只读模式

单文件上限为 20 MiB。超过上限时仅显示前 20 MiB，使用纯文本只读快速模式，跳过语法高亮与实时预览。截断内容不能覆盖原文件；如需保存副本，请使用“另存为”。

超长行和无法可靠识别编码的文件也会采用保护性处理，防止写坏原文。

为控制内存，较大 Markdown 文档会暂停编辑区语法着色；预览按块加载，滚动时自动更新可见内容。

## 配置与卸载

配置位置：

`%APPDATA%\MdReader\settings.json`

日志位置：

`%APPDATA%\MdReader\logs\`

“设置 → 清除配置”会恢复默认设置并清除最近文件记录，不改变文件关联。配置损坏时，原文件会备份为 `settings.bad.json`。

卸载时退出 MdReader，删除 `MdReader.exe` 即可。如需同时删除配置和日志，可手动删除 `%APPDATA%\MdReader` 目录；如需移除打开方式信息，先执行“取消文件关联”。

## 从源码打包为本地 exe

### 环境要求

- Windows 10 / 11
- Python 3.10 或以上（建议 3.10 / 3.11，PySide6-Essentials 在这两个版本上最稳定）
- 项目仓库已克隆到本地

### 一键流程

在项目根目录执行：

```powershell
# 1. 创建虚拟环境
python -m venv .venv

# 2. 激活虚拟环境
.\.venv\Scripts\Activate.ps1

# 3. 安装运行时和打包依赖
pip install -r requirements.txt

# 4. （可选）运行测试确认代码健康
python -m pytest -q

# 5. 执行打包
python -m PyInstaller --noconfirm --clean MdReader.spec

# 6. 产物位置
dir dist\MdReader.exe
```

### 各步骤说明

**1. 创建虚拟环境**

使用项目根目录的 `.venv`，避免与系统 Python 环境中的包冲突。如果 PowerShell 阻止执行脚本，可先用管理员身份执行 `Set-ExecutionPolicy RemoteSigned -Scope CurrentUser`。

**2. 安装依赖**

`requirements.txt` 固定了与打包产物一致的版本：

| 包 | 作用 |
| --- | --- |
| PySide6-Essentials 6.7.2 | Qt 界面框架（只用 Essentials，不装完整 PySide6，省体积） |
| markdown-it-py 3.0.0 | Markdown 解析 |
| mdit-py-plugins 0.4.2 | 脚注、任务列表、替换等扩展语法 |
| Pygments 2.18.0 | 代码块语法高亮 |
| charset-normalizer 3.4.2 | 自动识别文件编码 |
| PyInstaller 6.16.0 | 打包工具 |

**3. 运行测试**

```powershell
python -m pytest -q
```

本项目共有 77 项测试，覆盖文件读写、编辑器撤销栈、Markdown 渲染、预览分页、单实例通信、主题与 Windows 文件关联。全部通过后再打包。

**4. 执行打包**

```powershell
python -m PyInstaller --noconfirm --clean MdReader.spec
```

- `--clean`：每次构建前清空中间目录，避免残留旧的分析结果。
- `--noconfirm`：不询问直接覆盖 `dist/MdReader.exe`。
- 使用 `MdReader.spec` 而非命令行参数：spec 文件内已经写好 Qt 插件裁剪列表、EXE 图标、控制台窗口关闭、UPX 关闭等配置。

构建时间约 30–60 秒。完成后控制台输出类似：

```
Build complete! The results are available in: D:\...\mdReader\dist
```

### spec 文件要点

`MdReader.spec` 已经按以下目标定制，通常不需要改动：

- **单文件分发**（onefile）：所有依赖打进一个 `MdReader.exe`，双击即运行，无需额外 DLL。
- **无控制台窗口**（`console=False`）：用户双击时不弹出黑窗口。
- **关闭 UPX**（`upx=False`）：避免部分杀毒软件误报；exe 体积约 27.5 MiB。
- **EXE 图标**：`mdreader/resources/app.ico`（包含 16×16 / 32×32 / 48×48 / 256×256 多尺寸）。
- **Qt 插件裁剪**：排除了 `opengl32sw.dll`、`translations/*.qm`、`qdirect2d.dll`、`qminimal.dll`、`qoffscreen.dll` 等未用到的文件。
- **模块排除**：排除了 Qt3D / Multimedia / Bluetooth / Sensors / SerialPort / QML / Quick 等本项目不使用的模块，以及 `tkinter`、`unittest`、`numpy`。

### 常见问题

| 问题 | 原因与解决 |
| --- | --- |
| `PermissionError: [WinError 5] 拒绝访问 dist\MdReader.exe` | 旧的 MdReader.exe 还在运行，文件被占用。关闭所有 MdReader 窗口后重试。 |
| `ModuleNotFoundError` 运行时报 `PySide6` 或 `markdown_it` | 没有在激活虚拟环境后执行打包。先 `.\.venv\Scripts\Activate.ps1` 再 `python -m PyInstaller ...`。 |
| 构建出的 exe 体积大于 50 MiB | 通常是 PyInstaller 分析阶段拉入了额外的 Qt 模块。检查 `MdReader.spec` 的 `excludes` 列表，按需追加，然后 `--clean` 重打。 |
| 杀毒软件误报 | 关闭 UPX 后误报概率已大幅降低。如果仍被拦截，可以向杀软添加排除，或启用 Microsoft Defender 的受控文件夹访问白名单。 |
| 虚拟环境无法激活 | PowerShell 执行策略限制。以管理员运行：`Set-ExecutionPolicy RemoteSigned -Scope CurrentUser -Force`。 |
| 构建后运行找不到 `app.ico` | spec 文件用相对路径引用图标，必须在项目根目录执行打包命令。 |