"""逆質問: questions to ask a company in a 面談 / interview. offer_id NULL = a question for any company."""
import json
import re
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Response

from .database import get_db, now_iso
from .i18n import get_lang, output_rule
from .research import ResearchError, _chat, load_report, model_name
from .schemas import QuestionIn, QuestionPatch

router = APIRouter(prefix="/api")

QUESTION_SELECT = "SELECT q.*, o.company FROM interview_questions q LEFT JOIN offers o ON o.id = q.offer_id"
TEXT_FIELDS = {"category", "note"}

CATEGORIES = {
    "work": {"zh": "工作内容", "en": "The work", "ja": "仕事内容"},
    "career": {"zh": "配属与职业发展", "en": "Placement & career", "ja": "配属・キャリア"},
    "growth": {"zh": "培养与研修", "en": "Training & growth", "ja": "育成・研修"},
    "tech": {"zh": "技术与开发环境", "en": "Tech & dev environment", "ja": "技術・開発環境"},
    "culture": {"zh": "团队与工作方式", "en": "Team & ways of working", "ja": "社風・働き方"},
    "system": {"zh": "评价与制度", "en": "Evaluation & policies", "ja": "評価・制度"},
    "foreign": {"zh": "外国籍员工", "en": "International employees", "ja": "外国籍社員"},
    "business": {"zh": "事业与未来", "en": "Business & future", "ja": "事業・今後"},
    "closing": {"zh": "收尾的问题", "en": "Closing questions", "ja": "締めの質問"},
}

