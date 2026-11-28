# personal-memory-archive（本地安装副本）

这是本机用户目录里的个人档案库副本。只在本机读写，不联网。

- 查询前先读 `.agents/skills/personal-archive/SKILL.md`。
- 只读入口：`bin\paq.cmd`（当前目录）或安装器打印的绝对路径；只放行
  `personal search`、`personal show`、`query --view resume|portfolio`。
- 管理命令在安装目录执行：`cd <安装目录>` 后
  `python -m personal_archive --home "<安装目录>\data" ...`；版本核对用
  `python -m personal_archive --version`。
- 数据在 `data\`，默认已被 `.gitignore` 忽略；只取被问的最小相关条目，不整库导出，
  不把档案内容提交到 Git 或发给无关服务。
- 新增/更正先走管理 CLI 的 candidate + review；用户明确更正才写入，不直接改
  `data\`，不覆盖用户已有指令。
- 如果从其他项目目录启动，请由用户/该项目的 `AGENTS.md` 指向本目录的只读入口和技能；
  不要修改其他项目的全局配置。
- 模拟/测试必须用明确的模拟 `PERSONAL_ARCHIVE_HOME`，不得指向 `data\`。
