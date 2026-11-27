# personal-memory-archive

> **一句话安装（复制给 Agent，或发给另一台电脑）**
>
> 请把 `https://github.com/becarolla/personal-memory-archive-agent.git` 克隆到临时目录，运行其中的 `scripts/install.ps1` 安装到我的用户目录并注册 Codex 用户技能 `~/.agents/skills/personal-memory-archive`，然后把 `bin\paq.cmd` 的绝对路径、技能路径和卸载命令告诉我；不要覆盖我已有的配置，不要创建示例个人档案，不要读取我的私人数据。
>
> 仓库是**公开**的，可匿名读取；许可证为 **MIT**。
>
> 依赖：Windows 10/11、Python 3.12、Git；不需要 pip/npm，不要求 DeepSeek Harness。
> 安装器只从你刚克隆的已知仓库复制本地文件，不下载并执行任意远程脚本。
> 详细步骤见 [INSTALL.md](INSTALL.md)。

## 安装（推荐）

从任意空目录执行：

```powershell
$src = Join-Path $env:TEMP ("pma-" + [guid]::NewGuid())
git clone https://github.com/becarolla/personal-memory-archive-agent.git $src
& "$src\scripts\install.ps1"
```

默认安装到 `%LOCALAPPDATA%\personal-memory-archive`，并写一个**用户级 Codex 技能**到
`%USERPROFILE%\.agents\skills\personal-memory-archive\SKILL.md`（跨工作区可发现，新开
Codex 会话生效）。安装器会打印实际路径；重复运行会更新代码并保留已有 `data\`，冲突
文件先备份为 `*.bak-时间戳`。不会自动初始化数据库，也不会创建示例档案。

- 只用通用 Agent、不要用户级技能：运行 `scripts/install.ps1 -SkipCodexSkill`。
- 默认技能名已被别的技能占用：安装器会拒绝覆盖，请用
  `-CodexSkillName personal-memory-archive-<唯一后缀>`，或用 `-SkipCodexSkill`。
- 自定义安装位置：`-InstallDir "<用户级空目录>"`；卸载命令以安装器打印的为准。

卸载（**始终保留数据**，不提供自动删数据）：

```powershell
& "<安装目录>\scripts\uninstall.ps1" -InstallDir "<安装目录>"
```

安装标记（`.personal-memory-archive-install.json`）记录本次安装拥有的文件和技能；
卸载只删除哈希匹配的自有代码/技能文件，保留 `data\`、备份、陌生文件和用户修改过的
文件，并且只清理空目录。需要删除数据时，请确认目录后**手动**处理。

## 支持的 Agent

- **Codex CLI**：安装器默认写用户级技能
  `%USERPROFILE%\.agents\skills\personal-memory-archive\SKILL.md`；该 wrapper 指向安装
  目录的真实 `bin\paq.cmd`、`AGENTS.md` 和完整技能，新开 Codex 会话即可跨工作区发现。
  安装目录根 `AGENTS.md` 也可供在安装目录启动的 Agent 使用。
- **通用 Agent**：任何能读 `AGENTS.md`/`SKILL.md` 并执行 PowerShell 的 Agent 都可使用；
  可加 `-SkipCodexSkill` 只装程序；不要求装 DSH，不修改 `~/.codex/AGENTS.md`、已有技能
  或全局权限。
- 若 Agent 从其他工作目录启动且没有用户级技能，把安装器打印的 `bin\paq.cmd` 绝对路径
  和技能路径加入该项目自己的 `AGENTS.md`（由你/你的 Agent 决定，安装器不代写）。

> 本次只验证安装、入口和技能文件可发现；未跑 Agent 模型端到端。

一个**本地、单用户、离线**的个人记忆档案库，只用 Python 3.12 标准库。

它把“已审核事实”和“待审核候选”分开：查询只返回已批准内容；新增/更正先提交候选，
再人工批准，旧版本自动保留。适合记录经历、项目、基本资料、技能、兴趣，以及模板、
设备、清单等通用记忆。

> 本仓库中的示例、测试数据全部是虚构的；不要把自己的真实资料提交到 Git。

## 环境

- Windows 10/11（入口是 `bin\paq.cmd`）
- Python 3.12（无需安装第三方包）

## 5 分钟安装

1. 获取代码（或解压发布包），进入项目根目录：

```powershell
cd <项目根>
python --version
```

2. 初始化本地库（默认写到项目下 `data/`，该目录已被 `.gitignore` 忽略）：

```powershell
python -m personal_archive init
```

3. 确认只读入口可用：

```powershell
& ".\bin\paq.cmd" personal search --keyword 示例 --format json
```

空库返回 `[]` 是正常的。

## 最小读写示例（全部虚构）

先提交一个示例经历候选：

```powershell
python -m personal_archive candidate submit --file .\examples\candidate-experience.json
```

再批准（审核人写一个本机标识即可）：

```powershell
python -m personal_archive review approve cand-example-exp-001 --reviewer local-user
```

按稳定 ID 查询：

```powershell
& ".\bin\paq.cmd" query --view resume --id exp-example-data-intern --format json
```

搜索/发现 ID：

```powershell
& ".\bin\paq.cmd" personal search --keyword 模拟 --format json
```

查看版本历史（管理 CLI）：

```powershell
python -m personal_archive personal history --id exp-example-data-intern
```

> `personal history`、`candidate`、`review` 是管理命令；日常只读请用 `bin\paq.cmd`。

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

`paq.cmd` 是受限只读入口，会拒绝写命令和 `--home`；它从脚本所在位置推导项目根，
可在任意工作目录用绝对路径调用。

## 接自己的 Agent

1. 安装后的根目录已有 `AGENTS.md` 和 `.agents\skills\personal-archive\`；如果 Agent
   只从别的项目工作目录启动，请把安装器打印的路径加入**那个项目自己的** `AGENTS.md`
   （安装器不修改你的全局配置）。
2. 在项目自己的 `AGENTS.md` 或系统提示中加入最小约定：

```markdown
## 本地个人档案

- 任务涉及本人经历、项目、技能、偏好、模板/设备/清单等个人事实时，先用
  `<安装目录>\bin\paq.cmd personal search --keyword <词>` 发现 ID，再按 ID 取详情。
- `<安装目录>\bin\paq.cmd` 是只读入口；新增/更正先提交候选，经我批准后生效。
- 不把真实资料写进代码、测试、日志或 Git。
```

3. 模拟/测试必须显式指向模拟目录，不要指向真实库：

```powershell
$env:PERSONAL_ARCHIVE_HOME = "$env:TEMP\pma-mock-home"
python -m personal_archive --home $env:PERSONAL_ARCHIVE_HOME init
```

## 数据与隐私

- 默认数据只在本机安装目录的 `data/`，不联网、不上传、不起服务。
- 不要把 `data/` 提交到 Git；`.gitignore` 已忽略。
- **云端模型可能收到检索片段**：你让云端 Agent 查档案时，Agent 可能把命中的字段
  发送给模型服务；是否发送、发送多少由你和该 Agent 的配置决定。本工具不主动上传。
- 定期把 `data/` 复制到你控制的位置；复制前确认目标可信。
- 不要把真实资料、真实路径、账号凭据写进示例或测试。
- 这是单人本地工具，不是多用户权限系统。

## 回归测试

发布源码仓库包含 `tests/`；安装副本默认不带测试。要在源码目录运行 55 项回归：

```powershell
python -m unittest discover -s tests -v
```

本次安装只做轻量入口检查，未跑完整测试。

## License

MIT License，Copyright (c) 2026 becarolla。完整文本见 [LICENSE](LICENSE)。

