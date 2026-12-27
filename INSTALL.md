# Windows 安装与升级指南

本仓库通过 `main` 分发，程序版本由 `personal_archive/__init__.py` 提供。当前版本为 **0.4.0**。仅发布程序、技能、安装工具及可选 Wiki 接入文件。请将真实数据留在仓库外。

## 给安装助手

1. 先确认 Windows、Python 3.12+ 和 Git 可用。使用 `python`，或在仅有 Windows 启动器时使用 `py -3`。检查 `PERSONAL_ARCHIVE_HOME` 是否指向其他档案。不要擅自清除或改写已有设置。
2. 优先用用户指定的安装目录和已有技能中记录的安装路径，其次检查 `%LOCALAPPDATA%\personal-memory-archive` 及其中的安装标记。发现多个副本时确认要使用哪个。用户要升级而找不到旧路径时，先确认位置，避免把另一份空库当作升级结果。
3. 从官方仓库新克隆独立源码目录。已有安装传 `-InstallDir` 指向原目录，省略 `-Initialize`。首次安装需要开箱即用时加 `-Initialize`。默认不创建用户级技能，也不联网安装 Wiki 依赖。用户明确选择后才启用对应选项。
4. 校验退出码、安装器打印的实际目录、版本和只读入口。升级前后比较原档案文件的 SHA-256，报告是否一致即可，不打印档案正文。若内容意外变化，先停写并核对原目录与备份。
5. 不代替用户批准业务候选、公开材料或改变系统权限。安装提示以真实命令结果为准。

## 取得最新源码

以下代码块在同一个 PowerShell 窗口中按需执行。已有源目录可以保留，下面的命令为每次安装创建独立副本。

```powershell
$src = Join-Path $env:TEMP ("pma-" + [guid]::NewGuid())
git clone --depth 1 https://github.com/becarolla/personal-memory-archive-agent.git $src
if ($LASTEXITCODE -ne 0) { throw "Clone failed" }
$installer = Join-Path $src "scripts\install.ps1"
$archive = Join-Path $env:LOCALAPPDATA "personal-memory-archive"
```

自定义路径可将最后一行替换为 `$archive = 'D:\Tools\Personal Archive'`。源码和安装目录应相互独立。使用 PowerShell 7 且本机允许本地脚本时也可直接运行 `& $installer -InstallDir "$archive" -Initialize`。以下命令的 RemoteSigned 仅对新进程生效，不改动长期策略。受组织管理的电脑请遵守管理员要求。

## 首次安装

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "$installer" -InstallDir "$archive" -Initialize
if ($LASTEXITCODE -ne 0) { throw "Setup failed" }
```

只想装程序时省略 `-Initialize`。稍后可用同一安装命令添加空库。已有 `store.json` 时不会重建它。目录里已有数据文件却找不到 `store.json` 时，先检查原文件或恢复备份。

## 0.1.x / 0.2.x / 0.3.x 原地升级与重复安装

请退出正在修改数据的任务，保留原目录和其中的安装标记。建议将完整 `data\` 和已绑定的 Wiki 备份到受信任的本地位置。下面按原目录更新并校验 `store.json`，没有初始化过的旧安装也可更新。

```powershell
if (!(Test-Path -LiteralPath "$archive\.personal-memory-archive-install.json")) { throw "Check original path" }
$store = Join-Path $archive 'data\store.json'
$before = if (Test-Path -LiteralPath $store) { (Get-FileHash -LiteralPath $store -Algorithm SHA256).Hash }
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "$installer" -InstallDir "$archive"
if ($LASTEXITCODE -ne 0) { throw "Update failed" }
if ($before -and ($before -ne (Get-FileHash -LiteralPath $store -Algorithm SHA256).Hash)) { throw "Check archive before continuing" }
```

- 原数据格式继续可用。升级不会重新初始化、迁移或合并档案，不会清空备份、旧示例、陌生文件或知识库。
- 只更新清单内的文件。变更前的程序文件和被更新的技能入口以 `*.bak-时间戳` 保存。若自行修改了程序，请比对备份再决定合并哪些内容。
- 已安装的工具自有用户技能会沿用原目录和名称。要保留旧入口原文，传 `-SkipCodexSkill`。已手动移除的用户技能不会自动重建。
- 原来通过 Git 直接运行源码且没有安装标记时，请在原工作方式下升级源码，并单独备份数据。不要把安装器指向没有标记的非空目录。
- 升级只更新程序。未结构化的历史文字不会自动被改写为指标或推断成关键依赖，旧关联无法唯一确认时需要复核。

## 验证安装

```powershell
Set-Location -LiteralPath $archive
python -m personal_archive --version
python -m personal_archive --help
& "$archive\bin\paq.cmd" --help
& "$archive\bin\paq.cmd" personal search --keyword "test" --format json
```

版本应为 `personal_archive 0.4.0`。新空库查询返回 `[]`。仅安装程序尚未初始化时，最后一条会报告数据目录不存在。旧库用一个已知关键词复核。管理命令在安装目录执行，明确指定 `--home`。只读入口可从任意工作目录使用绝对路径调用，拒绝管理命令及 `--home`。如果设置了 `PERSONAL_ARCHIVE_HOME`，只读查询会使用该目录。模拟时须使用独立的绝对路径，环境变量和管理命令的 `--home` 保持一致。

## 可选功能

| 参数 | 行为 |
| --- | --- |
| `-InstallDir` | 指定不存在、为空或有匹配安装标记的实际目录 |
| `-Initialize` | 首次使用时创建空库，跳过已有库 |
| `-InstallUserSkill` | 在用户的 `.agents\skills` 中注册指向本机程序的技能入口，默认名称为 `personal-memory-archive` |
| `-SkillRoot`、`-SkillName` | 自定义技能根和名称，兼容旧参数 `-CodexSkillRoot`、`-CodexSkillName` |
| `-SkipCodexSkill` | 不改已有用户技能，不与 `-InstallUserSkill` 同时使用 |
| `-WithWiki` | 从 npm 安装锁定的可选依赖，需要 Node.js 24+、npm 和 Git |
| `-Quiet`、`-Help` | 减少输出，或仅查看用法 |

### Agent 技能

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "$installer" -InstallDir "$archive" -InstallUserSkill
```

