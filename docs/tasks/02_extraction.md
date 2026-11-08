# 任务 2：地点匹配与事实提取（负责人 B）

目标：将查询与正确的候选资产关联，形成可验证的字段草稿，保留歧义与矛盾。

主要文件：`location/query.py`、`entity_resolution/`、`facility_resolution/`、`evidence/`、`relationships/`、`transactions/`。当前支持 Unicode 名称/别名/国家检索、显式关联记录与原文窗口；尚未实现通用语义事实抽取。

- 定义矿区、设施、城市、国家的输入语义；增加地点层级和别名测试；多个同名结果必须让研究者选择。
- 按来源类型增加字段提取器：矿产、产品、阶段、运营商、直接/间接股权、融资类型和时间。每个值必须能回到具体原文，缺少依据保持空值。
- 公司与设施分开解析；同一母公司旗下的不同矿区不能被同一次地点查询混合。
- 股权保留分母、有效日期与直接/间接性质；融资保留金额类型、币种、父子关系与聚合资格。
- 同字段冲突保留双方出处并产生待办；PDF 中相邻段落的百分比不能直接归属到查询矿区。
- 如接入 LLM，输出只能是 schema 校验后的 draft 候选，记录模型/提示版本；原文核查、身份确认和冲突裁定留给人。

交付接口：`search(LocationQuery, Database, documents, catalog) -> location-query/1`。保持 `tables` 与原九表兼容；新增结构化文档 claim 必须具有 object candidate、field、value、source hash、page/section、日期及提取方法。

验收：中文名称、同名不同国家、别名歧义、两个互相矛盾的数字、未知字段、真实 0 与缺失值、父子融资去重、原文不存在的字段。自动状态一律 draft；没有证据不能输出 approved、peer_checked 或 verified_none。

依赖 A 的快照契约，但可先用 `examples/demo` 和测试 fixtures 开发。向 C 提供稳定结果 schema 和需要展示的人工选择项。
