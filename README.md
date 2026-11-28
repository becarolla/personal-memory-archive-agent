# personal-memory-archive

把个人经历、项目、技能和常用信息存成一份本地档案，让 AI Agent 需要时按需查询，而不是靠猜。

关键词：个人档案库 · AI Agent 记忆 · Agent 记忆库 · 本地知识库 · 离线知识管理 · 简历素材管理 · Windows 本地工具

> **安装（复制这一句给 Agent，或发给另一台电脑）**
>
> 请帮我安装 https://github.com/becarolla/personal-memory-archive-agent

公开仓库，MIT 许可；Windows 10/11 + Python 3.12 + Git，不需要 pip/npm。安装器只在你刚克隆到本机的已知文件之间复制：默认不写任何全局/用户级配置，不初始化数据库，不创建示例数据，不跑测试。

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

安装到 `%LOCALAPPDATA%\personal-memory-archive`，安装器会打印实际路径和卸载命令。
如果安装方支持用户级技能（见下节），加 `-InstallUserSkill` 一并安装技能。

换安装位置、更新、卸载和隐私说明见 [INSTALL.md](INSTALL.md)。

## 支持哪些 Agent

分两类，接入方式不同。安装器默认只装程序，不改你的任何全局配置。

| 类型 | 怎么装 | 怎么接上 |
|---|---|---|
| **有用户级技能接入的 Agent**：会读 `~/.agents/skills/<名称>/SKILL.md` 的运行时（例如 Codex CLI） | `install.ps1 -InstallUserSkill` | 安装器写一个 wrapper 技能，指向安装目录的只读入口和完整说明；新开会话即可发现 |
| **能执行 PowerShell/CLI 的 Agent**：任何能跑命令的 Agent（其他 CLI、IDE 内置 Agent 等） | 默认安装，不加参数 | 没有自动发现机制：把安装器打印的 `bin\paq.cmd` 绝对路径和 `AGENTS.md` 写进**你那个项目自己的** `AGENTS.md`，由你或该 Agent 决定 |

- 只有第一类会写 `~/.agents/skills`；它不等于「装了对所有 Agent 生效」，也不修改
  `~/.codex/AGENTS.md`、你已有的技能或全局权限。
- 第二类不要求特定运行时，不要求 DeepSeek Harness；是否自动读 `AGENTS.md` 由该 Agent 自己决定。

## 第一次使用

1. 初始化自己的本地库（安装器不会建库）。以下管理命令都在安装目录执行：

```powershell
cd "$env:LOCALAPPDATA\personal-memory-archive"
python -m personal_archive --home "$env:LOCALAPPDATA\personal-memory-archive\data" init
```

2. 写一条自己的真实资料：把下面的模板存成 `cand-001.json`（尖括号处换成你的内容），
   提交候选后再批准：

```json
{
  "candidate_id": "cand-20261128-001",
  "entry_id": "exp-my-first-entry",
  "kind": "experience",
  "operation": "create",
  "submitted_by": "local-user",
  "title": "<职位或角色>",
  "organization": "<组织>",
  "dates": {"start": "2024-01", "end": "2024-06"},
  "responsibilities": ["<你负责的事>"],
  "personal_contribution": ["<你本人做成的事>"],
  "team_results": ["<团队结果>"],
  "unknowns": [],
  "sources": [
    {"source_id": "src-001", "type": "chat", "locator": "chat://local/import#1"}
  ]
}
```

```powershell
python -m personal_archive candidate submit --file .\cand-001.json
python -m personal_archive review approve cand-20261128-001 --reviewer <你的标识>
```

3. 查询（只读入口，从任意工作目录用绝对路径调用）：

```powershell
& "$env:LOCALAPPDATA\personal-memory-archive\bin\paq.cmd" personal search --keyword <词> --format json
& "$env:LOCALAPPDATA\personal-memory-archive\bin\paq.cmd" query --view resume --id exp-my-first-entry --format json
```

