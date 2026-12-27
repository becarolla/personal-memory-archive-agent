# Personal Memory Archive

把经历、项目和常用信息保存在本机，给 Agent 一个能按需查询、核对版本、提交更正的入口。

> **复制这句话给 Agent**
>
> 请帮我安装 https://github.com/becarolla/personal-memory-archive-agent 。先检查是否已有安装。已有就原地升级并保留数据；首次安装请创建空库。按 INSTALL.md 验证版本和查询入口。

**当前版本 0.4.0**　Windows 10/11 · Python 3.12+ · Git · MIT

核心功能使用 Python 标准库。默认不安装用户级技能，不修改全局配置。OpenKnowledge 为可选功能，需要 Node.js 24+ 和 npm。

## 新用户

在 PowerShell 运行以下命令。安装器会检查依赖，在默认目录安装程序并创建空库，最后显示实际路径。

```powershell
$src = Join-Path $env:TEMP ("pma-" + [guid]::NewGuid())
git clone --depth 1 https://github.com/becarolla/personal-memory-archive-agent.git $src
if ($LASTEXITCODE -ne 0) { throw "Clone failed" }
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "$src\scripts\install.ps1" -Initialize
if ($LASTEXITCODE -ne 0) { throw "Setup failed" }
$archive = Join-Path $env:LOCALAPPDATA "personal-memory-archive"
& "$archive\bin\paq.cmd" personal search --keyword "test" --format json
```

空库返回 `[]`。以上执行策略只作用于该次 PowerShell 进程，组织管理的策略仍然生效。若已有自定义安装，请直接使用下面的原地升级步骤。

## 老用户原地升级

1. 关闭正在写档案的任务。找到原安装目录中的 `.personal-memory-archive-install.json`。建议先备份整个 `data\` 和任何绑定的 Wiki。
2. 使用最新源码中的安装脚本，明确传入原目录。**无需卸载或重新建库。** 下面的 `$archive` 默认指向原标准位置，自定义安装请换成原来的绝对路径。

```powershell
$archive = Join-Path $env:LOCALAPPDATA "personal-memory-archive"
if (!(Test-Path -LiteralPath "$archive\.personal-memory-archive-install.json")) { throw "Check the original installation path" }
$src = Join-Path $env:TEMP ("pma-" + [guid]::NewGuid())
git clone --depth 1 https://github.com/becarolla/personal-memory-archive-agent.git $src
if ($LASTEXITCODE -ne 0) { throw "Clone failed" }
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "$src\scripts\install.ps1" -InstallDir "$archive"
if ($LASTEXITCODE -ne 0) { throw "Update failed" }
```

升级保留已有档案、审核记录、历史版本、待审稿和自定义技能位置。安装器仅替换清单内的程序文件，改动过的旧文件留有备份。若发现原目录没有标记或升级后查询意外为空，请先核实路径和 `PERSONAL_ARCHIVE_HOME`，不要另建空库。

## 0.4.0 新增持续授权与项目补漏

用户可为已有项目登记工作目录、别名和允许核对的文档。使用目录、别名或项目 ID 都能找到同一份记录。授权只覆盖内部重大节点及收尾送审，可随时撤销。个人贡献和对外使用仍须本人批准。

按[项目授权与补漏说明](.agents/skills/personal-archive/references/project-access.md)运行 `project watch` 查看文档变化，核实后再写入或确认无遗漏。检查令牌可拦截过期证据。自动巡检需要用户另行在本机 Agent 中设置日程。安装或升级时不会授予项目权限、创建定时任务或扫描其他目录。

## 0.3.0 的主要变化

- 在项目重大节点登记事实，阶段收尾形成待审经历，个人贡献与对外使用分开核对。
- 关键引用绑定上游项目的具体节点。上游更正会拦截下游过期审批，背景链接和无关变化不触发重审。
- 实测与目标独立审核。原件暂时打不开只记录访问状态，保留已核准的同口径实测。
- 可选的本地 OpenKnowledge 提供项目文档、双向链接和历史。正式审批仍由档案程序执行。

[详细安装、升级、Wiki 配置和排错](INSTALL.md) · [Agent 使用手册](.agents/skills/personal-archive/SKILL.md) · [指标和跨项目规则](.agents/skills/personal-archive/references/openknowledge.md#跨项目引用和指标)

工具面向单人本地使用。只读入口限制可执行的命令。能够直接访问本机文件的进程仍可能读取档案。请勿将档案、Wiki、备份或凭证提交到 Git。
