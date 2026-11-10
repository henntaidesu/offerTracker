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

from .database import connect, get_settings, now_iso, save_settings
from .schemas import ACTIVE_STATUSES

API_KEY_SETTING = "deepseek_api_key"  # settings-table key; kept out of get_settings() so it is never echoed
BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
TIMEOUT = 180

# (key, label, weight, what the model should judge)
DIMENSIONS = [
    # the salary score is recomputed by apply_salary() from the new-graduate statistic; the model's is a fallback
    ("salary", "薪资待遇", 25, "年薪/月薪/奖金水平，与日本新卒初任给及同行业相比；若提供了本 Offer 月收，一并比较"),
    ("wlb", "工作生活平衡", 20, "月平均加班时长、有休取得率、远程/弹性制度"),
    ("stability", "经营稳定性", 20, "规模、营收与利润趋势、融资/上市情况、离职率与平均勤续年数"),
    ("growth", "前景与个人成长", 15, "业务增长性、行业地位、技术栈与培训晋升机会"),
    ("culture", "口碑与企业文化", 10, "OpenWork、転職会議、Glassdoor 等员工评价的总体倾向，是否有劳务纠纷/黑企业传闻"),
    ("foreigner", "外国人友好度", 10, "外籍员工比例、英语/中文环境、签证支持"),
]
DIMENSION_LABELS = {k: label for k, label, _, _ in DIMENSIONS}
WEIGHTS = {k: w for k, _, w, _ in DIMENSIONS}

# (group label, [(key, label, what to write)])
EMPLOYMENT_GROUPS = [
    ("薪资构成", [
        ("monthly_salary", "月薪 / 初任给", "按学历列出总额，标明本 Offer 对应的那一档"),
        ("salary_breakdown", "基本给 + 固定残業代", "基本给多少、固定残業代多少对应几小时、超出部分是否另付"),
        ("bonus", "赏与", "年几次、哪几个月、合计约几个月分（按基本给还是月薪算）、是否有决算赏与；写不出月数就写未知"),
        ("raise", "昇给", "年几次、几月、平均幅度"),
        ("allowances", "各种手当", "通勤、家族、资格、地域等津贴及金额"),
        ("avg_annual_salary", "全公司平均年收", "平均年收及出处年份"),
    ]),
    ("住房", [
        ("company_housing", "社宅 / 寮", "有无、自付额、入住条件与年限"),
        ("housing_allowance", "住宅补贴 / 家赁补助", "金额、支付条件（单身/有家属/转勤者）、期限"),
        ("relocation", "转勤 / 调动", "勤务地范围、转勤频率、新人配属方式"),
    ]),
    ("工作时间与休假", [
        ("work_hours", "工作时间 / 弹性 / 远程", "上下班时间、休息时间、フレックス、远程制度"),
        ("overtime", "月平均加班", "实际月平均加班时长与出处"),
        ("annual_holidays", "年间休日", "天数与休日构成（完全周休二日、长假等）"),
        ("paid_leave", "有给休假", "首年付与天数、平均取得天数或取得率"),
        ("family_leave", "产休 / 育休", "制度与取得率（男女分开写）"),
    ]),
    ("福利制度", [
        ("retirement", "退职金 / 企业年金", "退职金制度、DB/DC 企业年金"),
        ("insurance", "社会保险", "社保完备情况、健保组合等"),
        ("training", "研修 / 资格支援", "新人研修期间与内容、资格取得补助"),
        ("other_benefits", "其他福利", "财形、持株会、奖学金返还支援、食堂等"),
    ]),
    ("人员结构", [
        ("avg_age", "平均年龄", ""),
        ("tenure", "平均勤续年数", ""),
        ("turnover", "离职率", "3 年内离职率或整体离职率"),
        ("hiring", "招聘人数", "本职种/全公司的招聘人数与往年实绩"),
        ("foreign_staff", "外籍员工", "外籍员工人数与比例、签证支持"),
    ]),
]

