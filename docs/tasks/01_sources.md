# 任务 1：来源发现与数据接入（负责人 A）

目标：给定地点/国家，产出可获取、可追踪、明确覆盖缺口的来源快照。

主要文件：`research/sources.py`、`research/store.py`、`location/catalog.py`、`config/research/`。当前已有公共 HTTP 下载、HTML/PDF 文字索引、文件哈希、访问失败/OCR/限制提示和显式来源目录。下一阶段重点是来源发现与专门连接器。

- 接入 AidData 数据与 methodology，并把原始来源 URL 作为待获取指针；保留 Mining_Site_ID 与 Loan_Event_ID。
- CGSP tracker/company map 用于发现和交叉核对，记录与 AidData 覆盖差异。
- 接入 CMOC 年报/ESG/中报及 HKEX 原始公告；从目录定位正式文件，记录发布日期和抓取时间。
- TFM 案例接入 ITIE-RDC、CTCPM、ResourceContracts；403、扫描件、动态网页都产出明确任务。
- Maus v2/影像作为可行时的空间辅助；Landry 两项研究先做访问与数据可得性审计。不能把下载目录页说成已完成空间分析或文献复核。
- 为新国家/矿区编写独立 catalogue。新增全网搜索服务时通过独立 provider 接口接入，密钥仅用环境变量，搜索摘要只作发现线索。

交付接口：`prepare_documents(...) -> list[SourceSnapshot]`，沿用 LOCATION_FRAMEWORK 中字段。无正文的动态页面不能报告“已提取完整内容”。URL 更新与失效不能抹除旧快照和失败记录。

验收：一个 HTML、一个可读 PDF、一个访问失败、一个 OCR 需求；断网缓存可复用；内容改变产生新哈希；重复 source_id 拒绝；所有记录 `source_verified=false`。TFM 的每类 required source 都有访问状态或缺口，不要求自动绕过登录/付费墙。

交接给 B：源快照、原文定位与访问限制。交接给 C：来源覆盖和异常字段，不直接编辑展示页面。
