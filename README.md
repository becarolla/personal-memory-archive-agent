# personal-memory-archive

把个人经历、项目、技能和常用信息存成一份本地档案，让 AI Agent 需要时按需查询，而不是靠猜。

关键词：个人档案库 · AI Agent 记忆 · Agent 记忆库 · 本地知识库 · 离线知识管理 · 简历素材管理 · Windows 本地工具

> **安装（复制这一句给 Agent，或发给另一台电脑）**
>
> 请帮我安装 https://github.com/becarolla/personal-memory-archive-agent

> **当前版本：0.2.0。** 版本号只来自 `personal_archive/__init__.py` 的 `__version__`，安装器会打印实际安装目录、版本和数据状态；装完在安装目录运行 `python -m personal_archive --version` 核对。本仓库没有 Git tag/Release，安装以 `main` 当前提交为准；如果 `--version` 显示旧版本，说明你克隆/使用的是旧源码，重新克隆 `main` 再装，不要把旧结果当成 0.2.0。

公开仓库，MIT 许可；Windows 10/11 + Python 3.12+ + Git，不需要 pip/npm。安装器只在你刚克隆到本机的已知文件之间复制：默认不写任何全局/用户级配置，不初始化数据库，不创建示例数据，不跑测试。

**已验证环境**（2026-11-28 本轮隔离验收）：Windows 11 + PowerShell 7.7 + Python 3.12.5 + Git 2.54。
**准入条件**：Windows 10/11、Python 3.12+、Git；低于 3.12 或缺 Git 时安装器在复制前停止。已在 3.12.5 验证，不等于其他 Python 版本也可用。

## 它做什么

把「已审核的事实」和「待审核的候选」分开：

- **查询只返回已批准内容**；新增和更正先提交候选，再由你本人批准。
- **定向取用**：按关键词发现稳定 ID，再按 ID 取单条详情，不整库导出。
- **可追溯**：每次批准生成新版本，旧版本保留在历史里，不会静默覆盖。
- **通用记忆**：除经历/项目外，还能存基本资料、教育、技能、兴趣，以及模板、设备、清单等。

数据只在本机安装目录的 `data\`，不联网、不上传、不起服务。

## 安装

默认安装（只装程序，不写任何用户级配置）：

```powershell
$src = Join-Path $env:TEMP ("pma-" + [guid]::NewGuid())
git clone https://github.com/becarolla/personal-memory-archive-agent.git $src
& "$src\scripts\install.ps1"
```

默认安装到 `%LOCALAPPDATA%\personal-memory-archive`；安装器会打印**实际**安装目录、版本、Python 命令、只读入口、管理命令、数据状态和卸载命令。

自定义目录（可以含空格，命令里始终加引号）：

```powershell
& "$src\scripts\install.ps1" -InstallDir "$env:USERPROFILE\Documents\Personal Archive"
```

- 安装器不会创建 `data\`，也没有 `-Initialize` 参数；第一次建库由你按下一节手动执行。
- 安装器也不会改写 `~/.codex/AGENTS.md`、你已有的技能或全局权限。
- 换位置、更新、卸载和技能安装的完整选项见 [INSTALL.md](INSTALL.md)。

## 第一次使用（安装器不建库）

先确认安装器打印的实际路径，并在安装目录执行管理命令。下面的 `$archive` 换成你机器上的实际路径（含空格也要保留引号）：

```powershell
$archive = "<安装器打印的安装目录，例如 C:\Users\you\AppData\Local\personal-memory-archive>"
cd $archive

# 0. 确认是否已初始化；False 才是未初始化，不要对已有库重复 init
Test-Path "$archive\data\store.json"

# 1. 初始化自己的本地库
python -m personal_archive --home "$archive\data" init

# 2. 提交一条候选（候选文件放在安装目录外，路径写绝对路径）
python -m personal_archive --home "$archive\data" candidate submit --file "$env:USERPROFILE\Documents\cand-001.json"