# built-in suggestions: (category, question, note). The questions stay Japanese since they are asked in Japanese;
# the category and the note (why ask it / what to listen for) follow the AI output language (settings.locale, see
# i18n.get_lang), not the interface language; they are stored as text when added.
SUGGESTIONS = [
    ("work", "入社1年目の社員の方は、普段どのような1日を過ごしていますか。", {
        "zh": "了解新人真实的工作节奏，会议和独立作业各占多少。",
        "en": "Shows a new hire's real daily rhythm: meetings vs. hands-on work.",
        "ja": "新人の実際の働き方（会議と作業の割合など）を具体的にイメージするため。",
    }),
    ("work", "新入社員が最初に担当する仕事には、どのようなものがありますか。", {
        "zh": "判断入职后多快能接触实际业务。",
        "en": "Tells how soon you get to do real work.",
        "ja": "入社後どのくらいで実務に関われるかを確認する。",
    }),
    ("work", "配属先のチームの人数や、メンバーの年次・役割の構成を教えていただけますか。", {
        "zh": "团队里有没有年纪相近的前辈，能不能得到指导。",
        "en": "Whether there are near-peer seniors who can mentor you.",
        "ja": "年次の近い先輩がいるか、指導を受けやすい環境かを知る。",
    }),
    ("work", "〇〇様がこのお仕事で一番やりがいを感じたのは、どのような時ですか。", {
        "zh": "面谈对象是现场员工时很好用，能听到真实感受，也容易聊开。〇〇换成对方的名字。",
        "en": "Works well with front-line staff: honest answers and a warmer talk. Replace 〇〇 with their name.",
        "ja": "現場社員との面談で有効。本音を聞きやすく会話も広がる。〇〇は相手の名前に。",
    }),
    ("career", "配属先はどのように決まりますか。本人の希望はどの程度考慮されますか。", {
        "zh": "确认「配属ガチャ」的风险，想做的方向能不能实现。",
        "en": "Checks the placement-lottery risk: can you get the role you want?",
        "ja": "配属ガチャのリスクと、希望が通る可能性を確認する。",
    }),
    ("career", "入社後のキャリアパスには、どのような例がありますか。専門職とマネジメント職で道は分かれていますか。", {
        "zh": "有没有技术专家路线，还是只能往管理走。",
        "en": "Whether a specialist track exists, or growth means management.",
        "ja": "専門職としてのキャリアがあるか、管理職以外の道を確認する。",
    }),
    ("career", "部署異動やジョブローテーションの制度はありますか。実際にどのくらい利用されていますか。", {
        "zh": "制度有没有真正在用，比制度本身更重要。",
        "en": "How often it is actually used matters more than the policy.",
        "ja": "制度の有無より、実際に使われているかが重要。",
    }),
    ("growth", "新入社員研修の期間と内容を教えてください。研修後のOJTやメンター制度はありますか。", {
        "zh": "研修结束后有没有人带，决定前一两年的成长速度。",
        "en": "Who supports you after training shapes your first two years.",
        "ja": "研修後のフォロー体制が最初の1〜2年の成長を左右する。",
    }),
    ("growth", "資格取得や、外部の勉強会・カンファレンス参加を支援する制度はありますか。", {
        "zh": "看公司愿不愿意在员工学习上投入。",
        "en": "Shows whether the company invests in your learning.",
        "ja": "社員の学びに投資する会社かどうかがわかる。",
    }),
    ("growth", "活躍されている若手社員の方に共通する特徴があれば教えてください。", {
        "zh": "了解公司看重的能力，也可以顺势说明自己符合这些特点。",
        "en": "Reveals what the company values; you can then show you match it.",
        "ja": "会社が評価する人物像がわかり、自分との共通点もアピールできる。",
    }),
    ("tech", "主に使用している言語・フレームワーク・開発ツールを教えてください。", {
        "zh": "和自己的技术栈对照。事先查过的话可以问得更具体。",
        "en": "Compare with your own stack; be more specific if you already looked it up.",
        "ja": "自分のスキルとの相性を確認。事前に調べていればより具体的に聞く。",
    }),
    ("tech", "コードレビューやテストは、どのような体制で行っていますか。", {
        "zh": "开发流程是否规范，新人写的代码有没有人看。",
        "en": "How mature the process is, and whether a new hire's code gets reviewed.",
        "ja": "開発プロセスの成熟度と、新人のコードを見てもらえるかを知る。",
    }),
    ("tech", "技術選定はどのように決めていますか。若手が新しい技術を提案する機会はありますか。", {
        "zh": "技术决策是否开放，新人的意见能否被采纳。",
        "en": "Whether tech decisions are open and juniors can propose ideas.",
        "ja": "技術的な意思決定に若手が関われるかを確認する。",
    }),
    ("tech", "技術的負債やレガシーなシステムには、どのように向き合っていますか。", {
        "zh": "能看出团队对技术的态度，以及入职后可能要接手的东西。",
        "en": "Reveals the team's engineering attitude and what you may inherit.",
        "ja": "チームの技術への姿勢と、入社後に関わる可能性のある仕事がわかる。",
    }),
    ("culture", "チーム内のコミュニケーションはどのように取っていますか（定例・1on1・チャットなど）。", {
        "zh": "了解沟通方式，有没有定期的 1on1 可以商量事情。",
        "en": "How the team communicates, and whether there are regular 1on1s.",
        "ja": "情報共有の方法と、1on1 など相談の機会があるかを知る。",
    }),
    ("culture", "社員の皆さんに共通する価値観や、社内の雰囲気を一言で表すと何ですか。", {
        "zh": "听对方怎么形容公司文化，判断合不合得来。",
        "en": "Hear how they describe the culture and judge your fit.",
        "ja": "社員が自社の文化をどう捉えているかを聞き、相性を判断する。",
    }),
    ("culture", "リモートワークやフレックスタイム制度は、実際にどのくらい利用されていますか。", {
        "zh": "问「实际用得多不多」比问「有没有」更能听到真实情况。",
        "en": "Asking about actual use gets more honest answers than asking whether it exists.",
        "ja": "「制度があるか」より「実際の利用状況」を聞く方が実態がわかる。",
    }),
    ("system", "評価はどのような基準・頻度で行われていますか。若手でも成果次第で昇給・昇格できますか。", {
        "zh": "评价是否透明，年轻人有没有快速成长的空间。",
        "en": "Whether evaluation is transparent and juniors can move up quickly.",
        "ja": "評価の透明性と、若手の昇給・昇格の可能性を確認する。",
    }),
    ("system", "繁忙期はどのような働き方になりますか。平均的な残業時間も教えていただけますか。", {
        "zh": "加班、薪资类的问题在一面直接问容易留下负面印象，放在面谈或内定后再问比较稳妥。",
        "en": "Overtime and pay questions can look bad in a first interview; safer in a casual talk or after an offer.",
        "ja": "残業・給与の質問は一次面接では印象を損ねやすい。面談や内定後に聞くのが無難。",
    }),
    ("foreign", "外国籍の社員の方はどのくらい在籍していますか。どのような部署で活躍されていますか。", {
        "zh": "了解外国员工在公司里的实际位置和发展。",
        "en": "Shows where international staff actually work and how they grow.",
        "ja": "外国籍社員が社内でどのように活躍しているかを知る。",
    }),
    ("foreign", "就労ビザの申請や更新について、会社としてサポートしていただけますか。", {
        "zh": "签证手续是否由公司负责，有没有办理经验。",
        "en": "Whether the company handles the visa paperwork and has done it before.",
        "ja": "ビザ手続きの経験とサポート体制を確認する。",
    }),
    ("foreign", "業務で求められる日本語のレベルはどの程度ですか。英語を使う場面はありますか。", {
        "zh": "确认语言要求，也能看出团队的国际化程度。",
        "en": "Clarifies the language expectations and how international the team is.",
        "ja": "言語面の期待値と、チームの国際化の度合いがわかる。",
    }),
    ("foreign", "帰省のためにまとまった休暇を取ることはできますか。", {
        "zh": "回国探亲的长假好不好请。适合在面谈阶段问。",
        "en": "Whether a long leave to visit home is realistic. Better asked in a casual talk.",
        "ja": "帰省のための長期休暇が取りやすいか。面談の場で聞くのがよい。",
    }),
    ("business", "今後3〜5年で、特に力を入れていく事業や技術領域は何ですか。", {
        "zh": "了解公司方向，也可以顺势说出自己想参与的部分。",
        "en": "Learn the direction, then say which part you want to work on.",
        "ja": "会社の方向性を知り、自分が関わりたい分野を伝えるきっかけにもなる。",
    }),
    ("business", "競合他社と比べて、御社ならではの強みは何だとお考えですか。", {
        "zh": "最好先做背调，在问题里带上自己的理解，例如「〇〇という点が強みだと感じましたが…」。",
        "en": "Research first and add what you found, e.g. \"I felt 〇〇 was a strength, but…\".",
        "ja": "事前に調べたうえで「〇〇が強みだと感じましたが…」と自分の理解を添えると良い。",
    }),
    ("business", "現在チームが抱えている課題は何ですか。新しく入るメンバーにはどのような役割を期待されていますか。", {
        "zh": "了解入职后要解决的问题，接着可以说明自己能怎样贡献。",
        "en": "Learn what you would be solving, then say how you could help.",
        "ja": "入社後に取り組む課題がわかり、自分の貢献の仕方も伝えられる。",
    }),
    ("closing", "入社までに勉強しておくべきことや、準備しておくと良いことはありますか。", {
        "zh": "体现入职意愿，适合作为最后一个问题。",
        "en": "Shows motivation; a good last question.",
        "ja": "入社意欲を示せる。最後の質問に向いている。",
    }),
    ("closing", "本日のお話を通して、私に足りないと感じた点があれば教えていただけますか。", {
        "zh": "能拿到直接反馈，还有机会当场补充说明。最终面试时慎用。",
        "en": "Gets direct feedback and a chance to address it on the spot. Use with care in final rounds.",
        "ja": "率直なフィードバックをもらい、その場で補足できる。最終面接では慎重に。",
    }),
]


