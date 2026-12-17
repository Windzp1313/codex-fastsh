# Codex Fastsh · Windows

把这段话发给 Codex 即可。如果想省事，在末尾加上「直接安装」。

> 请按 https://github.com/Windzp1313/codex-fastsh 的 README 给我的 Windows Codex 全局部署 fastsh_io。已有规则先备份再增量合并，冲突时按我的使用习惯优化。

## 安装时只选一次

**给 Codex 的第一步**。收到部署请求后，如果用户没有指定方式，先展示以下四个选项让用户选择一次，默认选中 A。手动运行安装脚本时由参数选择，`--apply` 单独使用即 A。用户说「直接安装」「最省事」或已指定选项时直接执行对应方式。

| 选项 | 安装方式 | 查上游更新 | 测安装前后速度 |
|---|---|---|---|
| **A · 直接安装（默认）** | 用仓库验证过的组合 | 否 | 否 |
| B · 先看更新 | 由你的 Codex 对比版本和兼容性 | 是 | 否 |
| C · 看提速 | 按默认版本安装并实测 | 否 | 是 |
| D · 全部 | 对比版本并实测 | 是 | 是 |

A 和 C 默认安装 [fastsh 1.5.0](https://github.com/QwinkleTee/fastsh/releases/tag/v1.5.0)，复用 PATH 上已有的稳定版 PowerShell 7，缺少时为 Codex 安装 [PowerShell 7.7.1 便携版](https://github.com/PowerShell/PowerShell/releases/tag/v7.7.1)。不查新版，不覆盖系统 PowerShell。安装依赖下载和基本功能检查仍会执行。

## 能做什么

| 工具 | 用途 | 边界 |
|---|---|---|
| `read_files` | 一次读取多个 UTF-8 小文件 | 合计小于 48 KiB |
| `list_files` | 按目录和文件名模式列举 | 支持简单 glob |
| `search_files` | 批量搜索字面量 | 返回文件名，正则、上下文和行号用原生工具 |
| `copy_files` | 复制普通文件并返回每项 SHA256 | 只建新文件，目录须存在，整批不保证原子性 |

使用当前项目相对路径，每批 1–64 项。三个只读工具与复制分开声明。服务按会话复用，首次使用时启动 fastsh，退出后不需要后台服务。频繁读取时能省去重复启动 Shell 的时间，单次简单查询仍可直接用原生工具。

**不会改变** `sandbox_mode`、`approval_policy`、删除权限、PATH 或其他客户端。没有通用 Shell、删除、覆盖、联网或安装软件的 MCP 接口。安装过程需要访问 GitHub，支持指定已下载的二进制文件。

## 给负责部署的 Codex

仅在用户已经要求部署时执行以下流程。将对方已有的全局偏好、团队要求和项目规则纳入判断。不要把仓库本身当成目标工作项目，也不要把用户配置发到仓库、日志或对话中。

### 1. 检查环境与预览

适用原生 Windows x64 或 ARM64、Python 3.13+（仅标准库）、支持下述会话信息的 Codex。安装前无需准备 PowerShell 7。用稳定的 Python 解释器，避免使用之后会删除的临时虚拟环境。缺少依赖时说明情况，遵循用户的软件安装权限。

将仓库克隆到新的本地临时目录，进入仓库根目录。没有 Git 时可下载 [main 源码包](https://github.com/Windzp1313/codex-fastsh/archive/refs/heads/main.zip) 并解压。先审阅 [安装器](install.py)、[规则段落](rules.md)、[适配器](fastsh_io.py)、[版本摘要](builds.py)、[下载逻辑](releases.py) 和 [测速脚本](benchmark.py)。

**A / C 跳过更新检查。B / D 先运行** `python -I -B -X utf8 install.py --check-updates`。这条命令只查询版本。

1. 由当前 Codex 对比用户本机版本、仓库基线和两个上游的最新稳定版。查阅 [fastsh 发布说明](https://github.com/QwinkleTee/fastsh/releases/latest) 和 [PowerShell 发布说明](https://github.com/PowerShell/PowerShell/releases/latest)，检查架构、MCP 协议、输出格式和摘要。即使本仓库长期没有维护，也请主动判断旧限制是否仍适用。
2. 有兼容新版时在预览和安装命令中都加 `--latest`。已有同版或更高的稳定 PowerShell 7 时复用。版本相同可直接使用基线。发现兼容性问题时说明原因，优先选已验证的组合。不要假定新版一定更快。
3. 若 GitHub API 限流，脚本会核对官方发布页跳转。无法取得可信的新摘要时明确告知用户并使用基线。报告版本选择依据。不在日常启动时查更新。

**四种方式都先预览**

```powershell
python -I -B -X utf8 install.py
```

默认只预览。若使用 `py -3.14` 等启动器，后续命令使用同一解释器。安装目录为当前用户的 `CODEX_HOME`，未设置时采用 `~/.codex`。如果实际 Codex 使用了其他配置目录，先在安装进程中指定正确的 `CODEX_HOME`。

### 2. 处理既有规则

- 在本地对照 [rules.md](rules.md) 与预览指向的全局指令。优先选择非空 `AGENTS.override.md`，否则选择 `AGENTS.md`。检查已有 Shell、文件读写、MCP 和权限约定。
- 无冲突时直接进入下一步。存在文字重复或冲突时，在本次下载副本的 `rules.md` 里合并同义项，只保留应新增的内容，保留首尾标记。已有更严格的限制优先。不要替换整份全局指令。
- 若预览提示已有同名服务、旧版标记或自定义 `fastsh_io` 规则，请先比较差异。已满足的部分直接复用。需人工合并时先为相关文件做独立备份，只修改对应段落，保留其他键、注释、编码和换行。不要用重复注册、移除限制或直接覆盖来消除冲突。无法判断哪种行为符合用户意图时，明确说明剩余冲突。
- 安装器做结构检查，语义上的取舍由执行部署的 Codex 完成。若本地调整了模板，请保留调整后的副本，以便后续比对。

### 3. 安装

```powershell
python -I -B -X utf8 install.py --apply
```

上面是 A 的命令。B 根据比较结果决定是否加 `--latest`。C 加 `--benchmark`。D 同时应用 B 的版本选择和 C 的测速参数。测速参数须随首次安装一起传入。

默认安装从上游按架构下载并校验固定 SHA256。离线可追加 `--binary 'fastsh.exe 完整路径'` 和 `--pwsh-zip 'PowerShell ZIP 完整路径'`。`--latest` 核对 GitHub 发布资产 SHA256 和 fastsh 校验清单。

| 位置（相对 Codex 用户目录） | 变化 |
|---|---|
| `fastsh-backup-*/` | 保存本次修改前的文件和恢复清单，备份仅保存在本地 |
| `codex-fastsh-v1/` | 独立存放 fastsh.exe、fastsh_io.py、builds.py |
| `config.toml` | 增加 fastsh_io 的 stdio 注册，不写入工具审批偏好 |
| `codex-pwsh-*/` | 需要时独立安装的便携版，路径写入受管规则 |
| 全局指令文件 | 追加一段带起止标记的规则 |

从旧版迁移时只更新可识别的原版规则段，已有工具审批偏好原样保留。重复运行同版本且内容相同时无变更。遇到无法解析的配置、链接路径或内容冲突会停止。重要配置先备份再替换。手动修改的部分需单独记录。

### 4. 验证并交付

使用相同的版本参数再运行一次预览，预期显示 `Already installed`。若 CLI 可用，运行 `codex mcp get fastsh_io`，核对命令和脚本路径。安装器会用临时文件检查适配器能否读取、检索和复制。以下额外离线测试使用固定的 fastsh 1.5.0 摘要，仅用于基线版本，测试在临时目录中读写合成数据。

```powershell
$homeDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$env:FASTSH_TEST_EXE = Join-Path $homeDir 'codex-fastsh-v1/fastsh.exe'
python -I -B -X utf8 test_setup.py -v
```

刷新 MCP 或开启新会话，在普通项目中用 `read_files` 读取两个已知小文件，确认内容正确。需要测试复制时只用明确授权的临时文件，目标必须不存在，逐项核对 SHA256。报告配置位置、合并的冲突、测试结果和备份位置。若本轮只能完成静态注册或离线测试，请标明尚未验证新会话。

## 如何报告提速

C / D 在同一临时目录读取同一批 4 个小文件，逐轮校验内容。安装前测 CMD 和已有 PowerShell 7 的单次启动批量读取，安装后测适配器常驻工作进程。每项单列首次耗时，再取 10 次中位数。安装前没有 PowerShell 7 时只测 CMD 基线。

分别报告各基线的毫秒数、首次耗时、热调用倍数（原耗时 ÷ 新耗时）与耗时降幅。低于 1 倍时说明变慢。已有部署时只能报告原生命令与常驻进程的差异。该测试不含客户端调度、审批、网络或模型推理，不能推算整轮对话速度。A / B 不运行性能测试。

## 回滚

在本仓库根目录运行以下命令，参数用安装时打印的备份目录完整路径。

```powershell
python -I -B -X utf8 install.py --restore '备份目录完整路径'
```

恢复器只处理清单中的文件。安装后再次编辑过的配置将触发保护，需对照备份手工合并。关闭占用新程序的会话后再恢复。备份目录、空安装目录和独立的 PowerShell 便携版缓存会保留。备份可能含私人配置，请勿上传。

## 兼容性

- 适配器依赖 Codex 在 MCP 调用中提供 `codex/sandbox-state` 和 `codex/sandbox-launcher`。缺失时会拒绝执行，保留原有工具。请勿关闭沙箱来解决。只在可信的本地 Codex 宿主中使用。
- 未承诺所有 Codex 版本都支持这些字段。Windows x64 上已测试下载安装、注册识别、离线读写和恢复。ARM64 已核对发布摘要，尚未实机测试。
- 搜索会忽略部分隐藏目录、依赖与缓存，不适合作为完整文件清单。遇到路径、编码或格式限制，请用原生工具。复制不保证保留元数据，失败时先核实已完成项。
- 参考 [Codex 全局指令](https://developers.openai.com/codex/guides/agents-md/) 和 [MCP 配置](https://developers.openai.com/codex/mcp/)。本仓库独立维护，不分发 fastsh 二进制文件。
