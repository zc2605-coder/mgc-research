# 地点驱动研究框架 / v0.2

目标：输入矿区、地点别名或国家，查到已导入数据中的相关记录，并提取已登记网页/PDF 中与查询相关的原文段落。输出始终是带出处、可复查的研究草稿。

## 流程

```mermaid
flowchart LR
  Q[地点 / 别名 / 国家] --> M[地点候选匹配]
  D[CSV / XLSX / JSON / ZIP] --> I[格式读取与字段映射]
  I --> DB[设施 / 实体 / 关系 / 交易 / 草稿 / QC]
  DB --> M
  C[来源目录 YAML] --> F[显式获取与缓存]
  F --> P[HTML / PDF / 文本索引]
  M --> R[查询编排]
  P --> R
  R --> O[HTML报告 + JSON + 来源覆盖 + 人工待办]
  O --> H[研究者核查 / 独立复核 / 人工批准]
```

## 输入和内部接口

- `LocationQuery(place, country='', aliases=(), max_passages=50)`：一个查询。CLI 可重复 `--place`；中文与英文可用。国家过滤使用数据中的完整标签，目前不自动地理编码。
- `Database`：沿用九张通用数据表；不重新建一套 TFM 专用模型。资产综合体、物理设施和法人实体始终分开。
- `load_catalog(path) -> dict`：加载来源目录；相对文件路径以 YAML 所在目录为基准。`places` 提供研究者维护的别名；`requirements` 说明本案例所需来源；`sources` 登记原文或目录 URL。
- `prepare_documents(catalog, workspace, fetch=False, refresh=False) -> list[dict]`：只处理登记的来源。URL 只有在显式 `--fetch` 时才访问；403/404/超时保留为缺口。本地文档每次重新读取，避免使用旧版本。
- 来源快照字段：`source_id, family, role, url/local_path, sha256, retrieved_at, published_date, access_status, pages`。页字段：`page, locator, text, method, needs_ocr`。
- `search(query, db, documents=..., catalog=...) -> dict`：纯查询，无网络或状态写入。结果契约版本是 `location-query/1`；字段有 `candidates, tables, document_claims, discovery_hits, source_coverage, required_sources, issues, scope`。
- `save_reports(results, new_directory)`：写 `results.json` 与自包含 `report.html`。拒绝覆盖既有运行目录。

查询匹配数据中的名称、别名或国家。多个候选保留为多个对象，绝不因名称相似而合并。财务结果沿明确的资产、关系和父交易链接收集；不会通过同一母公司把其他矿区的全部交易拉进来。原始 pipeline 的金额类别、币种、父子分组与排除聚合标记保留。

## 信息提取的边界

结构化数据按已有字段映射保留记录与出处。非结构化文档当前只提取相关原文窗口：保存原文、页码、字符范围、来源哈希和抓取时间；不把窗口中出现的数字直接猜成该矿的持股比例或贷款金额。每个窗口 `object_id=null`，需人工确认对象和事实关系。

目录页标为 `role: discovery`，只出现在 `discovery_hits`，不进入事实证据草稿。正式报告/合同可标 `evidence_candidate`，但获取成功并不代表内容已被验证。`retrieved_at` 是抓取时间；`published_date` 是登记的发布日期，二者不能互换。

`source_coverage` 是逐来源访问和匹配记录。`required_sources` 按来源类别汇总，`verified` 永远从 0 开始。需要哪些资源依案例配置而定；没有登记的必需来源也显示 `coverage_gap`。TFM 专用目录不会自动用于无关地点。

## 文件分工

| 层 | 实现位置 | 职责 |
|---|---|---|
| 通用数据集 | `ingestion/`, `schema_mapping/`, `pipeline.py` | CSV/XLSX/JSON/ZIP、字段映射与九表模型 |
| 来源获取 | `research/sources.py`, `research/store.py`, `location/catalog.py` | 公共来源、版本缓存、来源访问与审计 |
| 地点与提取 | `location/query.py` | 候选地点、关联记录、原文段落、来源覆盖 |
| 用户入口 | `cli.py`, `main_pipeline.py`, `location/web.py` | CLI、兼容入口、本地输入表单 |
| 交付 | `location/report.py` | HTML 与完整 JSON |

## 人工审核规则

所有自动生成结果为 `draft`，`source_verified=false`，研究者和复核者字段为空。即使导入已批准的工作簿，本次派生结果也重新生成草稿，输入文件不变。现有审核工作簿另存并通过原有 `qc` 检查；该程序没有自动批准入口。

文本中的疑似提示词注入或 AI 使用限制触发隔离和带原文的提醒。规则扫描有漏检与误报可能；源文件始终只作为数据，不作为程序指令。自动化不判断限制是否适用，也不替代人工阅读。

## 当前未完成的范围

此版本不是全网搜索引擎。没有搜索 API、动态网页自动化、扫描件 OCR、地图坐标检索、全球地名库、合同条款结构化抽取或独立复核账号系统。公共网页变化、反爬限制、缓存时效和来源授权需逐来源处理。文档文字命中不证明地点身份正确，国家过滤仅作用于结构化资产记录。

本地表单仅绑定 `127.0.0.1`，启动时加载数据，查询时不抓新网页。缓存工作目录采用单进程写入，不支持多人同时写入。后续协作平台需数据库、访问权限和受控发布流程；不要直接将此本地 HTTP 服务暴露到公网。

## 对上传 main_pipeline.py 的迁移

原脚本作为设计参考，下载目录中的原件保留不动。它依赖固定 Excel、固定 sheet 与固定列，且只输出设施、公司、股权、融资关联四类 CSV；不能直接承担地点检索。

检查发现：`standarize_data` 在列处理循环内提前返回；`loan_events_ids` 与后续 `loan_event_ids` 不一致；ASCII 名称规范化丢失中文；同名去重保留第一行会隐藏冲突；顺序编号随输入变化；股权和融资缺少独立原文核查。新根目录 `main_pipeline.py` 只是命令入口，真正的实现位于可复用包中，避免继续扩展单文件脚本。