GENERATE_COUNT = 8
NOTE_LANG = {"zh": "用简体中文写", "en": "write in English", "ja": "日本語で書く"}
# the parts of a research report that tell what is worth asking this company
REPORT_KEYS = ("official_name", "summary", "business", "financials", "reputation", "dispatch", "employment",
               "positives", "risks", "verify_at", "questions_to_ask")
CITATION = re.compile(r"\s*\[\d+\]")

GENERATE_PROMPT = """你在帮一名在日本求职的求职者，准备面谈或面试时向公司「{company}」提出的问题（逆質問）。
下面是这家公司的背调结果、公司在说明会视频和往来里讲过的内容，以及求职者已经准备好的问题（其中一部分可能没有）。请生成 {count} 个这家公司专属的问题：
- 问题要针对这家公司的具体情况：背调里的风险点、没有公开或未知的信息、业务和技术方向、工作形态（派遣 / SES / 自社开发等）、待遇里不清楚的地方。不要问官网或招聘资料上一查就知道的事。
- 问题用自然、礼貌的日语（です・ます体），可以直接在面谈里说出口；提到具体事实时自然带入，例如「〇〇事業に力を入れていると拝見しましたが…」。不要写来源编号。
- 不要和「已有的问题」重复，也不要只是换个说法。
- 薪资、加班、离职率等敏感话题措辞要委婉，并在备注里提醒适合在哪个阶段问。
- 每个问题配一条备注（{note_lang}）：为什么问（对应背调里的哪一点）、想确认什么、听回答时注意什么。一两句话。
- category 从这些分类里选最合适的一个：{categories}；都不合适时可以写一个新的简短分类名（{note_lang}）。
只输出一个 JSON 对象：{{"questions": [{{"category": "分类", "question": "日语问题", "note": "备注"}}]}}"""