> `init`、`candidate`、`review`、`history` 是管理命令；日常查询用 `bin\paq.cmd`。

## 写入、审核、版本

- **新建**：`candidate submit --file <候选.json>` → `review approve <候选ID> --reviewer <标识>`。
- **更正**：候选里 `operation=update`、`base_version=<当前版本>`，只提交要改的字段；
  局部字段/成员会合并，未提交内容保留。
- **审核**：`review list` / `review show` / `review approve` / `review reject`。
- **历史**：每次批准生成新版本，旧版本在 `history` 中可查；不会静默覆盖。
- **通用记忆**：`kind=memory`，用 `attributes` 保存嵌套信息；成员列表用
  `member_keys` 声明身份字段，按身份合并/显式删除。详细格式见
  `.agents/skills/personal-archive/SKILL.md`。

## 只读入口 vs 管理 CLI

| 入口 | 用途 | 放行 |
|---|---|---|
| `bin\paq.cmd` | Agent 日常查询 | `personal search`、`personal show`、`query --view resume\|portfolio` |
| `python -m personal_archive` | 本机维护 | 初始化、候选、审核、历史、审计、渲染 |

`paq.cmd` 是受限只读入口，会拒绝写命令和 `--home`；它从脚本所在位置推导安装目录，
可在任意工作目录用绝对路径调用。

## 接自己的 Agent

1. 如果 Agent 从别的项目目录启动、又没有用户级技能，把下面这段放进**那个项目自己的**
   `AGENTS.md`（安装器不代写，也不改全局配置）：

```markdown
## 本地个人档案

- 任务涉及本人经历、项目、技能、偏好、模板/设备/清单等个人事实时，先用
  `<安装目录>\bin\paq.cmd personal search --keyword <词>` 发现 ID，再按 ID 取详情。
- `<安装目录>\bin\paq.cmd` 是只读入口；新增/更正先提交候选，经我批准后生效。
- 不把真实资料写进代码、测试、日志或 Git。
```

2. 验证/模拟时把 `PERSONAL_ARCHIVE_HOME` 指到明确的模拟目录，不要指向真实 `data\`。

## 更新与卸载

- **更新**：再跑一次同样的安装脚本。已有 `data\` 保留；代码文件内容不同时先备份为
  `*.bak-时间戳`。
- 旧版安装包随带的 `examples\` 示例文件会在升级时清掉：只删未被你改过的（哈希匹配），
  改过的保留并提示；不碰 `data\` 和你的其他文件。
- **卸载**：`& "<安装目录>\scripts\uninstall.ps1" -InstallDir "<安装目录>"`。只删安装标记
  里、且哈希未变的代码/技能文件，**始终保留 `data\`**、备份和你的改动；需要删数据时
  请确认目录后手动处理。

## 目录结构

```text
<安装目录>\
  bin\paq.cmd                                只读入口
  personal_archive\                          程序（Python 标准库）
  .agents\skills\personal-archive\SKILL.md   完整技能说明
  AGENTS.md                                  给 Agent 的最小约定
  data\                                      你的数据（安装器不创建，不上传）
```

## 数据与隐私

- 默认数据只在本机安装目录的 `data/`，不联网、不上传、不起服务。
- 不要把 `data/` 提交到 Git；`.gitignore` 已忽略。
- **云端模型可能收到检索片段**：你让云端 Agent 查档案时，Agent 可能把命中的字段
  发送给模型服务；是否发送、发送多少由你和该 Agent 的配置决定。本工具不主动上传。
- 定期把 `data/` 复制到你控制的位置；复制前确认目标可信。
- 这是单人本地工具，不是多用户权限系统。

## 开发

公开仓库只发运行所需文件：不带测试套件、不带虚构示例数据，也没有示例档案。回归测试
和演示数据保留在作者内部的开发副本，不随仓库或安装包分发。版本、Python/Git 依赖
和安装目录冲突检查由安装器在复制前完成。

## License

MIT License，Copyright (c) 2026 becarolla。完整文本见 [LICENSE](LICENSE)。
