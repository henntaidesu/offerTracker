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
# fields (label, kind) of a card the user adds; a "pr" card sits right below the built-in 自己PR
CARD_FIELDS: dict[str, list[tuple[str, str]]] = {
    "education": [(field, "text") for field in ["学校名", "専攻・学科名", "入学年月", "卒業年月"]],
    "pr": [("タイトル", "text"), ("本文", "textarea")],
}
# earlier releases stored the default cards as locked built-in questions under these keys; they are converted to cards
LEGACY_EDUCATION_KEYS = {f"{group}/{field}" for group, fields in DEFAULT_EDUCATION for field in fields}

RESEARCH = "研究テーマ・概要（研究/卒論が無い方は学業を通じて身につけた専門性やスキル）"

STANDARD_QUESTIONS: list[dict] = [
    _section("基本情報"),
    _text("氏名"),
    _text("携帯電話番号"),
    _text("メールアドレス"),
    _text("生年月日"),
    _section("学歴"),
    _area("その他学歴に関する特記事項（留学経験等）"),
    _section("語学力情報"),
    _text("国名", OVERSEAS),
    _text("期間", OVERSEAS),
    _text("理由", OVERSEAS),
    _text("日本語のレベル"),
    _area("日本語以外に使用できる言語とレベル（母国語・ビジネス・日常会話・初級のいずれか）"),
    _section("自己PR・志望動機"),
    _text("タイトル", "自己PR"),
    {"kind": "textarea", "group": "自己PR", "question": "本文", "options": []},
    _text("タイトル", RESEARCH),
    {"kind": "textarea", "group": RESEARCH, "question": "概要", "options": []},
    _area("志望動機および入社後に取り組みたいこと"),
    _area("使用できるプログラミング言語、使用期間、レベル"),
    _area("取得資格、受賞歴"),
    _section("備考"),
    _area("備考（事前に伝えておきたいこと）"),
]

# These were reworded (例 hints and the 学歴 title lost their extra text). Their keys stay as they were, so sheets that already hold the rows
# (and the answers in them) keep matching; the wording itself is reset to the text above.
_OLD_KEYS = {
    f"{RESEARCH}/概要": f"/{RESEARCH}",  # the old single box becomes the summary, keeping its answers
    "自己PR/本文": "/自己PR（冒頭にタイトルを付ける）",  # the old single box becomes the body, keeping its answers
    "§/学歴": "§/学歴（小学校〜博士）",
    "/生年月日": "/生年月日（例：2000/03/29）",
    f"{OVERSEAS}/期間": f"{OVERSEAS}/期間（例：2003年1月～2023年6月）",
    f"{OVERSEAS}/理由": f"{OVERSEAS}/理由（例：母国/家族の転勤に同行 など）",
    "/日本語のレベル": "/日本語のレベル（例：N1）",
    "/使用できるプログラミング言語、使用期間、レベル": "/使用できるプログラミング言語、使用期間、レベル（例：Python/2年/基本的な実装ができる）",
}

for _q in STANDARD_QUESTIONS:  # key = where the question sits, so it survives reordering of this list
    _key = f"{_q['group']}/{_q['question']}" if _q["kind"] != "section" else f"§/{_q['question']}"
    _q["std"] = _OLD_KEYS.get(_key, _key)
