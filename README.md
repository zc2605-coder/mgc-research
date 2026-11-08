# MGC Research

Mapping Global China 关键矿产研究程序：从**输入地点 → 找到相关数据与原文 → 输出带出处的研究草稿**开始，逐步扩展为可复用的研究工具。Python 包保留名称 `mgc-pipeline`，GitHub 仓库采用更广泛的 `mgc-research`。

**自动化只能创建 draft。来源核查、歧义匹配、冲突裁定、peer review 和最终批准必须由人完成。**

## 现在可以做什么

- 读取 CSV / XLSX / JSON / ZIP，统一设施、实体、关系、交易、草稿证据、任务与 QC。
- 输入矿区名称、中文/英文别名或国家，返回相关资产候选与关联记录。
- 获取显式登记的公共网页/PDF，或读取本地文档；检索原文并保留 URL、页码、哈希与抓取时间。
- 输出 HTML 研究报告、完整 JSON、必需来源覆盖情况和人工待办。
- 使用简单的本地输入页面，或通过 CLI 批量查询。

这是**可运行的基础框架**。目前查询范围是你提供的数据和来源目录；尚未实现任意地点的全网自动搜索、OCR、完整合同语义提取或自动事实核实。

## 安装与演示

需要 Python 3.11+。无需模型 API key。以下演示数据全部为虚构，不是研究成果。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[research,test]'

# 输入页面：启动后打开 http://127.0.0.1:8765
mgc-research serve --input examples/demo/facilities.csv \
  --catalog examples/demo/sources.yaml --workspace research/demo
```

在页面输入 **示例铜矿**、**Example Nickel Mine** 或 **Demo Republic**。点击“下载 JSON”可保存当前查询。服务器启动后使用固定数据快照；修改输入后重新启动。用 Ctrl+C 停止。

也可以直接生成文件：

```bash
mgc-research search --place '示例铜矿' --place 'Example Nickel Mine' \
  --input examples/demo/facilities.csv \
  --catalog examples/demo/sources.yaml --workspace research/demo \
  --output outputs/demo-001
```

打开 `outputs/demo-001/report.html` 看报告；`results.json` 保留全部结构化字段与出处。重跑时换一个输出目录，避免覆盖人工改过的结果。

命令别名 `python -m mgc_pipeline`、`mgc-pipeline` 与 `python main_pipeline.py` 也可使用相同参数。根目录脚本仅作入口，主要逻辑在 `src/mgc_pipeline/`。

## 换成自己的数据

```bash
# 先检查表头与字段映射
mgc-research inspect '/path/to/new_data.zip'

# 直接查询原始数据；支持多个输入或数据目录
mgc-research search --place 'Your mine name' \
  --input '/path/to/new_data.zip' '/path/to/tracker.xlsx' \
  --output outputs/my-case-001

# 从已经生成的标准化数据库查询，避免重复导入
mgc-research search --place 'Tenke Fungurume' \
  --database outputs/integration.json --output outputs/tfm-001
```

表头无法识别时，按 `config/datasets/regional.example.yaml` 编写映射，通过 `--config path/to/mapping.yaml` 加载。地点本身的同名歧义不会被自动合并；可用 `--country` 指定数据中的国家标签，或用 `--alias` 补充查询别名。重复 `--place` 支持多个地点。

新增网页/PDF 来源时复制 `config/research/general.example.yaml`，填写 `source_id`、`family`、`url` 或 `local_path`、`role`。本地路径相对 YAML 文件位置解析。目录/搜索页用 `discovery`；原始报告用 `evidence_candidate`，但仍需人工核查。

```bash
mgc-research search --place 'Your mine name' \
  --input '/path/to/data.csv' --catalog config/research/my-case.yaml \
  --workspace research/my-case --fetch --output outputs/my-case-002
```

`--fetch` 才会访问登记的公共 URL；没有它就使用已保存快照，未获取的来源显示缺口。`--fetch --refresh` 可更新远程快照。访问失败、扫描件和无正文页面会产生待办；程序不会绕过登录或付费墙。

## TFM 与文档要求的资源

`config/research/tfm.yaml` 是 TFM 专用的起点目录，列出 AidData、CGSP、CMOC、HKEX、ITIE-RDC、CTCPM、ResourceContracts、Maus 和 Landry。它保留历史访问缺口，**不代表所有来源已完成使用或核实**。详情与下一步见 [来源范围](docs/SOURCE_REQUIREMENTS.md)。

原始 Excel、ZIP、PDF、抓取缓存和研究结果保留在本地，不随代码库发布。需要本地数据的 VS Code TFM 任务可以继续使用，但其他电脑需自行提供文件并调整路径。

## 开发与三人分工

- [架构、数据接口与脚本审阅](docs/LOCATION_FRAMEWORK.md)
- [三人任务总表](docs/TEAM_TASKS.md)：① 来源接入；② 地点匹配与提取；③ 界面、输出和集成
- [原通用数据 pipeline 的详细使用说明](docs/DATA_PIPELINE.md)
- [测试与验证记录](docs/VALIDATION_LOCATION.md)

```bash
pytest
# 可选：仅在本机提供真实数据，CI 不包含原始研究数据
MGC_TEST_INPUTS='["/path/to/tracker.xlsx","/path/to/pilot.xlsx","/path/to/aiddata.zip"]' pytest
```

在 VS Code 的 Terminal → Run Task 中选择 `MGC: Start location search (demo)` 启动输入页面；`MGC: Search a location (existing data)` 询问地点和数据库路径。原有数据处理任务继续保留。

## 研究边界

输入源中已有的 approved/peer_checked 标签不会赋予新结果审核状态。原始文件、缺失值、时间口径、交易父子关系和 source crosswalk 均保留；PDF/网页段落属于待判读的证据候选，不是最终事实。报告会明确显示未访问、失败、范围不符、需要 OCR、被限制提示隔离或尚待人工核查的来源。

本地界面只监听 `127.0.0.1`；缓存工作目录一次由一个进程写入。请勿把这个基础 HTTP 服务直接部署为多人公网系统。数据源许可与本仓库代码分别管理，获取文件不等于获得重新发布全文的授权。