# numbers behind the money cards and the salary score; yen, monthly unless noted
PAY_FIELDS = {
    "monthly_total": "月薪总额（含固定残業代）",
    "base_salary": "基本给",
    "allowances": "固定支付的手当合计（不含固定残業代、通勤费）",
    "fixed_overtime_pay": "固定残業代",
    "fixed_overtime_hours": "固定残業代对应小时数",
    "bonus_times": "赏与每年次数",
    "bonus_months": "赏与每年合计月数（以基本给计；只写有依据的数字）",
    "housing_allowance": "住宅补贴每月金额（新人单身可领取的）",
    "company_housing_rent": "社宅/寮每月自付额",
}

# MHLW 令和7年賃金構造基本統計調査 新規学卒者の所定内給与額 (男女計; excludes overtime pay and bonus)
GRAD_BENCHMARK_SOURCE = "厚生労働省 令和7年賃金構造基本統計調査"
GRAD_BENCHMARKS = {
    "bachelor": ("大学卒", 262_300),
    "master": ("大学院卒", 299_000),
    "doctor": ("大学院卒", 299_000),
}
# posting salary rows (school_type) to try for each degree, best match first
DEGREE_SCHOOL_TYPES = {
    "bachelor": ("大卒", "学部卒", "大学卒"),
    "master": ("修士", "大学院卒", "院卒", "大卒"),
    "doctor": ("博士", "大学院卒", "院卒", "修士", "大卒"),
}
# The statistic has no bonus, so packages are compared with this many bonus months on the benchmark side
# and assumed for the offer when its bonus is unknown. A working assumption, not a statistic.
TYPICAL_BONUS_MONTHS = 4.0
# salary score = 5 + (package ratio - 1) * this; ±25% of the benchmark package spans the 0-10 range
SALARY_SCORE_SLOPE = 20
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
- 如果提供了「募集要项」或「企业消息」，它们是企业本次直接给出的一手资料，就职信息与 pay 优先据此逐项填写，并标注「（募集要项）」或「（消息）」。
- 其余内容只陈述你有把握的事实；不确定就写「未知」（pay 里写 null），绝对不要编造数字、新闻或评价。
- 数字要具体、带单位、年份与出处，例如「年 2 回（6 月、12 月），合计 4.5 个月分（2024 年采用页面）」「约 620 万日元（2024 年有价证券报告书）」「月均 20 小时（OpenWork 口碑）」；推算得出的写「（推算）」并给出算式。
- 就职信息每一项都尽量写满细节（金额、次数、条件、期限），不要只写「有」。
- 如果公司名有多家同名公司，结合职位、地点等信息判断，并在 summary 里说明你判断的是哪一家。
- 评分为 0-10 的整数，依据不足时给 5 并在理由中说明；理由一句话，具体。
- 全部用简体中文回答，只输出一个 JSON 对象，不要输出其它内容。"""


def _schema_text() -> str:
    emp = ", ".join(
        f'"{k}": "{label}{"：" + hint if hint else ""}"' for _, fields in EMPLOYMENT_GROUPS for k, label, hint in fields
    )
    pay = ", ".join(f'"{k}": "{label}，数字或 null"' for k, label in PAY_FIELDS.items())
    basics = ", ".join(f'"{k}": "{label}"' for k, label in BASIC_FIELDS)
    dims = "\n".join(f'  - {k}（{label}）：{hint}' for k, label, _, hint in DIMENSIONS)
    scores = ", ".join(f'"{k}": {{"score": 0, "reason": ""}}' for k, *_ in DIMENSIONS)
    return f"""输出 JSON 结构（键名保持英文，值为字符串说明里的内容）：
{{
  "official_name": "正式公司名（日文）",
  "summary": "三四句话的总体结论",
  "basics": {{{basics}}},
  "employment": {{{emp}}},
  "pay": {{{pay}}},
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
    if not key:
        db = connect()
        try:
            row = db.execute("SELECT value FROM settings WHERE key = ?", (API_KEY_SETTING,)).fetchone()
        finally:
            db.close()
        key = json.loads(row["value"]).strip() if row else ""
    return key or None


def save_api_key(db: sqlite3.Connection, key: str) -> None:
    """Settings page: store the key in the settings table ('' removes it). The env var still wins if set."""
    if key := key.strip():
        save_settings(db, {API_KEY_SETTING: key})
    else:
        db.execute("DELETE FROM settings WHERE key = ?", (API_KEY_SETTING,))


def key_status() -> dict:
    key = api_key()
    return {
        "deepseek_key": f"{key[:5]}…{key[-4:]}" if key and len(key) > 12 else ("已设置" if key else ""),
        "deepseek_key_from_env": bool(os.environ.get("DEEPSEEK_API_KEY", "").strip()),
    }


POSTING_KEYS = ("title", "employment_status", "job_type_duties", "work_locations", "salary", "work_hours",
                "holiday", "treatment", "recruitment_headcount", "personnel_sought")
POSTING_CHARS = 8000   # per posting, after dropping empty values
MESSAGE_CHARS = 6000   # all incoming messages together, newest first


def _compact(value):
    """Drop None / empty values so the raw site JSON costs fewer tokens."""
    if isinstance(value, dict):
        out = {k: _compact(v) for k, v in value.items()}
        return {k: v for k, v in out.items() if v not in (None, "", [], {})}
    if isinstance(value, list):
        return [v for v in (_compact(v) for v in value) if v not in (None, "", [], {})]
    return value


def _postings(db: sqlite3.Connection, offer_id: int) -> list[dict]:
    rows = db.execute(
        "SELECT title, summary, data FROM job_postings WHERE offer_id = ? ORDER BY salary_monthly DESC, id LIMIT 3",
        (offer_id,),
    )
    out = []
    for r in rows:
        try:
            data = json.loads(r["data"])
        except json.JSONDecodeError:
            data = {}
        out.append({"title": r["title"], "summary": r["summary"], "data": data if isinstance(data, dict) else {}})
    return out


def _first_hand(db: sqlite3.Connection, offer_id: int, postings: list[dict]) -> str:
    """募集要項 and company messages synced for this offer, as prompt text."""
    parts = []
    for i, p in enumerate(postings, 1):
        data = _compact({k: p["data"][k] for k in POSTING_KEYS if k in p["data"]})
        body = json.dumps(data, ensure_ascii=False)[:POSTING_CHARS] if data else p["summary"]
        parts.append(f"【募集要项 {i}】{p['title']}\n{body}")
    budget, msgs = MESSAGE_CHARS, []
    for r in db.execute(
        "SELECT category, body, sent_at FROM messages WHERE offer_id = ? AND direction = 'in' "
        "ORDER BY sent_at DESC, id DESC", (offer_id,),
    ):
        if budget <= 0:
            break
        text = f"[{r['sent_at'] or ''} {r['category'] or ''}] {r['body'][:budget]}"
        budget -= len(text)
        msgs.append(text)
    if msgs:
        parts.append("【企业消息（新→旧）】\n" + "\n---\n".join(msgs))
    return "\n\n".join(parts)


def _num(value) -> float | None:
    """270000 / '270,000円' / '27万' -> number; anything else -> None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        m = re.search(r"\d+(?:\.\d+)?", value.replace(",", ""))
        if m:
            return float(m.group()) * (10_000 if "万" in value else 1)
    return None


def _posting_pay(postings: list[dict], degree: str) -> dict | None:
    """Monthly pay row for the user's degree from the postings' structured salary table (OfferBox format)."""
    best = None
    for p in postings:
        items = (p["data"].get("salary") or {}).get("items") or []
        by_type = {i.get("school_type"): i for i in items if isinstance(i, dict) and i.get("salary_type") == "月給"}
        item = next((by_type[t] for t in DEGREE_SCHOOL_TYPES[degree] if t in by_type), None)
        if item and _num(item.get("base_salary")):
            pay = {
                "monthly_total": _num(item.get("total_salary")),
                "base_salary": _num(item.get("base_salary")),
                "allowances": _num(item.get("fixed_allowance")) or 0,
                "fixed_overtime_pay": _num(item.get("fixed_overtime_pay")) or 0,
                "fixed_overtime_hours": _num(item.get("fixed_overtime_hours")),
                "school_type": item.get("school_type"),
                "posting": p["title"],
            }
            if best is None or (pay["monthly_total"] or 0) > (best["monthly_total"] or 0):
                best = pay
    return best


def apply_salary(report: dict, degree: str, posting_pay: dict | None) -> dict:
    """Replace the model's salary score with one computed against the new-graduate starting-pay statistic.

    Compared amount = (base + fixed allowances + housing allowance) × 12 + base × bonus months.
    Fixed overtime pay is left out, as the statistic (所定内給与) excludes it.
    """
    raw = report.get("pay") if isinstance(report.get("pay"), dict) else {}
    pay = {k: _num(raw.get(k)) for k in PAY_FIELDS}
    if posting_pay:
        pay.update({k: v for k, v in posting_pay.items() if k in PAY_FIELDS and v is not None})
    if pay["base_salary"] is None and pay["monthly_total"] is not None:
        pay["base_salary"] = pay["monthly_total"] - (pay["fixed_overtime_pay"] or 0) - (pay["allowances"] or 0)
    if pay["monthly_total"] is None and pay["base_salary"] is not None:
        pay["monthly_total"] = pay["base_salary"] + (pay["fixed_overtime_pay"] or 0) + (pay["allowances"] or 0)
    report["pay"] = pay
    report["pay_source"] = (
        f"募集要项「{posting_pay['posting']}」{posting_pay['school_type']}一档" if posting_pay else "DeepSeek 整理"
    )

    base = pay["base_salary"]
    if not base:
        report["salary_analysis"] = None
        return report
    bench_label, bench = GRAD_BENCHMARKS.get(degree, GRAD_BENCHMARKS["master"])
    regular = base + (pay["allowances"] or 0)
    bonus_known = pay["bonus_months"] is not None
    bonus = pay["bonus_months"] if bonus_known else TYPICAL_BONUS_MONTHS
    housing = pay["housing_allowance"] or 0
    package = (regular + housing) * 12 + base * bonus
    bench_package = bench * (12 + TYPICAL_BONUS_MONTHS)
    ratio = package / bench_package
    score = max(0, min(10, round(5 + (ratio - 1) * SALARY_SCORE_SLOPE)))
    report["salary_analysis"] = {
        "benchmark_label": bench_label,
        "benchmark": bench,
        "benchmark_source": GRAD_BENCHMARK_SOURCE,
        "regular": regular,
        "regular_ratio": regular / bench,
        "bonus_months_used": bonus,
        "bonus_assumed": not bonus_known,
        "package": package,
        "benchmark_package": bench_package,
        "package_ratio": ratio,
        "estimated_annual": (pay["monthly_total"] or regular) * 12 + base * bonus,
    }
    reason = (
        f"基本给+手当 {regular / 1e4:.1f}万，比{bench_label}初任给平均 {bench / 1e4:.1f}万 {regular / bench - 1:+.0%}"
        f"（不计固定残業代）；赏与按 {bonus:g} 个月{'（未知，按一般水平假设）' if not bonus_known else ''}"
        f"{f'；住宅补贴 {housing / 1e4:.1f}万/月' if housing else ''}；"
        f"综合年收为新卒基准的 {ratio:.0%}"
    )
    report.setdefault("scores", {})
    if not isinstance(report["scores"], dict):
        report["scores"] = {}
    report["scores"]["salary"] = {"score": score, "reason": reason}
    return report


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
        lines.append(f"本 Offer 提示月收：{lo if lo is not None else '?'}〜{hi if hi is not None else '?'} 日元")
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


def call_deepseek(offer: dict, first_hand: str = "") -> dict:
    key = api_key()
    if not key:
        raise ResearchError("未配置 DeepSeek API Key：请在「设置」页填写，或设置环境变量 DEEPSEEK_API_KEY")
    body = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "\n\n".join(filter(None, [_offer_context(offer), first_hand, _schema_text()]))},
        ],
        "max_tokens": 8192,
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
    postings = _postings(db, offer["id"])
    degree = get_settings(db)["degree"]
    report = call_deepseek(offer, _first_hand(db, offer["id"], postings))
    report = apply_salary(report, degree, _posting_pay(postings, degree))
    return save_report(db, offer, score_report(report))


def meta() -> dict:
    return {
        "configured": api_key() is not None,
        "model": MODEL,
        "dimensions": [{"key": k, "label": label, "weight": w} for k, label, w, _ in DIMENSIONS],
        "employment_groups": [
            {"label": g, "fields": [{"key": k, "label": label} for k, label, _ in fields]} for g, fields in EMPLOYMENT_GROUPS
        ],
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
