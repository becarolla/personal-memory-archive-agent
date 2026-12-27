# 用 OpenKnowledge 工作

项目的日常说明、决策复盘、跨项目链接、查找和文档时间线使用本机私有 OpenKnowledge。非项目的本人资料沿用主技能的定向档案查询。安装根可从原有固定只读入口所在的 bin 目录定位；同目录有 pawiki.cmd。

首次查看旧项目时先通过原有的只读检索定位项目编号，然后直接运行 `pawiki.cmd open --id <项目ID>`。它会按编号补齐该项目页面并返回原生浏览地址；不需用户另做迁移。文档接入前的正式版本仍可从档案 history 定向取回；Wiki 原生时间线从第一次投影开始。

- 阅读：`pawiki.cmd open` 返回原生编辑器本机地址。使用 `pawiki.cmd tool search|exec|links|history --file <参数JSON>` 访问原生工具（Windows 标准输入可用 `--file -`）。例如 `{"kind":"backlinks","document":"projects/prj-example/project"}` 查询某项目的反向链接。全文搜索会同时返回历史、未审和现行材料，须核对每页的用途和有效性。
- 写作：用 OpenKnowledge 原生编辑器或 `tool write / edit` 在 `notes/` 写项目文档与复盘依据。正文用 `[[projects/<项目ID>/project]]` 连接相关项目，说明关系。提交节点时可用 `wiki://notes/<页名>` 引用文档。需要审批保护的依赖要在节点中登记，正文链接只用于导航。
- 节点：真实发生且有证据时，走主技能的节点脚本。正式事实修正用新的稳定节点键、`type: 事实更正`、`supersedes: <原键>`。新事实记入后，原节点和仅依赖它的旧依据保留为历史。旧候选依据版本变化时会显示 `basis_changed`；有足够交接材料时，Codex 带上按当前事实重写的 `draft` 同时提交新候选，旧待审稿转为 `superseded`。
- 生效：项目事实、待审经历和已批准的个人贡献各有用途。阅读 `doc_kind / effective / invalid_reason / review_status / based_on`；`pending_review` 可供审核，`superseded` 可供追溯，`rejected` 留存决定。对外表述继续按正式 portfolio 视图核验。
- 对账：用 `pawiki.cmd pending` 查看待补项目，`pawiki.cmd sync --pending` 重新同步，或 `sync --id <项目ID>` 修复单一项目。正式回执以档案程序为准。托管页的手工修改会在同步时留在 `notes/revisions/`，需本人审核的变化通过修订候选生效。Wiki 自由笔记由用户和 Agent 原生编辑。
- 模拟库须设置明确绝对路径的 PERSONAL_ARCHIVE_HOME，并用同一路径调用管理 CLI 的 --home；Wiki 配置与模拟库分别绑定。切勿把实验连接到真实知识库。

## 换会话时核对有效性

先读项目页，再用正式 `review show` 核对目标候选的 `status`、`effective`、`invalid_reason` 和 `current_version`。审核状态记录本人当时的决定，有效性说明今天能否引用。项目页和正式回执冲突时以正式回执为准，并补同步。自由笔记只作背景或证据。

普通进展可以和已批准的阶段总结并存。若正式更正取代了批准时仍有效的节点，原审批留在历史，当前摘要撤下。内部查询返回 `historical_closeout` 时，用现行节点重新整理，核对受影响的个人贡献，再请本人审新版。不要沿用旧批准或把本次更正自动扩展到公开授权。

`pending` 也检查托管页面是否被手改或丢失。打开或同步项目时若回执含 `suggestions`，向本人提供修订页链接，核对差异后再送审。自由笔记可以继续直接编辑。

## 跨项目引用和指标

只在有记录或审核授权时写入。模拟时先核对指定绝对路径、独立 Wiki 与运行目录，环境变量和管理命令的 `--home` 必须相同。以下字段均为示例。

1. 先读上游的有效节点和原件。可追溯到具体规则时，在使用它的节点上添加 `"related_projects":[{"id":"prj-api","reason":"验收依赖受理窗口","basis":["window-v2"]}]`。每个会改变结论的节点都要列出。普通背景用 `{"id":"prj-api","mode":"background","reason":"需求来自该项目"}`。不从自由文本猜测依赖。未标注方式的旧输入仅在上游只有一条可用事实时自动绑定；既有历史链接按登记当时的审计顺序复原，无法唯一复原则先复核。
2. 发现 `dependency_issues` 时核对变动的上游项目和节点。只改摘要不够。给受影响的下游节点写一条有新键和新证据的事实更正，`supersedes` 指向下游旧键，`basis` 指向仍有效的新依据。重写 `draft` 再送审，给本人看新编号。旧决定保留。链接到另一个项目的页面不会自动获得对外授权。
3. 指标通过 `project metric --file <文件>` 生成独立待审候选，再经 `review show` 与本人明确批准后 `review approve` 生效。不要将未审核的目标、预估值填进实测或默认摘要。使用内部视图的 `measurements` 查实测，`targets` 查目标。精确查询用 `project metric-show --id <项目> --name <名称> --period <统计期> --unit <单位>`，仅在查目标时加 `--kind target`。没有对应统计期就明确未知。
4. 原件确实暂不可查时，按授权执行 `project source-access --id <项目> --source-id <来源> --status unavailable`，恢复后改为 `available`。这只记录观察，不会自动访问路径或网址，也不会替代审批。已经审核的同口径实测继续按原范围使用，注明访问状态。不把它说成刚刚复验的结果。正式更正、撤销和当场重新测量是不同操作。

指标候选（虚构）：

```json
{"entry_id":"prj-api","base_version":2,"candidate_id":"cand-sample-actual","key":"latency-w1","metric":{"kind":"actual","name":"平均处理耗时","period":"试点第1周","value":"4","unit":"分钟"},"source":{"source_id":"src-w1-sample","type":"demo","locator":"demo://test/w1"}}
```

目标使用 `kind=target` 和独立的节点键、候选编号、来源。更正使用新编号、新键、当前版本和 `supersedes`，保持性质、指标、统计期、单位一致。正式撤销时省去 `metric`，填 `"revoke":true` 和 `supersedes`。更正与撤销都待本人审批，不能用普通事实节点绕过。
