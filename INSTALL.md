# 安装 personal-memory-archive

> 仓库：<https://github.com/becarolla/personal-memory-archive-agent>
> 当前版本：**0.2.0**；公开仓库、MIT License；Windows 10/11 + Python 3.12+ + Git。
> 安装口令只放在 [README 首屏](README.md)，避免两处不一致；本文是它背后的手动步骤、选项和验收。

版本号唯一来源是 `personal_archive/__init__.py` 的 `__version__`。本仓库没有 Git tag/Release，安装以 `main` 当前提交为准；需要固定点时用你实际克隆的提交（`git rev-parse HEAD`），不要编造 tag/hash，也不要把旧提交的安装结果称作 0.2.0。

## 已验证环境与准入

- **已验证**（2026-11-28 隔离验收）：Windows 11、PowerShell 7.7、Python 3.12.5、Git 2.54。
- **准入条件**：Windows 10/11、Python 3.12+、Git。安装器在复制前检查；Python 低于 3.12 或找不到 Git 会直接停止，不会留下半装目录。
- 已验证的 Python 是 3.12.5；更高的小版本理论上兼容，但没有逐版验证。不要用 3.11 或更早版本硬装。

## 手动安装

```powershell
$src = Join-Path $env:TEMP ("pma-" + [guid]::NewGuid())
git clone https://github.com/becarolla/personal-memory-archive-agent.git $src
& "$src\scripts\install.ps1"
```

默认安装到 `%LOCALAPPDATA%\personal-memory-archive`，只装程序，不写任何用户级/全局配置。

自定义安装目录（可含空格）：

```powershell
& "$src\scripts\install.ps1" -InstallDir "$env:USERPROFILE\Documents\Personal Archive"
```

安装器会打印**实际**安装目录，后续命令都用这个路径，不要假设它一定是 `%LOCALAPPDATA%`。

## 参数

| 参数 | 结果 |
|---|---|
| 不加参数（默认） | 只装程序；不写 `~/.agents`，不改全局配置 |
| `-InstallDir "<目录>"` | 装到指定目录；目录需为空、不存在，或已有本工具标记 |
| `-InstallUserSkill` | 除程序外，写一个用户级 wrapper 技能，指向安装目录的只读入口和完整说明 |
| `-SkillRoot "<目录>"` | 技能根；默认 `%USERPROFILE%\.agents\skills` |
| `-SkillName <名称>` | 技能目录名；默认 `personal-memory-archive`；1–64 位字母/数字/点/下划线/连字符 |
| `-SkipCodexSkill` | 纯程序安装；已存在的技能原样保留、不再更新 |
| `-Quiet` | 少打印；错误仍会输出 |
| `-Help` | 只打印用法，不检查 Python/Git，不写文件 |

- 旧参数名 `-CodexSkillRoot` / `-CodexSkillName` / `-SkipCodexSkill` 仍可用（分别等价于 `-SkillRoot` / `-SkillName` / 纯程序安装）。
- `-InstallUserSkill` 和 `-SkipCodexSkill` 不能同时用。
- 以前用旧版默认装过技能的：重复运行会自动保留并更新那个技能，不用额外参数。
- 旧版装过技能、现在只想要程序：加 `-SkipCodexSkill`，旧技能原样保留不再更新；不想要就先卸载，或确认技能目录里有本工具的标记文件 `.personal-memory-archive-skill.json` 后手动删掉。
- 默认技能名被别的技能占用时，安装器会拒绝覆盖；换 `-SkillName`，或用纯程序安装。

## 安装器做什么、不做什么

做：

- 复制前检查 Python 3.12+ 和 Git；缺依赖直接给出可操作错误，不报告安装成功。
- 读取源码的 `__version__`，复制后**在安装目录实际运行** `python -m personal_archive --version`，版本不一致就报错停止。
- 只从你刚克隆的已知仓库复制文件，不下载并执行任意远程脚本。
- 复制到安装目录；代码文件内容不同时先备份为 `*.bak-时间戳`。
- 用安装标记 `.personal-memory-archive-install.json` 记录自有文件哈希和版本。
- 升级时清理旧版安装包随带的 `examples\` 示例文件，但只删哈希匹配（未被你改过）的；改过的保留并提示。
- 只读地检查 `data\store.json` 是否存在，用来区分“未初始化 / 已存在 / 可确认”的状态。

不做：

- 不初始化数据库，不建示例档案、不生成演示数据，不跑测试；**没有 `-Initialize`**。
- 不创建 `data\`，也不写 `data\`。
- 不改 `~/.codex/AGENTS.md` 或任何全局 Agent 配置。
- 不覆盖非空且不是本工具安装的目录（会拒绝，让你换目录）。
- 不删除你改过的代码或技能文件；不碰你原有的技能。

## 安装后先看三行

安装器末尾会打印：

```text
Installed: <实际安装目录>
Version: 0.2.0 (previous: ...)
Data: <实际数据目录> (not initialized; the installer did not create it)
```

- `Version:` 是本次装进去的版本；`previous:` 是旧安装标记里的版本，旧安装没有记录时显示 `not recorded (older install)`。
- `Data:` 区分三种状态：已初始化（可确认，会显示条目数）、目录存在但没有 `store.json`（未初始化/不完整）、目录不存在（未初始化）。安装器只读，不改这三种状态。
- 紧接着会打印一段可复制的 `Next (copy):`；按它执行即可，不要自己改成别的路径。

## 第一次使用

管理命令都在**实际安装目录**执行，用安装器验证过的那个 Python（输出里的 `Python:` 行；通常是 `python`，只有 `py -3` 时用 `py -3`）。每条命令都显式带 `--home "<实际数据目录>"`，前后保持一致；候选文件也写明确路径。

```powershell
$archive = "<安装器打印的实际安装目录>"   # 例如 C:\Users\you\AppData\Local\personal-memory-archive
$data = "$archive\data"
cd $archive