此操作会写入用户技能目录，不会修改全局指令。重新打开支持该目录的 Agent 会话，验证能否找到只读入口。其他运行环境可按项目指定安装器提供的完整路径和 [技能说明](.agents/skills/personal-archive/SKILL.md)。完整技能及其脚本保留在安装目录。请按实际分工填写项目职责。

### OpenKnowledge

核心档案功能无需 npm。选择启用本地文档、双向链接和修改历史时，可在首次安装时加 `-WithWiki`，也可稍后对原安装运行。依赖下载需要网络，安装器不会把档案上传给 npm。首次绑定需已初始化的档案以及**另一个独立空目录**。已有绑定可以跳过绑定步骤。

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "$installer" -InstallDir "$archive" -WithWiki
if ($LASTEXITCODE -ne 0) { throw "Wiki setup failed" }
Set-Location -LiteralPath $archive
$data = Join-Path $archive 'data'
$vault = Join-Path $env:LOCALAPPDATA 'personal-memory-wiki'
if (!(Test-Path -LiteralPath "$data\openknowledge.json")) {
    python -m personal_archive --home "$data" wiki init --vault "$vault"
    if ($LASTEXITCODE -ne 0) { throw "Check your archive and vault" }
}
& "$archive\bin\pawiki.cmd" open
```

打开时启动本机回环服务。既有项目可用 `bin\pawiki.cmd open --id <项目ID>` 按需接入。Wiki 与档案审批分别核对，必要时用 `bin\pawiki.cmd pending` 和 `bin\pawiki.cmd sync --pending` 补传。可选依赖失败时核心程序仍可用。若已有依赖不完整，请保留旧依赖目录并检查提示，不要清空资料目录。

## 可选的项目授权和文档检查

升级默认保留原数据目录及其中的 `project-bindings.json`（如果存在）。无绑定的项目沿用原有明确授权流程，升级后不自动开通权限。先按[项目授权说明](.agents/skills/personal-archive/references/project-access.md)核对项目 ID、工作区、资料范围和用户授权，再执行绑定。

在安装目录运行以下命令查看已授权项目文档的变化。请把数据路径换成实际使用的档案库。新安装未登记任何项目时返回 `[]`。

```powershell
Set-Location -LiteralPath $archive
$data = Join-Path $archive 'data'
python -m personal_archive --home "$data" project watch
```

已绑定的项目记录节点时提供 `--workspace`。做定期补漏时同时提供本次 `--token`，先查回收据再确认已核对。需要定期检查时，请由用户在自己的 Agent 中设置日程和项目范围。撤销授权使用 `project revoke --id <项目ID>`。存放绑定信息的文件只适用于原本机档案位置。迁移到另一台电脑需重新核实路径与权限。

## 第一次使用

在安装目录按 [技能说明](.agents/skills/personal-archive/SKILL.md) 准备自己的候选 JSON，保存在 Git 仓库之外。以下为命令形式，请用实际候选文件和编号。提交后先看全文，仅在确认这一版后执行批准。

```powershell
$data = Join-Path $archive 'data'
python -m personal_archive --home "$data" candidate submit --file "$env:USERPROFILE\Documents\candidate.json"
python -m personal_archive --home "$data" review list
```

查询个人经历时先按关键词定位，以 `query --view resume` 读取内部记录。对外用途单独查 `portfolio`。已核准的同一口径实测在原件暂不可查时可保留，目标与实测分开核对。详见[指标与项目依赖规则](.agents/skills/personal-archive/references/openknowledge.md#跨项目引用和指标)。

## 卸载与排错

- 在安装目录外运行 `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "$archive\scripts\uninstall.ps1" -InstallDir "$archive"`。卸载依据安装标记及文件哈希清理本工具的程序文件，保留数据、安装标记、用户改动、备份和独立 Wiki。可选依赖目录也会保留。
- 目录冲突时核对原安装标记、实际路径及技能名称，不要清空数据来解决报错。
- 版本不符时核实当前目录和新源码的提交。安装脚本应来自新克隆，不能从旧安装副本运行。
- Python 需要 3.12 及以上，若只有 `py -3` 就用它替代示例中的 `python`。找不到 Git 时先安装 Git for Windows。
- 本工具面向单人使用。直接拥有本机文件权限的程序可以访问档案，请独立保护备份、档案及知识库。
