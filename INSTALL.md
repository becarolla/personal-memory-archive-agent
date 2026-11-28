# 安装 personal-memory-archive

> 仓库：<https://github.com/becarolla/personal-memory-archive-agent>
> 公开仓库；MIT License；只支持 Windows + Python 3.12。

安装口令只放在 [README 首屏](README.md)，避免两处不一致；本文是它背后的手动步骤和选项。

## 手动安装

```powershell
$src = Join-Path $env:TEMP ("pma-" + [guid]::NewGuid())
git clone https://github.com/becarolla/personal-memory-archive-agent.git $src
& "$src\scripts\install.ps1"
```

默认安装到 `%LOCALAPPDATA%\personal-memory-archive`，只装程序，不写任何用户级/全局配置。

## 选哪种安装

| 你的安装方 | 参数 | 结果 |
|---|---|---|
| 有用户级技能接入的 Agent（读 `~/.agents/skills/<名称>/SKILL.md`，例如 Codex CLI） | `-InstallUserSkill` | 除程序外，写一个 wrapper 技能指向安装目录的只读入口和完整说明；新开会话可发现 |
| 能执行 PowerShell/CLI 的 Agent，或只想自己用 | 不加参数（默认） | 只装程序；把安装器打印的 `bin\paq.cmd` 绝对路径写进对应项目的 `AGENTS.md` |

- 默认不安装任何用户级技能，也不动 `~/.agents`、`~/.codex/AGENTS.md`、你已有的技能或全局权限。
- 以前用旧版默认装过技能的：重复运行会自动保留并更新那个技能，不用额外参数。
- 旧版装过技能、现在只想要程序：加 `-SkipCodexSkill`，旧技能原样保留不再更新；不想要就
  先卸载，或确认 `~/.agents/skills/personal-memory-archive` 里有本工具的标记文件
  `.personal-memory-archive-skill.json` 后手动删掉该目录。
- 自定义：`-InstallDir "<用户级目录>"`、`-SkillRoot "<技能根>"`（默认 `%USERPROFILE%\.agents\skills`）、
  `-SkillName <名称>`（默认 `personal-memory-archive`）。默认技能名被别的技能占用时，安装器会
  拒绝覆盖，请换 `-SkillName` 或用默认的纯程序安装。
- 旧参数名 `-CodexSkillRoot` / `-CodexSkillName` / `-SkipCodexSkill` 仍可用（分别等价于
  `-SkillRoot` / `-SkillName` / 纯程序安装）。

## 安装器做什么、不做什么

做：

- 复制前检查 Python 3.12+ 和 Git；缺依赖直接给出可操作错误，不报告安装成功。
- 只从你刚克隆的已知仓库复制文件，不下载并执行任意远程脚本。
- 复制到安装目录；代码文件内容不同时先备份为 `*.bak-时间戳`。
- 用安装标记 `.personal-memory-archive-install.json` 记录自有文件哈希。
- 升级时清理旧版安装包随带的 `examples\` 示例文件，但只删哈希匹配（未被你改过）的；
  改过的保留并提示。

不做：

- 不初始化数据库，不建示例档案、不生成演示数据，不跑测试。
- 不改 `~/.codex/AGENTS.md` 或任何全局 Agent 配置。
- 不覆盖非空且不是本工具安装的目录（会拒绝，让你换目录）。

## 安装后

管理命令在安装目录执行：

```powershell
cd "$env:LOCALAPPDATA\personal-memory-archive"

# 首次使用：初始化自己的本地库（安装器不会建库）
python -m personal_archive --home "$env:LOCALAPPDATA\personal-memory-archive\data" init

# 只读查询（从任意工作目录可用绝对路径）
& "$env:LOCALAPPDATA\personal-memory-archive\bin\paq.cmd" personal search --keyword <词> --format json
```

- 写入、审核、查询的最小流程和候选 JSON 模板见 [README](README.md)。
- 有用户级技能的 Agent（例如 Codex）：新开一个会话即可发现用户级技能；wrapper 指向安装目录的真实入口和
  `AGENTS.md`/完整技能，不依赖仓库相对路径。
- 其他 Agent：安装目录根部有 `AGENTS.md`；从别的项目目录启动时，请把安装器打印的
  绝对路径加入**该项目的** `AGENTS.md`，不要改全局配置。

## 更新/重复安装

再次运行同一安装脚本即可。已存在的 `data\` 会保留；代码文件内容不同时先备份。安装器
只接管带自有安装标记的目录；非空且非本工具目录会拒绝覆盖。

## 卸载

```powershell
& "<安装目录>\scripts\uninstall.ps1" -InstallDir "<安装目录>"
```

卸载按安装标记和每个文件的 SHA-256 只删自有、未修改的代码/技能文件；**始终保留
`data\`**、备份、陌生文件和用户修改过的文件，只清理空目录。需要删除数据时请确认
目录后手动处理；不修改全局 Agent 配置。

## 隐私

- 数据只保存在本机安装目录的 `data/`；工具不主动上传、不联网、不起服务。
- 你让云端 Agent 查询时，Agent 可能把命中的检索片段发送给模型服务；是否发送由你和
  该 Agent 的配置决定。
- 不要把真实资料、真实路径、账号凭据提交到 Git 或写进示例。

## 许可

MIT License，Copyright (c) 2026 becarolla。见根目录 `LICENSE`。