# 0. 版本与初始化状态
python -m personal_archive --version
Test-Path "$data\store.json"              # False = 未初始化

# 1. 初始化（幂等；已有库不会覆盖）
python -m personal_archive --home $data init
```

写一条自己的真实资料：把下面的模板存成 `$env:USERPROFILE\Documents\cand-001.json`（尖括号处换成你的内容），然后提交、批准：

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
python -m personal_archive --home $data candidate submit --file "$env:USERPROFILE\Documents\cand-001.json"
python -m personal_archive --home $data review approve cand-20261128-001 --reviewer <你的标识>
```

查询（只读入口，从任意工作目录用绝对路径调用）：

```powershell
& "$archive\bin\paq.cmd" personal search --keyword <词> --format json
& "$archive\bin\paq.cmd" query --view resume --id exp-my-first-entry --format json
```

- `init`、`candidate`、`review`、`history` 是管理命令，用 `python -m personal_archive`；日常查询用 `bin\paq.cmd`。
- `paq.cmd` 不接受 `--home`：它从脚本所在安装目录推导数据位置。`PERSONAL_ARCHIVE_HOME` 只用于测试/模拟，正常使用不要设置。
- 首次写真实资料前，先确认 `data\` 是你自己的目录；不要把真实资料写进代码、测试、日志或 Git。

## 更新/重复安装

用**新源码的新安装脚本**，对同一个实际安装目录再运行一次：

```powershell
$src = Join-Path $env:TEMP ("pma-" + [guid]::NewGuid())
git clone https://github.com/becarolla/personal-memory-archive-agent.git $src
& "$src\scripts\install.ps1" -InstallDir $archive
```

- 安装器打印 `Version: <新版本> (previous: <旧版本|not recorded>)`，并在复制后运行 `python -m personal_archive --version` 自检。
- **数据保留**：`data\` 不在安装文件清单里，升级前后 `store.json` 不变；不会重新初始化。
- **自定义技能设置保留**：之前用 `-SkillRoot` / `-SkillName` 装过技能的，升级时即使不重复这两个参数，安装器也会从旧标记沿用原来的技能根和名称，更新原 wrapper；不会在默认根再建一个。
- 代码文件内容不同时先备份为 `*.bak-时间戳`；升级后旧文件仍可对照。
- 旧版随包带的 `examples\` 会被清理，但只删未被你改过（哈希匹配）的；你的修改和其他文件保留。
- 版本号只有源码 `__version__` 变化时才会变；改了源码但没改版本号，`Version:` 仍显示旧号，这是源码问题。

升级后核对：

```powershell
cd $archive
python -m personal_archive --version     # 应为 0.2.0
Test-Path "$data\store.json"             # 仍为 True；数据没被重建
& "$archive\bin\paq.cmd" personal search --keyword <词> --format json
```

## 卸载

```powershell
& "$archive\scripts\uninstall.ps1" -InstallDir $archive
```

- 按安装标记和每个文件的 SHA-256，只删自有、未修改的代码/技能文件；**始终保留 `data\`**、安装标记、备份、陌生文件和用户修改过的文件，只清理空目录。
- 只删安装器生成且未被修改的 wrapper 技能；不碰技能根里的其他技能，也不改全局 Agent 配置。
- 需要删除数据时，先确认目录，再手动处理 `$archive\data`；不要为了“卸干净”直接删整个安装目录。
- 卸载后重新安装到同一目录仍是安全的：标记还在，`data\` 还在。

## 技能：默认根、新会话验收、覆盖说明

默认技能根是 `%USERPROFILE%\.agents\skills`。只有显式 `-InstallUserSkill` 才写它；默认安装不创建 `.agents`。

```powershell
# 默认根 + 默认名称
& "$src\scripts\install.ps1" -InstallUserSkill

# 自定义根和名称（路径可含空格）
& "$src\scripts\install.ps1" -InstallUserSkill -SkillRoot "$env:USERPROFILE\Documents\my skills" -SkillName "my-archive"