# 3. 本人批准，生成 v1
python -m personal_archive --home "$archive\data" review approve cand-20261128-001 --reviewer <你的标识>
```

- 管理命令**都在安装目录执行**，用安装器验证过的那个 Python（安装器输出的 `Python:` 行；通常是 `python`，只有 `py -3` 时就用 `py -3`）。
- 每条管理命令都显式写 `--home "<实际数据目录>"`，并且前后一致；不要省略 `--home` 后依赖当前目录。候选文件也写明确路径（绝对路径或从当前目录出发的完整相对路径），不要靠“文件在别处”的隐含位置。
- 候选 JSON 模板见 [INSTALL.md](INSTALL.md#第一次使用)；`init` 是幂等的，重复运行不会覆盖已有库。

查询用只读入口，从**任意工作目录**都可以调用绝对路径：

```powershell
& "$archive\bin\paq.cmd" personal search --keyword <词> --format json
& "$archive\bin\paq.cmd" query --view resume --id <ID> --format json
```

`paq.cmd` 是受限只读入口，会拒绝写命令和 `--home`；它从脚本所在安装目录推导数据位置，不需要也不会接受 `--home`。`PERSONAL_ARCHIVE_HOME` 只用于测试/模拟，正常使用不要设置。

## 更新

更新就是**用新源码的新安装脚本，对同一个实际安装目录再运行一次**：

```powershell
$src = Join-Path $env:TEMP ("pma-" + [guid]::NewGuid())
git clone https://github.com/becarolla/personal-memory-archive-agent.git $src
& "$src\scripts\install.ps1" -InstallDir $archive
```

- 安装器会打印 `Version: 0.2.0 (previous: ...)`；旧安装没有记录版本时显示 `previous: not recorded (older install)`。
- **数据保留**：`data\` 不会被复制、覆盖或初始化；升级前后 `store.json` 保持不变。
- **自定义技能设置保留**：之前用 `-SkillRoot` / `-SkillName` 装过用户级技能的，升级时不用重复参数，安装器会沿用原来的根目录和名称，并更新 wrapper；不会偷偷在默认根再装一个。
- 代码文件内容不同时先备份为 `*.bak-时间戳`；升级后用 `python -m personal_archive --version` 核对。
- 版本号只有 `__version__` 变化时才会变；如果改了源码但没改版本号，`Version:` 仍显示旧号，这是源码的问题，不是安装器缓存。

## 卸载

```powershell
& "$archive\scripts\uninstall.ps1" -InstallDir $archive
```

- 只删安装标记里、且 SHA-256 未变的代码/技能文件；**始终保留 `data\`**、安装标记、备份和你修改过的文件。
- 只删安装器生成且未被修改的 wrapper 技能，不碰你原有的技能、技能根目录里的其他内容或全局 Agent 配置。
- 需要删数据时，先确认目录，再手动删除 `$archive\data`；不要为了“卸干净”直接删整个安装目录。

## 支持哪些 Agent / 技能发现

分两类，接入方式不同。安装器默认只装程序，不改你的任何全局配置。

| 类型 | 怎么装 | 怎么接上 |
|---|---|---|
| **有用户级技能接入的 Agent**：会读 `%USERPROFILE%\.agents\skills\<名称>\SKILL.md` 的运行时（例如 Codex CLI） | `install.ps1 -InstallUserSkill` | 安装器写一个 wrapper 技能，指向安装目录的只读入口和完整说明 |
| **能执行 PowerShell/CLI 的 Agent**：任何能跑命令的 Agent（其他 CLI、IDE 内置 Agent 等） | 默认安装，不加参数 | 没有自动发现机制：把安装器打印的 `bin\paq.cmd` 绝对路径和说明写进**你那个项目自己的** `AGENTS.md` |

### 用户级技能：新会话发现验收

安装器打印 `User-level skill: ...\SKILL.md` 后，按下面做一次真实验收：

1. **完全退出**当前 Agent 会话，再新开一个会话（不是在同一会话里继续，也不是新开终端但复用旧进程）。
2. 在新会话里直接问一个需要档案的问题，例如「用我的档案看看我适合什么岗位」。
3. 预期：Agent 先运行 `<安装目录>\bin\paq.cmd personal search ...` 发现 ID，再按 ID 取详情；不需要你重复提供档案内容。
4. 如果没反应：确认该运行时确实读 `%USERPROFILE%\.agents\skills`；检查 `<技能目录>\SKILL.md` 和 `.personal-memory-archive-skill.json` 存在；再看下一节自检。**本工具不能替不读该目录的运行时自动发现技能。**
5. 升级后也按同样方式新开会话复验；wrapper 里带 `Version:`，可用来确认技能指向的是新安装。

### 覆盖说明

- 默认技能根是 `%USERPROFILE%\.agents\skills`；只有显式 `-InstallUserSkill` 才写它。自定义用 `-SkillRoot` / `-SkillName`。
- Codex 也读**项目内** `.agents\skills`；不想写用户根时，用 `-InstallUserSkill -SkillRoot "<项目>\.agents\skills"`，只对该项目的新会话生效。
- 这只覆盖“会读该目录”的运行时，不等于“装了对所有 Agent 生效”；也不修改 `~/.codex/AGENTS.md`、你已有的技能或全局权限。
- 不读该目录的 Agent 需要你或该 Agent 自己把绝对路径写进**项目自己的** `AGENTS.md`（安装器不代写，也不改全局配置）。
- Codex CLI 只是这一类里的例子；如果你的 Codex 版本不读该目录，以实际行为为准，改用项目 `AGENTS.md` 接入。

## 自检与排错

没有单独的 `doctor` 命令；下面几条就是完整自检，按顺序执行：

```powershell
python --version                                  # 需要 3.12+（已验证 3.12.5）
git --version                                     # 安装器需要
cd $archive
python -m personal_archive --version              # 应为 0.2.0；旧源码会显示旧号
python -m personal_archive --help                 # 应列出 init/candidate/review/query 等
& "$archive\bin\paq.cmd" --help                   # 应只列出三类只读查询
Test-Path "$archive\data\store.json"              # False = 未初始化
```

| 实际现象 | 检查 | 处理 |
|---|---|---|
| `Python 3.12+ required` | `python --version`、`py -3 --version` | 装 Python 3.12，确保 `python` 或 `py -3` 指向它，再重跑安装器 |
| `Refusing non-empty directory without this tool's marker` | 看清安装器打印的目录 | 换一个空目录或已有本工具标记的目录；不要删未知目录来绕过 |
| `No owned install marker at ...` | 卸载目录是否是本工具装的 | 只卸载本工具安装；确认后手动处理，或换 `-InstallDir` |
| `数据目录不存在: ...`（`paq.cmd`） | `Test-Path "<安装目录>\data\store.json"` | 先按第一次使用执行 `init --home "<实际数据目录>"` |
| `--version` 不是 0.2.0 | 源码是否旧克隆 | 重新克隆 `main`，用新源码的 `install.ps1` 再装；不要把旧版当新版 |
| 新会话没发现技能 | 运行时是否读 `%USERPROFILE%\.agents\skills` | 新开会话复验；不读就用项目 `AGENTS.md` 接入 |
| 升级后仍提示旧版本 | `python -m personal_archive --version` 的输出 | 确认 `-InstallDir` 是同一个实际目录；确认安装器打印的 `Version:` |

