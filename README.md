# Codex Fastsh · Windows

把下面这段话发给 Codex，即可让它在你的 Windows 电脑上安装 [fastsh](https://github.com/QwinkleTee/fastsh) 1.5.0 和常驻 MCP 适配器。只增加与文件操作有关的全局偏好，保留你现有的设置。

> 请按 https://github.com/Windzp1313/codex-fastsh 的 README 为我的 Windows Codex 全局部署 fastsh_io。先预览和备份，再增量合并。冲突时由你按我现有的规则去重优化，保留我的沙箱与审批权限。完成后验证并告诉我如何回滚。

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

适用原生 Windows x64 或 ARM64、Python 3.13+（仅标准库）、支持下述会话信息的 Codex。建议 PowerShell 7。用稳定的 Python 解释器，避免使用之后会删除的临时虚拟环境。缺少依赖时说明情况，遵循用户的软件安装权限。

将仓库克隆到新的本地临时目录，进入仓库根目录。没有 Git 时可下载 [main 源码包](https://github.com/Windzp1313/codex-fastsh/archive/refs/heads/main.zip) 并解压。先审阅 [安装器](install.py)、[规则段落](rules.md)、[适配器](fastsh_io.py) 和 [版本摘要](builds.py)。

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

从 [v1.5.0 发布页](https://github.com/QwinkleTee/fastsh/releases/tag/v1.5.0) 按架构下载对应 exe，对照上游 SHA256SUMS.txt 与仓库固定摘要。离线时可追加 `--binary '已下载的 exe 完整路径'`，仍校验固定摘要。

| 位置（相对 Codex 用户目录） | 变化 |
|---|---|
| `fastsh-backup-*/` | 保存本次修改前的文件和恢复清单，备份仅保存在本地 |
| `codex-fastsh-v1/` | 独立存放 fastsh.exe、fastsh_io.py、builds.py |
| `config.toml` | 增加 fastsh_io 的 stdio 注册及三项只读工具设置 |
| 全局指令文件 | 追加一段带起止标记的规则 |

重复运行同版本且内容相同时无变更。遇到无法解析的配置、链接路径或内容冲突会停止。重要配置先备份再替换。手动修改的部分需单独记录。

### 4. 验证并交付

再运行一次预览，预期显示 `Already installed`。若 CLI 可用，运行 `codex mcp get fastsh_io`，核对命令和脚本路径。可在 PowerShell 中执行离线测试，测试仅在临时目录中读写合成数据。

```powershell
$homeDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$env:FASTSH_TEST_EXE = Join-Path $homeDir 'codex-fastsh-v1/fastsh.exe'
python -I -B -X utf8 test_setup.py -v
```

刷新 MCP 或开启新会话，在普通项目中用 `read_files` 读取两个已知小文件，确认内容正确。需要测试复制时只用明确授权的临时文件，目标必须不存在，逐项核对 SHA256。报告配置位置、合并的冲突、测试结果和备份位置。若本轮只能完成静态注册或离线测试，请标明尚未验证新会话。

## 回滚

在本仓库根目录运行以下命令，参数用安装时打印的备份目录完整路径。

```powershell
python -I -B -X utf8 install.py --restore '备份目录完整路径'
```

恢复器只处理清单中的文件。安装后再次编辑过的配置将触发保护，需对照备份手工合并。关闭占用新程序的会话后再恢复。备份目录和空安装目录会保留。备份可能含私人配置，请勿上传。

## 兼容性

- 适配器依赖 Codex 在 MCP 调用中提供 `codex/sandbox-state` 和 `codex/sandbox-launcher`。缺失时会拒绝执行，保留原有工具。请勿关闭沙箱来解决。只在可信的本地 Codex 宿主中使用。
- 未承诺所有 Codex 版本都支持这些字段。Windows x64 上已测试下载安装、注册识别、离线读写和恢复。ARM64 已核对发布摘要，尚未实机测试。
- 搜索会忽略部分隐藏目录、依赖与缓存，不适合作为完整文件清单。遇到路径、编码或格式限制，请用原生工具。复制不保证保留元数据，失败时先核实已完成项。
- 参考 [Codex 全局指令](https://developers.openai.com/codex/guides/agents-md/) 和 [MCP 配置](https://developers.openai.com/codex/mcp/)。本仓库独立维护，不分发 fastsh 二进制文件。
