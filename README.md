<div align="center">

<img src="Keyline.svg" width="68" alt="Keyline">

# Keyline

**在屏幕上提问，在原处看懂。**

Windows 桌面助手，支持屏幕问答、原位标注、连续翻译和可中断的键鼠操作。

[下载 Windows x64 版](https://github.com/whaoyi12-droid/Keyline/releases/latest)　·　[快速上手](#快速上手)　·　[隐私与权限](#隐私与权限)　·　[从源码运行](#从源码运行)

<img src="docs/preview.gif" width="800" alt="展开 Keyline，提问资金等值，答案逐字生成，最后显示完成标记">

</div>

## 在当前画面里解决问题

读一页课件时，直接问「这个公式为什么要除以 1.1？」。Keyline 会在屏幕留白处写出解释，必要时用细线指向公式。看完后按 **Esc** 收回，课件仍停在原处。

| 想做什么 | 可以这样说 |
| --- | --- |
| 对照两张图 | `问屏 分别解释左右两图，再告诉我关键区别` |
| 追问刚才的回答 | `为什么左边那一步可以这么算？用存款利息举例` |
| 给画面编号 | `给每个视频封面标上序号` |
| 边读边翻译 | `连续翻译这个英文网页` |
| 执行多步任务 | `把 PPT 翻到下一页，再讲解这一页` |
| 只移动鼠标 | `看图 搜索框` |
| 直接使用快捷键 | `本地 PPT 下一页` |

**屏幕标注**　回答框按内容展开，支持多框、引导线、重点标记与常用 LaTeX 公式。滚动停稳后重新寻找目标，页面失效时收起。空间不够时可拖动或从四角调整比例。

**连续操作**　DeepSeek 根据目标选择工具，程序在本机校验参数、焦点和落点。执行时可以补充指令、确认候选目标或按 Esc 停止。网页搜索发生在可见浏览器里。

**会话续接**　输入 `/resume` 或 `切换对话` 打开本机会话列表，双击一条记录即可继续。也可直接输入 `/resume #A1B2` 或 `#A1B2`。输入 `/new` 或 `新对话` 重新开始，历史记录仍在。输入 `单问 问题` 隔离这一轮。

## 快速上手

需要 Windows 10/11 x64、主显示器、网络和支持图片及工具调用的 [DeepSeek API 密钥](https://platform.deepseek.com/)。云端服务可能产生费用。便携版已包含 Python 运行环境。

1. 从 [Releases](https://github.com/whaoyi12-droid/Keyline/releases/latest) 下载 `Keyline-v版本号-windows-x64.zip`，完整解压。保留同目录下的 `_internal`。
2. 双击 `Keyline.exe`。在顶部专用密码框或工作台中输入自己的密钥。一次使用一个密钥，保存后只显示配置状态。需要更换时，在工作台选择 **更换密钥**。
3. 按 **Ctrl + Alt + 空格** 或点击屏幕顶部短条，输入 `问屏 这页在讲什么？`。
4. 每次启动后的首次云端请求会显示授权范围，阅读后再次按 **Enter** 确认。后续普通指令按一次即可。切换到其他目标应用等操作仍会单独询问。

<details>
<summary><strong>常用交互与快捷键</strong></summary>

| 操作 | 效果 |
| --- | --- |
| Shift + Enter | 在输入框换行 |
| Ctrl + ↑ / ↓ | 调取本次运行的输入历史 |
| 拖动正文或四角 | 移动回答框或调整长宽比，字号不变 |
| Ctrl + 拖选正文 | 复制选区，公式按 LaTeX 源码复制 |
| Ctrl + 单击 | 复制公式，或确认后打开外链 |
| Esc | 停止任务或收回答案 |
| 右键回答框 | 收回答案 |
| `设置` / `工作台` | 管理密钥、悬停展开、动效和关闭行为 |
| `记录` | 查看最近的工具步骤和耗时 |

</details>

## 阅读与标注

多框回答按生成顺序编号。整组文字显示并停稳后，Keyline 根据目标大小和可用空白选择手绘箭头、回环或圈注。路径可能穿过正文时会尝试换方向，没有合适路线就省略连线。关闭界面动效后直接显示静态标注。

## 工作台与更新

从 v1.0.1 起，检查更新和下载会沿用环境变量或 Windows 手动代理设置。若 v1.0.0 能查到新版却无法下载，请先从 [最新发布页](https://github.com/whaoyi12-droid/Keyline/releases/latest) 手动下载一次 Windows x64 压缩包，解压后启动新版。

<img src="docs/workbench.png" width="800" alt="Keyline 深色工作台，侧边栏包含会话日志和检查更新，右侧管理 API 密钥与桌面交互">

单击托盘图标或再次打开程序即可进入工作台。默认关闭工作台后顶部短条仍然可用。要彻底退出，在托盘菜单里选择「退出 Keyline」。

点击工作台左下角 **检查更新** 才会匿名查询 GitHub 最新稳定版。确认下载后，程序会核对 SHA-256 和文件大小，解压到 `%LOCALAPPDATA%\Keyline\versions` 下的独立文件夹，保留旧版和源码。

从 v1.0.2 开始，校验和解压完成后自动启动新版，不弹出文件夹。如果还有任务或未完成的输入，处理完后点击 **启动新版** 即可。使用 v1.0.1 升级时仍需点击一次 **启动新版**。

点击 **打开安装目录** 可定位当前运行的版本，方便重新固定快捷方式。手动下载 ZIP 时可用 PowerShell 的 `Get-FileHash` 与同名 `.sha256` 文件核对。

## 隐私与权限

| 情况 | 数据范围 |
| --- | --- |
| 普通指令 | 首先将任务文字和本次会话的近期文字历史发送给 DeepSeek 选择工具。纯文字回答无需截图。 |
| 问屏 | 主屏整图、问题及相关上下文，可能附最近一张相关旧图。主屏上的其他窗口、通知也可能入图。 |
| 视觉操作 | 经授权的目标窗口图、任务、工具结果和补充说明。连续翻译在浏览器滚动稳定后更新窗口图。 |
| 本地命令 | `本地 ` 前缀的快捷操作本次不请求模型。其文字记录可能进入之后的云端上下文。 |
| 本机存储 | 密钥、偏好与会话文字使用 Windows DPAPI 按当前用户加密。保留旧版数据目录 `%LOCALAPPDATA%\MiniSkydive`，不归档截图。任务摘要和诊断日志为本机明文，请勿上传。 |

> [!IMPORTANT]
> 先隐藏敏感资料再问屏。程序会限制发送、付款、密码输入等操作，但模型可能看错按钮或窗口。请在旁观察，在空白测试文档中试用。已完成的输入和点击无法通过 Esc 撤销。聊天仅用于导航、搜索和填写草稿，发送由本人完成。

当前以主屏为主。混合缩放、遮挡、游戏画面、受保护窗口、同标题页面及非常规控件可能影响定位。数学排版支持 MathText 子集，解析失败时显示源码。

## 从源码运行

建议使用 Windows x64、Python 3.12 和 .NET Framework 4。用 PowerShell 在仓库根目录运行。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\build.ps1
.\Keyline.exe
```

源码模式的启动器需要保留源码和 `controls.exe`，启动顺序优先使用 `KEYLINE_PYTHON` 指定的解释器，再尝试兼容配置、项目虚拟环境和系统 Python。

<details>
<summary><strong>工程结构、测试与打包</strong></summary>

| 模块 | 职责 |
| --- | --- |
| `island.py` · `brand.py` · `dashboard.py` | 顶部输入、品牌动效、工作台和托盘 |
| `commands.py` · `planner.py` · `toolkit.py` | 本地入口、任务编排与原生工具声明 |
| `screen.py` · `answer.py` · `guide.py` | 问屏、逐字显示、排版避让与引导线 |
| `agent.py` · `desktop.py` · `gateway.py` | 窗口采样、键鼠控制和执行前检查 |
| `storage.py` · `session.py` · `updates.py` | 加密存储、会话和版本更新 |

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.20.0
.\.venv\Scripts\python.exe package.py
```

在干净的独立目录中打包。生成的 `dist` 目录包含应用文件夹、Windows ZIP 和校验文件。修改图形后可先运行 `brand.py` 重新生成 SVG 与 ICO。

</details>

## 反馈与致谢

可在 [Issues](https://github.com/whaoyi12-droid/Keyline/issues) 提供 Windows 版本、显示缩放、Keyline 版本、复现步骤与预期结果。请先移除聊天内容、截图中的隐私和 API 密钥。

Windows 控件助手改编自 [OpenSky](https://github.com/saadkamal/opensky/blob/74d5ffc89b2e226566711c428eb3aff845706757/app/controls/windows-helper.cs)，保留 [MIT 许可](opensky/LICENSE)。其他依赖见[第三方声明](notices/README.md)。
