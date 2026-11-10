"""Company background checks via the DeepSeek chat API (OpenAI-compatible).

The model fills a fixed JSON report; the overall score is computed here from
per-dimension scores and fixed weights, so it stays comparable across companies.
"""
import json
import os
import re
import sqlite3
import threading
import urllib.error
import urllib.request

from .database import DATA_DIR, connect, now_iso
from .schemas import ACTIVE_STATUSES

API_KEY_FILE = DATA_DIR / "deepseek_api_key.txt"
BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
TIMEOUT = 180

# (key, label, weight, what the model should judge)
DIMENSIONS = [
    ("salary", "薪资待遇", 25, "年薪/月薪/奖金水平，与同行业同职位市场价相比；若提供了本 Offer 年收，一并比较"),
    ("wlb", "工作生活平衡", 20, "月平均加班时长、有休取得率、远程/弹性制度"),
    ("stability", "经营稳定性", 20, "规模、营收与利润趋势、融资/上市情况、离职率与平均勤续年数"),
    ("growth", "前景与个人成长", 15, "业务增长性、行业地位、技术栈与培训晋升机会"),
    ("culture", "口碑与企业文化", 10, "OpenWork、転職会議、Glassdoor 等员工评价的总体倾向，是否有劳务纠纷/黑企业传闻"),
    ("foreigner", "外国人友好度", 10, "外籍员工比例、英语/中文环境、签证支持"),
]
DIMENSION_LABELS = {k: label for k, label, _, _ in DIMENSIONS}
WEIGHTS = {k: w for k, _, w, _ in DIMENSIONS}

EMPLOYMENT_FIELDS = [
    ("avg_annual_salary", "平均年收（全公司）"),
    ("position_salary", "该职位年收参考"),
    ("monthly_salary", "月薪 / 初任给"),
    ("bonus", "奖金（赏与）"),
    ("overtime", "月平均加班时长"),
    ("paid_leave", "有休取得率 / 天数"),
    ("turnover", "离职率 / 平均勤续年数"),
    ("avg_age", "平均年龄"),
    ("remote", "远程 / 弹性制度"),
    ("benefits", "福利（住宅补贴、退职金等）"),
]
BASIC_FIELDS = [
    ("founded", "成立"),
    ("headquarters", "总部"),
    ("employees", "员工数"),
    ("capital", "资本金"),
    ("listing", "上市情况"),
    ("industry", "行业"),
    ("website", "官网"),
]

SYSTEM_PROMPT = """你是一名熟悉日本就职/转职市场的企业调查分析师，帮助求职者对发来 Offer 的公司做背景调查。
要求：
- 只陈述你有把握的事实；不确定就写「未知」，绝对不要编造数字、新闻或评价。
- 数字尽量带单位、年份与出处，例如「约 620 万日元（2024 年有价证券报告书）」「月均 20 小时（OpenWork 口碑）」。
- 如果公司名有多家同名公司，结合职位、地点等信息判断，并在 summary 里说明你判断的是哪一家。
- 评分为 0-10 的整数，依据不足时给 5 并在理由中说明；理由一句话，具体。
- 全部用简体中文回答，只输出一个 JSON 对象，不要输出其它内容。"""


def _schema_text() -> str:
    emp = ", ".join(f'"{k}": "{label}"' for k, label in EMPLOYMENT_FIELDS)
    basics = ", ".join(f'"{k}": "{label}"' for k, label in BASIC_FIELDS)
    dims = "\n".join(f'  - {k}（{label}）：{hint}' for k, label, _, hint in DIMENSIONS)
    scores = ", ".join(f'"{k}": {{"score": 0, "reason": ""}}' for k, *_ in DIMENSIONS)
    return f"""输出 JSON 结构（键名保持英文，值为字符串说明里的内容）：
{{
  "official_name": "正式公司名（日文）",
  "summary": "三四句话的总体结论",
  "basics": {{{basics}}},
  "employment": {{{emp}}},
  "business": "主营业务、主要产品/客户",
  "financials": "营收、利润、融资情况及趋势",
  "reputation": "员工口碑倾向与主要正负评价",
  "scores": {{{scores}}},
  "positives": ["优点"],
  "risks": ["风险点 / 需要警惕的地方"],
  "questions_to_ask": ["面谈或面试时建议向公司确认的问题"],
  "verify_at": ["建议去核实的信息来源，如 OpenWork、有价证券报告书、厚生劳动省 しょくばらぼ"],
  "confidence": "high / medium / low —— 你对这家公司信息掌握的可信度"
}}
评分维度：
{dims}"""


def api_key() -> str | None:
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not key and API_KEY_FILE.exists():
        key = API_KEY_FILE.read_text(encoding="utf-8").strip()
    return key or None


class ResearchError(Exception):
    pass


def _offer_context(offer: dict) -> str:
    lines = [f"公司名：{offer['company']}"]
    for key, label in [("position", "职位"), ("location", "地点"), ("work_style", "工作方式"),
                       ("source", "Offer 来源"), ("source_url", "Offer 链接"), ("tags", "标签")]:
        if offer.get(key):
            lines.append(f"{label}：{offer[key]}")
    lo, hi = offer.get("salary_min"), offer.get("salary_max")
    if lo is not None or hi is not None:
        lines.append(f"本 Offer 提示年收：{lo if lo is not None else '?'}〜{hi if hi is not None else '?'} 万日元")
    if offer.get("notes"):
        lines.append(f"求职者备注：{offer['notes'][:800]}")
    return "\n".join(lines)


