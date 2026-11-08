"""Escaped, self-contained HTML and lossless JSON reports."""
from __future__ import annotations

from html import escape
from pathlib import Path
from urllib.parse import urlparse

from ..errors import PipelineError
from ..models import dumps
from ..research.store import atomic_json

STYLE = """
body{font:16px/1.6 system-ui,sans-serif;background:#f3f5f4;color:#19352e;margin:0}
main{max-width:1120px;margin:auto;padding:36px 24px}h1{font-size:34px;line-height:1.2}
h2{font-size:22px;margin-top:32px}p{max-width:85ch}a{color:#006b57}
.label{font-size:12px;letter-spacing:.12em;color:#53756b;text-transform:uppercase}
.banner{border-left:4px solid #bc8100;background:#fff4d9;padding:12px 18px;border-radius:4px}
.card{background:white;border:1px solid #d9e2de;border-radius:10px;padding:20px;margin:14px 0}
table{border-collapse:collapse;width:100%;font-size:14px}td,th{border-bottom:1px solid #dce4df;padding:10px;text-align:left;vertical-align:top;overflow-wrap:anywhere}
.scroll{overflow:auto}blockquote{white-space:pre-wrap;margin:12px 0;padding-left:16px;border-left:3px solid #9fbbb0}
code{font-size:13px;overflow-wrap:anywhere}input{padding:12px;border:1px solid #9eb3ab;border-radius:5px;font:inherit;max-width:90%}
button{background:#155d49;color:white;border:0;border-radius:5px;padding:13px 20px;cursor:pointer;font:inherit}
form{display:flex;gap:12px;flex-wrap:wrap;align-items:end}label{display:flex;flex-direction:column;gap:5px}
small{color:#527166}summary{cursor:pointer}footer{margin-top:36px;color:#527166}
@media(max-width:600px){main{padding:22px 14px}h1{font-size:27px}}
"""


def e(value) -> str:
    return escape(dumps(value) if isinstance(value, (dict, list)) else str(value if value is not None else "—"))


