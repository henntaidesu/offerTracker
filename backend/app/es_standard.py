"""The 設問 every エントリーシート carries, modelled on the Sony form.

They are stored as ordinary es_questions rows flagged with `std` (a stable key), so answers, versions and snapshots
work like any other question; a sheet cannot delete or reword them. Nothing here is required and there are no
character limits. Company-specific questions are added on the sheet as custom ones.
"""


def _section(title: str) -> dict:
    return {"kind": "section", "group": "", "question": title, "options": []}


def _text(question: str, group: str = "") -> dict:
    return {"kind": "text", "group": group, "question": question, "options": []}


def _area(question: str) -> dict:
    return {"kind": "textarea", "group": "", "question": question, "options": []}


OVERSEAS = "日本以外の海外居住経験（複数ある場合は最も長いもの）"
# 学歴 cards. New sheets start with these; the user may rename, delete, reorder and add cards (table es_cards), so
# unlike STANDARD_QUESTIONS they are seeded once and never put back.
DEFAULT_EDUCATION: list[tuple[str, list[str]]] = [
    ("小学校", ["学校名", "入学年月", "卒業年月"]),
    ("中学校", ["学校名", "入学年月", "卒業年月"]),
    ("高等学校", ["学校名", "学科", "入学年月", "卒業年月"]),
    ("大学（専科）", ["大学名", "専攻・学科名", "入学年月", "卒業年月"]),
    ("大学（学部）", ["大学名", "学部・学科名", "入学年月", "卒業年月"]),
    ("大学院（修士）", ["大学院名", "研究科・専攻名", "入学年月", "卒業（予定）年月"]),
    ("大学院（博士）", ["大学院名", "研究科・専攻名", "入学年月", "卒業（予定）年月"]),
]
# Card types. A card is a named group of fields the user can rename, delete, reorder and add (table es_cards). Each type
# has the fields a new card of it starts with and the section whose heading its cards are listed under.
CARD_FIELDS: dict[str, list[tuple[str, str]]] = {  # (label, kind)
    "education": [(field, "text") for field in ["学校名", "専攻・学科名", "入学年月", "卒業年月"]],
    "pr": [("タイトル", "text"), ("本文", "textarea")],
    "research": [("タイトル", "text"), ("概要", "textarea")],
    "motivation": [("本文", "textarea")],
    "skills": [("内容", "textarea")],
    "custom": [("本文", "textarea")],  # what the 添加模块 card creates: the user writes the name, then the body
}
PR_SECTION = "その他の内容"  # was 自己PR・志望動機; the old key stays in _OLD_KEYS
CARD_SECTION = {"education": "学歴", "pr": PR_SECTION, "research": PR_SECTION, "motivation": PR_SECTION, "skills": PR_SECTION, "custom": PR_SECTION}

RESEARCH = "研究テーマ・概要（研究/卒論が無い方は学業を通じて身につけた専門性やスキル）"
# the cards in the その他の内容 section that a new sheet starts with: (type, name)
DEFAULT_PR_CARDS = [
    ("pr", "自己PR"),
    ("research", RESEARCH),
    ("motivation", "志望動機および入社後に取り組みたいこと"),
    ("skills", "使用できるプログラミング言語、使用期間、レベル"),
]
# Earlier releases kept these as locked built-in questions under the keys below; they are converted into cards.
# (type, keys of the old rows, field label to use when the old row was a bare question that becomes the card's name)
LEGACY_EDUCATION_KEYS = {f"{group}/{field}" for group, fields in DEFAULT_EDUCATION for field in fields}
LEGACY_CARDS: list[tuple[str, set[str], str | None]] = [
    ("education", LEGACY_EDUCATION_KEYS, None),
    ("pr", {"自己PR/タイトル", "/自己PR（冒頭にタイトルを付ける）"}, None),
    ("research", {f"{RESEARCH}/タイトル", f"/{RESEARCH}"}, None),
    ("motivation", {"/志望動機および入社後に取り組みたいこと"}, "本文"),
    ("skills", {"/使用できるプログラミング言語、使用期間、レベル（例：Python/2年/基本的な実装ができる）"}, "内容"),
]

STANDARD_QUESTIONS: list[dict] = [
    _section("基本情報"),
    _text("氏名"),
    _text("学校名"),  # school and subject sit on one line of the page (rowsOf in EntrySheet.vue); 回复 reads them for its signature
    _text("学部・学科"),
    _text("携帯電話番号"),
    _text("メールアドレス"),
    _text("生年月日"),
    _section("学歴"),
    _section(PR_SECTION),
    _area("取得資格、受賞歴"),
]

# These were reworded (例 hints and the 学歴 title lost their extra text, 自己PR・志望動機 became その他の内容). Their keys stay as they were, so sheets that already hold the rows
# (and the answers in them) keep matching; the wording itself is reset to the text above.
_OLD_KEYS = {
    "§/学歴": "§/学歴（小学校〜博士）",
    f"§/{PR_SECTION}": "§/自己PR・志望動機",
    "/生年月日": "/生年月日（例：2000/03/29）",
    f"{OVERSEAS}/期間": f"{OVERSEAS}/期間（例：2003年1月～2023年6月）",
    f"{OVERSEAS}/理由": f"{OVERSEAS}/理由（例：母国/家族の転勤に同行 など）",
    "/日本語のレベル": "/日本語のレベル（例：N1）",
}

for _q in STANDARD_QUESTIONS:  # key = where the question sits, so it survives reordering of this list
    _key = f"{_q['group']}/{_q['question']}" if _q["kind"] != "section" else f"§/{_q['question']}"
    _q["std"] = _OLD_KEYS.get(_key, _key)

# built-in questions that were dropped: their rows (and answers) are deleted from every sheet
RETIRED_KEYS = {
    "/その他学歴に関する特記事項（留学経験等）",
    "§/語学力情報",
    f"{OVERSEAS}/国名",
    _OLD_KEYS[f"{OVERSEAS}/期間"],
    _OLD_KEYS[f"{OVERSEAS}/理由"],
    _OLD_KEYS["/日本語のレベル"],
    "/日本語以外に使用できる言語とレベル（母国語・ビジネス・日常会話・初級のいずれか）",
    "§/備考",
    "/備考（事前に伝えておきたいこと）",
}
