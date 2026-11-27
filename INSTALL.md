# 安装 personal-memory-archive

> 仓库：<https://github.com/becarolla/personal-memory-archive-agent>
> 公开仓库；MIT License；只支持 Windows + Python 3.12。

## 一句话（复制给 Agent）

请从 `https://github.com/becarolla/personal-memory-archive-agent.git` 克隆仓库，运行其中的 `scripts/install.ps1` 安装到我的用户目录并注册 Codex 用户技能 `~/.agents/skills/personal-memory-archive`，然后告诉我 `bin\paq.cmd` 的绝对路径、技能路径和卸载命令；不要覆盖我已有的配置，不要创建示例个人档案，不要读取我的私人数据。

## 从空目录执行（人/Agent 均可）

```powershell
$src = Join-Path $env:TEMP ("pma-" + [guid]::NewGuid())
git clone https://github.com/becarolla/personal-memory-archive-agent.git $src
& "$src\scripts\install.ps1"
```

默认安装到 `%LOCALAPPDATA%\personal-memory-archive`，并写用户级 Codex 技能
`%USERPROFILE%\.agents\skills\personal-memory-archive\SKILL.md`；可用 `-InstallDir`
指定其他用户级目录。安装器会打印实际路径。

- 只装程序、不要用户级技能：`scripts/install.ps1 -SkipCodexSkill`。
- 默认技能名被占用：安装器会拒绝覆盖，请用
  `-CodexSkillName personal-memory-archive-<唯一后缀>`，或 `-SkipCodexSkill`。
- 不写 `~/.codex/AGENTS.md`，不改用户已有技能或全局权限。

## 安装后

```powershell
# 只读查询（从任意工作目录可用绝对路径）
& "$env:LOCALAPPDATA\personal-memory-archive\bin\paq.cmd" personal search --keyword <词> --format json

# 初始化自己的本地库（安装器不会自动建库，也不会建示例档案）
python -m personal_archive --home "$env:LOCALAPPDATA\personal-memory-archive\data" init
```

- Codex：新开一个会话即可发现用户级技能；wrapper 指向安装目录的真实入口和
  `AGENTS.md`/完整技能，不依赖仓库相对路径。
- 通用 Agent：安装目录根部有 `AGENTS.md`；从其他工作目录启动时，请让用户把安装器
  打印的绝对路径加入**该项目的** `AGENTS.md`，不要改全局配置。
- 支持形态：Codex CLI（用户级技能）+ 任何能读 `AGENTS.md`/`SKILL.md` 并执行
  PowerShell 的 Agent；**不要求 DSH**。本次只验证安装/入口，不跑 Agent 模型端到端。
- 依赖：Windows 10/11、Python 3.12、Git；不使用 pip/npm。安装器先检查 Python 3.12
  和 Git，缺依赖会直接给出可操作错误，不报告安装成功。

## 更新/重复安装

再次运行同一安装脚本即可。已存在的 `data\` 会保留；代码文件内容不同时先备份为
`*.bak-时间戳`。安装器只接管带自有安装标记的目录；非空且非本工具目录会拒绝覆盖。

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
- 安装脚本只复制你刚克隆的已知仓库文件，不下载并执行任意远程脚本。

## 许可

MIT License，Copyright (c) 2026 becarolla。见根目录 `LICENSE`。