def table(rows: list[dict], fields: list[tuple[str, str]]) -> str:
    if not rows:
        return "<p><small>本次检索没有结果；不代表该信息不存在。</small></p>"
    heads = "".join(f"<th>{e(label)}</th>" for _, label in fields)
    body = "".join("<tr>" + "".join(f"<td>{e(row.get(key))}</td>" for key, _ in fields) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{heads}</tr></thead><tbody>{body}</tbody></table></div>'


def source_link(url: str | None) -> str:
    if url and urlparse(url).scheme in {"https", "http"} and not urlparse(url).username:
        return f'<a href="{escape(url, quote=True)}" rel="noopener noreferrer" target="_blank">打开原始来源</a>'
    return "本地文件 / 未提供网页地址"


def render(results: list[dict] = (), *, interactive: bool = False, error: str = "") -> str:
    chunks = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
              f'<title>MGC · 地点研究</title><style>{STYLE}</style><main>',
              '<div class="label">Mapping Global China · Research Workspace</div><h1>从地点开始，找到研究线索。</h1>',
              '<p>查询已导入的数据和已登记的来源，保留设施、公司、关系、交易及原文出处。</p>',
              '<p class="banner">所有结果均为 draft。地点匹配、来源核查、冲突处理和最终批准需要研究者与独立复核者完成。</p>']
    if interactive:
        current = results[0]["query"] if results else {}
        chunks.append(f'<div class="card"><form method="get" action="/"><label>地点、矿区或国家<input name="place" required maxlength="200" value="{e(current.get("place", ""))}" placeholder="例如 TFM / Brazil / 示例铜矿"></label><label>国家过滤（可选，使用数据中的名称）<input name="country" maxlength="200" value="{e(current.get("country", ""))}"></label><button type="submit">查找信息</button><button name="format" value="json" type="submit">下载 JSON</button></form><small>当前仅查询启动时载入的数据与来源快照；添加新数据后请重启。</small></div>')
    if error:
        chunks.append(f'<p class="banner">{e(error)}</p>')
    for result in results:
        data = result["tables"]
        chunks.append(f'<h2>查询：{e(result["query"]["place"])}</h2><p>{len(result["candidates"])} 个地点候选 · {len(data["Evidence_Claim_Checks"])} 条结构化草稿 · {len(result["document_claims"])} 段候选原文</p>')
        if any(i["issue_type"] == "ambiguous_place" for i in result["issues"]):
            chunks.append('<p class="banner">发现多个候选或不同层级的记录。它们尚未确认是否属于同一资产；候选数不能视为矿山数量。</p>')
        chunks.append(table(result["candidates"], [("name", "地点候选"), ("country", "国家"), ("object_type", "类型"), ("match_reason", "匹配原因")]))
        chunks.append('<h2>设施信息</h2>' + table(data["Complexes_Facilities"], [("canonical_name", "名称"), ("mineral", "矿产"), ("latitude", "纬度"), ("longitude", "经度"), ("review_state", "状态")]))
        chunks.append('<h2>公司、关系与交易</h2>' + table(data["Entities"], [("object_id", "实体 ID"), ("canonical_name", "公司名称"), ("jurisdiction", "司法管辖区")]))
        for label, name, fields in [
            ("关系", "Relationships", [("subject_id", "主体"), ("relationship_type", "关系"), ("object_id", "客体"), ("value", "值"), ("effective_date", "日期")]),
            ("交易", "Transactions_Crosswalk", [("transaction_id", "交易 ID"), ("amount_type", "金额类型"), ("amount", "金额"), ("currency", "币种"), ("parent_id", "父交易"), ("aggregation_status", "聚合状态")]),
            ("结构化草稿及出处", "Evidence_Claim_Checks", [("object_id", "对象"), ("field", "字段"), ("value", "来源记录值"), ("source_file", "文件"), ("source_sheet", "Sheet"), ("source_row", "行号"), ("source_url", "来源 URL")]),
            ("数据 QC", "QC_Report", [("code", "检查项"), ("severity", "级别"), ("message", "说明")]),
        ]:
            chunks.append(f'<details class="card"><summary>{label}（{len(data[name])}）</summary>{table(data[name], fields)}</details>')
        for heading, name in [("候选原文（尚未绑定为事实）", "document_claims"), ("发现线索（目录页，不作为事实证据）", "discovery_hits")]:
            chunks.append(f'<h2>{heading}</h2>')
            for claim in result[name]:
                chunks.append(f'<article class="card"><strong>{e(claim.get("source_title") or claim["source_id"])}</strong> · {e(claim["page_section"])}<blockquote>{e(claim["value"])}</blockquote><small>{source_link(claim.get("source_url"))} · 抓取时间 {e(claim.get("retrieved_at"))} · draft</small></article>')
        chunks.append('<h2>必需来源覆盖</h2>' + table(result["required_sources"], [("family", "来源类别"), ("registered", "已登记"), ("retrieved", "已获取"), ("matched_passages", "命中段落"), ("verified", "已核实"), ("status", "状态")]))
        chunks.append('<details class="card"><summary>逐项来源访问记录</summary>' + table(result["source_coverage"], [("source_id", "来源"), ("access_status", "访问状态"), ("matched_passages", "命中数"), ("error", "错误")]) + '</details>')
        chunks.append('<h2>需要人工处理</h2>' + table(result["issues"], [("issue_type", "类型"), ("question", "下一步"), ("source_id", "来源"), ("alerts", "原文提示")]))
        chunks.append(f'<p><small>{e(result["scope"]["limitations"])}</small></p>')
    chunks.append('<footer>MGC Research · 简单框架 v0.2 · 可追溯草稿，不自动批准</footer></main></html>')
    return "".join(chunks)


def save_reports(results: list[dict], output: Path) -> dict[str, str]:
    # Fail before any write. Researcher-edited runs must never be overwritten.
    if output.exists():
        raise PipelineError(f"Output directory exists: {output}; choose a new run directory")
    output.mkdir(parents=True)
    atomic_json(output / "results.json", {"schema_version": "location-search/1", "results": results})
    (output / "report.html").write_text(render(results), encoding="utf-8")
    return {"html": str((output / "report.html").resolve()), "json": str((output / "results.json").resolve())}
