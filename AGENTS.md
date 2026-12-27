# personal-memory-archive（本地安装副本）

这是用户安装的本地个人档案库。核心档案只在本地读写。可选的 OpenKnowledge 依赖需通过 npm 安装，绑定和预览使用独立本地目录及回环服务。

- 如果用户请求安装或升级，请先读 [INSTALL.md](INSTALL.md)。优先检查已有安装标记、实际路径和自定义技能位置。已有安装原地升级，保留档案、历史、待审内容、Wiki 和授权。新用户按需使用 `-Initialize` 创建空库。注册用户技能和安装 Wiki 依赖均须得到相应授权。

- 查询前先读 `.agents/skills/personal-archive/SKILL.md`。
- 只读入口：`bin\paq.cmd`（当前目录）或安装器打印的绝对路径；只放行
  `personal search`、`personal show`、`query --view resume|portfolio`。
- 管理命令在安装目录执行：`cd <安装目录>` 后
  `python -m personal_archive --home "<安装目录>\data" ...`；版本核对用
  `python -m personal_archive --version`。
- 数据在 `data\`，默认已被 `.gitignore` 忽略；只取被问的最小相关条目，不整库导出，
  不把档案内容提交到 Git 或发给无关服务。
- [项目持续授权和补漏](.agents/skills/personal-archive/references/project-access.md)只针对已绑定的工作区。先按完整路径核对项目身份和授权，撤销即停写。文档变化只提示复核。未经用户同意不登记授权或创建定时任务。
- 仅按用户授权写入。已核实的项目节点可按技能记录，跨项目依据明确绑定。个人贡献、指标及更正按手册提交审核。实测与目标分开。对外使用须核对 portfolio 及用途，不直接改写档案文件。
- 如果从其他项目目录启动，请由用户/该项目的 `AGENTS.md` 指向本目录的只读入口和技能；
  不要修改其他项目的全局配置。
- 模拟/测试必须用明确的模拟 `PERSONAL_ARCHIVE_HOME`，不得指向 `data\`。