def _parse_json(text: str) -> dict:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start:end + 1])
        raise


def call_deepseek(offer: dict) -> dict:
    key = api_key()
    if not key:
        raise ResearchError(f"未配置 DeepSeek API Key：设置环境变量 DEEPSEEK_API_KEY，或写入 {API_KEY_FILE}")
    body = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"{_offer_context(offer)}\n\n{_schema_text()}"},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.3,
    }
    req = urllib.request.Request(
        f"{BASE_URL}/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
            data = json.load(res)
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        raise ResearchError(f"DeepSeek 返回 {e.code}：{detail}") from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise ResearchError(f"无法连接 DeepSeek：{getattr(e, 'reason', e)}") from e
    try:
        return _parse_json(data["choices"][0]["message"]["content"])
    except (KeyError, IndexError, json.JSONDecodeError) as e:
        raise ResearchError("DeepSeek 返回的内容不是有效的 JSON，请重试") from e


def score_report(report: dict) -> dict:
    """Clamp the per-dimension scores and add the weighted 0-100 total and a grade."""
    raw = report.get("scores") if isinstance(report.get("scores"), dict) else {}
    scores = {}
    for key, *_ in DIMENSIONS:
        item = raw.get(key)
        if isinstance(item, (int, float)):
            item = {"score": item}
        if not isinstance(item, dict):
            continue
        try:
            value = max(0, min(10, round(float(item.get("score")))))
        except (TypeError, ValueError):
            continue
        scores[key] = {"score": value, "reason": str(item.get("reason") or "")}
    report["scores"] = scores
    weight_sum = sum(WEIGHTS[k] for k in scores)
    total = round(sum(s["score"] * WEIGHTS[k] for k, s in scores.items()) * 10 / weight_sum) if weight_sum else None
    report["total"] = total
    report["grade"] = None if total is None else "A" if total >= 80 else "B" if total >= 65 else "C" if total >= 50 else "D"
    return report


def save_report(db: sqlite3.Connection, offer: dict, report: dict) -> dict:
    created = now_iso()
    db.execute(
        """INSERT INTO company_reports (company, offer_id, score, report, model, created_at) VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(company) DO UPDATE SET offer_id = excluded.offer_id, score = excluded.score,
               report = excluded.report, model = excluded.model, created_at = excluded.created_at""",
        (offer["company"], offer["id"], report["total"], json.dumps(report, ensure_ascii=False), MODEL, created),
    )
    db.commit()
    return {"company": offer["company"], "model": MODEL, "created_at": created, **report}


def load_report(db: sqlite3.Connection, company: str) -> dict | None:
    row = db.execute("SELECT * FROM company_reports WHERE company = ?", (company,)).fetchone()
    if row is None:
        return None
    return {"company": row["company"], "model": row["model"], "created_at": row["created_at"], **json.loads(row["report"])}


def research_offer(db: sqlite3.Connection, offer: dict) -> dict:
    return save_report(db, offer, score_report(call_deepseek(offer)))


def meta() -> dict:
    return {
        "configured": api_key() is not None,
        "model": MODEL,
        "dimensions": [{"key": k, "label": label, "weight": w} for k, label, w, _ in DIMENSIONS],
        "employment_fields": [{"key": k, "label": label} for k, label in EMPLOYMENT_FIELDS],
        "basic_fields": [{"key": k, "label": label} for k, label in BASIC_FIELDS],
    }


class BatchResearch:
    """Background job: research every active offer's company that has no report yet."""

    def __init__(self):
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._state = {"running": False, "total": 0, "done": 0, "current": "", "errors": [], "finished_at": None}

    def snapshot(self) -> dict:
        with self._lock:
            return {**self._state, "errors": list(self._state["errors"])}

    def _update(self, **kw):
        with self._lock:
            self._state.update(kw)

    def start(self, refresh: bool = False) -> bool:
        with self._lock:
            if self._state["running"]:
                return False
            self._state = {"running": True, "total": 0, "done": 0, "current": "", "errors": [], "finished_at": None}
        self._cancel.clear()
        threading.Thread(target=self._run, args=(refresh,), daemon=True).start()
        return True

    def cancel(self):
        self._cancel.set()

    def _run(self, refresh: bool):
        db = connect()
        try:
            marks = ",".join("?" * len(ACTIVE_STATUSES))
            rows = db.execute(f"SELECT * FROM offers WHERE status IN ({marks}) ORDER BY updated_at DESC", ACTIVE_STATUSES)
            done_companies = set() if refresh else {r[0] for r in db.execute("SELECT company FROM company_reports")}
            targets, seen = [], set()
            for r in rows:
                if r["company"] not in seen and r["company"] not in done_companies:
                    seen.add(r["company"])
                    targets.append(dict(r))
            self._update(total=len(targets))
            for i, offer in enumerate(targets):
                if self._cancel.is_set():
                    break
                self._update(current=offer["company"])
                try:
                    research_offer(db, offer)
                except ResearchError as e:
                    with self._lock:
                        self._state["errors"].append(f"{offer['company']}：{e}")
                    if "API Key" in str(e):
                        break
                self._update(done=i + 1)
        except Exception as e:  # keep the job state consistent on unexpected failures
            with self._lock:
                self._state["errors"].append(f"批量背调中断：{e}")
        finally:
            db.close()
            self._update(running=False, current="", finished_at=now_iso())


batch_research = BatchResearch()