# 项目级（Codex 会读项目内 .agents\skills；只影响该项目的新会话）
& "$src\scripts\install.ps1" -InstallDir "<安装目录>" -InstallUserSkill -SkillRoot "<项目>\.agents\skills"
```

### 新会话发现验收

1. **完全退出**当前 Agent 会话，再新开一个会话（不是在同一会话里继续，也不是只开新终端但复用旧进程）。
2. 在新会话直接问一个需要档案的问题，例如「用我的档案看看我适合什么岗位」。
3. 预期：Agent 先运行 `<安装目录>\bin\paq.cmd personal search ...` 发现 ID，再按 ID 取详情；不需要你重复提供档案内容。
4. 升级后同样新开会话复验；wrapper 里的 `Version: 0.2.0` 可确认技能指向新安装。

### 覆盖说明

- 用户级只覆盖**会读** `%USERPROFILE%\.agents\skills\<名称>\SKILL.md` 的运行时；Codex CLI 是这类里的例子，不代表所有版本、所有 Agent 都读。
- Codex 还会读**项目内** `.agents\skills`；把 `-SkillRoot` 指到项目内即可只影响该项目，不需要写用户根。
- 不读该目录的 Agent 不会自动发现技能；请把安装器打印的绝对路径写进**项目自己的** `AGENTS.md`，由你或该 Agent 决定。
- 这不是“装了对所有 Agent 生效”，也不修改 `~/.codex/AGENTS.md`、你已有的技能或全局权限。
- 技能名被占用时安装器拒绝覆盖；换 `-SkillName` 或纯程序安装。
- 卸载只删本工具生成且未修改的 wrapper；自定义根里的其他内容不动。

## 自检与排错

没有单独的 `doctor` 命令；下面几条就是完整自检：

```powershell
python --version                                  # 3.12+（已验证 3.12.5）
git --version                                     # 安装器需要
cd $archive
python -m personal_archive --version              # 0.2.0
python -m personal_archive --help                 # 列出 init/candidate/review/query 等
& "$archive\bin\paq.cmd" --help                   # 只列出三类只读查询
Test-Path "$archive\data\store.json"              # False = 未初始化
```

| 实际现象 | 检查 | 处理 |
|---|---|---|
| `Python 3.12+ required` | `python --version` / `py -3 --version` | 装 Python 3.12，确保 `python` 或 `py -3` 指向它，再重跑 |
| `Python 3.12 not found` | `Get-Command python`、`Get-Command py` | 安装 Python 3.12 并勾选加入 PATH |
| `Git not found` / `cannot run` | `git --version` | 装/修 Git，再重跑 |
| `Refusing non-empty directory without this tool's marker` | 安装器打印的目录 | 换空目录或已有本工具标记的目录；不要删未知目录绕过 |
| `No owned install marker at ...` | 是否本工具装的 | 只卸载本工具；确认后手动处理，或换 `-InstallDir` |
| `Refusing existing non-owned skill dir` | 技能目录内容 | 换 `-SkillName` 或纯程序安装；不要覆盖别人的技能 |
| `数据目录不存在: ...`（`paq.cmd`） | `Test-Path "$archive\data\store.json"` | 先 `init --home $data`；不要把 `--home` 传给 `paq.cmd` |
| `--version` 不是 0.2.0 | 源码是否旧克隆 | 重新克隆 `main`，用新源码的 `install.ps1` 再装 |
| 新会话没发现技能 | 运行时是否读 `%USERPROFILE%\.agents\skills` | 新开会话复验；不读就用项目 `AGENTS.md` 接入 |
| 升级后仍提示旧版本 | `python -m personal_archive --version` | 确认 `-InstallDir` 是同一个实际目录；再看源码版本 |

安装器没有 `doctor`、`-Initialize`、`-Force` 这类开关；遇到表里没有的错误，把完整输出和实际路径发出来再排查。

## 版本与发布

- 版本号唯一来源：`personal_archive/__init__.py` 的 `__version__`（当前 `0.2.0`）。
- 没有 Git tag/Release；发布文档以 `main` + `__version__` 标识。固定点用实际克隆的提交（`git rev-parse HEAD`），不要虚构 tag/hash。
- 安装器复制后在安装目录实际运行 `--version` 自检，所以“显示 0.2.0”是安装结果的证据，不是文档里的宣称。
- 旧版安装（如 0.1.0）没有 `--version` 参数；升级到 0.2.0 后才有。不要把旧版输出当成新版。

## 隐私

- 数据只保存在本机安装目录的 `data/`；工具不主动上传、不联网、不起服务。
- 你让云端 Agent 查询时，Agent 可能把命中的检索片段发送给模型服务；是否发送由你和该 Agent 的配置决定。
- 不要把真实资料、真实路径、账号凭据提交到 Git 或写进示例。

## 许可

MIT License，Copyright (c) 2026 becarolla。见根目录 `LICENSE`。