def offer_material(db, offer_id: int) -> str:
    """What the company itself told the user, from the other AI features: the AI 分析 of its messages and mails, and the
    视频分析 of its videos (a 説明会 often leaves the very questions worth asking)."""
    from .analyze import get_analysis
    from .media import media_notes

    parts = []
    analysis = get_analysis(db, offer_id)
    if analysis and analysis.get("summary"):
        waiting = "\n在等对方：" + "；".join(analysis["waiting"]) if analysis.get("waiting") else ""
        parts.append(f"往来的 AI 分析：{analysis['summary']}{waiting}")
    if notes := media_notes(db, offer_id, 4000):
        parts.append("公司视频（说明会等）的内容：\n" + notes)
    return "\n\n".join(parts)


def generate_for_offer(offer: dict, report: dict, existing: list[str], lang: str, material: str = "") -> list[dict]:
    """DeepSeek writes questions for this company from its research report and what the company itself said (material);
    returns candidates, nothing is saved."""
    facts = {k: report[k] for k in REPORT_KEYS if report.get(k)}
    facts_text = CITATION.sub("", json.dumps(facts, ensure_ascii=False, indent=1)) if facts else ""
    system = GENERATE_PROMPT.format(
        company=offer["company"], count=GENERATE_COUNT, note_lang=NOTE_LANG[lang],
        categories="、".join(c[lang] for c in CATEGORIES.values()),
    ) + output_rule(lang)
    user = "\n\n".join(filter(None, [
        f"公司：{offer['company']}" + (f"\n职位：{offer['position']}" if offer.get("position") else ""),
        f"背调结果：\n{facts_text}" if facts_text else "",
        f"公司自己讲过的内容（已经讲清楚的不要再问；讲得含糊、没讲到的可以追问）：\n{material}" if material else "",
        "已有的问题：\n" + "\n".join(f"- {q}" for q in existing) if existing else "",
    ]))
    out = _chat([{"role": "system", "content": system}, {"role": "user", "content": user}], model_name(), temperature=0.7)
    have = set(existing)
    questions = []
    for item in out.get("questions") or []:
        if not isinstance(item, dict) or not isinstance(item.get("question"), str):
            continue
        question = item["question"].strip()[:1000]
        if not question or question in have:
            continue
        have.add(question)
        questions.append({
            "category": str(item.get("category") or "").strip()[:50],
            "question": question,
            "note": str(item.get("note") or "").strip()[:5000],
        })
    return questions


def question_dict(row) -> dict:
    out = dict(row)
    out["starred"] = bool(out["starred"])
    out["asked"] = bool(out["asked"])
    return out