安装器没有 `doctor`、`-Initialize`、`-Force` 这类额外开关；遇到上面未覆盖的错误，把安装器完整输出和实际路径发出来再排查。

## 接自己的 Agent

1. 如果 Agent 从别的项目目录启动、又没有用户级技能，把下面这段放进**那个项目自己的** `AGENTS.md`（安装器不代写，也不改全局配置）：

```markdown
## 本地个人档案

- 任务涉及本人经历、项目、技能、偏好、模板/设备/清单等个人事实时，先用
  `<安装目录>\bin\paq.cmd personal search --keyword <词>` 发现 ID，再按 ID 取详情。
- `<安装目录>\bin\paq.cmd` 是只读入口；新增/更正先提交候选，经我批准后生效。
- 不把真实资料写进代码、测试、日志或 Git。
```

2. 验证/模拟时把 `PERSONAL_ARCHIVE_HOME` 指到明确的模拟目录，**同时**给管理 CLI 显式 `--home` 同一个绝对路径，不要指向真实 `data\`。

## 版本与发布

- 版本号唯一来源：`personal_archive/__init__.py` 的 `__version__`（当前 `0.2.0`）。安装器复制后会在安装目录运行 `python -m personal_archive --version` 自检，版本不一致就报错停止。
- 本仓库没有 Git tag 或 Release；发布文档以 `main` + `__version__` 标识。需要固定点时，用你实际克隆的提交（`git rev-parse HEAD`），不要编造 tag/hash。
- 安装器不建库、不建示例数据、不跑测试；公开仓库也不分发测试和虚构示例。

## 目录结构

```text
<安装目录>\
  bin\paq.cmd                                只读入口
  personal_archive\                          程序（Python 标准库）
  .agents\skills\personal-archive\SKILL.md   完整技能说明
  AGENTS.md                                  给 Agent 的最小约定
  scripts\install.ps1 / uninstall.ps1        安装与卸载
  data\                                      你的数据（安装器不创建，不上传）
```

## 数据与隐私

- 默认数据只在本机安装目录的 `data/`，不联网、不上传、不起服务。
- 不要把 `data/` 提交到 Git；`.gitignore` 已忽略。
- **云端模型可能收到检索片段**：你让云端 Agent 查档案时，Agent 可能把命中的字段发送给模型服务；是否发送、发送多少由你和该 Agent 的配置决定。本工具不主动上传。
- 定期把 `data/` 复制到你控制的位置；复制前确认目标可信。
- 这是单人本地工具，不是多用户权限系统。

## 开发

公开仓库只发运行所需文件：不带测试套件、不带虚构示例数据，也没有示例档案。回归测试和演示数据保留在作者内部的开发副本，不随仓库或安装包分发。版本、Python/Git 依赖和安装目录冲突检查由安装器在复制前完成。

## License

MIT License，Copyright (c) 2026 becarolla。完整文本见 [LICENSE](LICENSE)。