def get_question(db: sqlite3.Connection, question_id: int) -> dict:
    row = db.execute(f"{QUESTION_SELECT} WHERE q.id = ?", (question_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.interview_question_not_found"})
    return question_dict(row)


def all_questions(db: sqlite3.Connection) -> list[dict]:
    return [question_dict(r) for r in db.execute(f"{QUESTION_SELECT} ORDER BY q.id")]


def check_offer(db: sqlite3.Connection, offer_id: int | None) -> None:
    if offer_id is not None and db.execute("SELECT 1 FROM offers WHERE id = ?", (offer_id,)).fetchone() is None:
        raise HTTPException(404, detail={"code": "errors.offer_not_found"})


@router.get("/questions")
def list_questions(db: sqlite3.Connection = Depends(get_db)):
    return all_questions(db)


@router.post("/questions", status_code=201)
def create_question(payload: QuestionIn, db: sqlite3.Connection = Depends(get_db)):
    data = payload.model_dump()
    check_offer(db, data["offer_id"])
    data["created_at"] = data["updated_at"] = now_iso()
    cols = ", ".join(data)
    question_id = db.execute(
        f"INSERT INTO interview_questions ({cols}) VALUES ({', '.join('?' * len(data))})", list(data.values())
    ).lastrowid
    db.commit()
    return get_question(db, question_id)


@router.post("/questions/suggested")
def add_suggested(db: sqlite3.Connection = Depends(get_db), lang: str = Depends(get_lang)):
    """Adds the built-in suggestions that are not in the list yet (same question text); the rest are left alone."""
    have = {r["question"] for r in db.execute("SELECT question FROM interview_questions")}
    now = now_iso()
    added = 0
    for category, question, note in SUGGESTIONS:
        if question in have:
            continue
        db.execute(
            "INSERT INTO interview_questions (category, question, note, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (CATEGORIES[category][lang], question, note[lang], now, now),
        )
        added += 1
    db.commit()
    return {"added": added, "questions": all_questions(db)}


@router.post("/offers/{offer_id}/questions/generate")
def generate_questions(offer_id: int, db: sqlite3.Connection = Depends(get_db), lang: str = Depends(get_lang)):
    """Candidate questions for this company written from its 公司背调 report (one DeepSeek call, up to a few minutes
    with a thinking model). Nothing is saved: the page lets the user pick which ones to add."""
    row = db.execute("SELECT * FROM offers WHERE id = ?", (offer_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "errors.offer_not_found"})
    offer = dict(row)
    report = load_report(db, offer["company"])
    material = offer_material(db, offer_id)
    if report is None and not material:
        raise HTTPException(400, detail={"code": "errors.no_research_report"})
    existing = [r["question"] for r in db.execute(
        "SELECT question FROM interview_questions WHERE offer_id IS NULL OR offer_id = ? ORDER BY id", (offer_id,)
    )]
    try:
        return {"questions": generate_for_offer(offer, report or {}, existing, lang, material)}
    except ResearchError as e:
        raise HTTPException(502, detail={"code": e.code, "params": e.params})


@router.patch("/questions/{question_id}")
def update_question(question_id: int, payload: QuestionPatch, db: sqlite3.Connection = Depends(get_db)):
    current = get_question(db, question_id)
    changes = payload.model_dump(exclude_unset=True)
    for key in list(changes):
        if changes[key] is None and key != "offer_id":  # offer_id null = for any company
            if key in TEXT_FIELDS:
                changes[key] = ""
            else:
                del changes[key]
    if "offer_id" in changes:
        check_offer(db, changes["offer_id"])
    if not changes:
        return current
    changes["updated_at"] = now_iso()
    db.execute(
        f"UPDATE interview_questions SET {', '.join(f'{k} = ?' for k in changes)} WHERE id = ?", [*changes.values(), question_id]
    )
    db.commit()
    return get_question(db, question_id)


@router.delete("/questions/{question_id}", status_code=204)
def delete_question(question_id: int, db: sqlite3.Connection = Depends(get_db)):
    if db.execute("DELETE FROM interview_questions WHERE id = ?", (question_id,)).rowcount == 0:
        raise HTTPException(404, detail={"code": "errors.interview_question_not_found"})
    db.commit()
    return Response(status_code=204)
