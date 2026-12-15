"""Comparison experiment of the AI 分析: replays the past messages and mails of each company and has them analyzed under several
conditions. It reads the app's database once, to copy what it needs; the saved analyses are not touched and nothing is sent to
a company. Only `run --go` calls the AI (it gets the texts of the messages and mails, as a normal analysis does).

Usage, in the backend folder:
  python -m app.eval_compare plan       copies the data, fixes the points in time, prints the calls and tokens to expect
  python -m app.eval_compare run --go   does the AI calls; run it again to go on where it stopped (--companies 3: a pilot)
  python -m app.eval_compare label      writes label.html, the page the to-dos are judged on, without saying who found them
  python -m app.eval_compare score      prints and saves the results (with labels-*.json in the folder: precision and recall)

Conditions (the prompt, the model and the clock are the same):
- incremental: messages + mails, only what is new is read and the saved analysis is updated (what the app does)
- full:        messages + mails, everything is read again at each point
- mail / message: as incremental, but with one channel only
- no_resolve:  worked out from incremental without further calls: the to-dos it resolved stay on the list

A company's timeline is cut into at most --steps points in time. At each one the analysis sees what had arrived by then, and
"today" is that day. What the app knows besides (日程, エントリーシート, the state of the offer) has no history that could be
replayed, so it is left out for every condition; what the user answered is in the messages and mails themselves.

The folder (data/eval/compare, which git ignores) holds real messages and mails: do not pass it on.
"""
import argparse
import csv
import json
import random
import sqlite3
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import HTTPException

from . import analyze
from .database import DB_PATH, OUTBOX_TABLE, SCHEMA, connect, get_settings

CONDITIONS = {  # condition -> (the channels it reads, whether it reads everything again at each point)
    "incremental": (("message", "mail"), False),
    "full": (("message", "mail"), True),
    "mail": (("mail",), False),
    "message": (("message",), False),
}
LISTS = (*CONDITIONS, "no_resolve")  # what is judged
TABLES = {"message": "messages", "mail": "emails"}
COPIED = ("offers", "messages", "emails", "schedules", "es_versions", "outbox", "settings", "message_analyses")
SEED = 20261215  # the order of the companies, the points that are judged and the order on the page
MAX_RUNS = 5  # analyses at one point: an incremental one reads a limited amount and leaves the rest to the next
# $ per million tokens (input, output) at peak hours; https://api-docs.deepseek.com/quick_start/pricing on 2026-12-15
PRICES = {"deepseek-flash": (0.3, 1.2), "deepseek-v4-pro": (1.32, 3.96)}
OUTPUT_GUESS = 3000  # tokens of an answer with its reasoning, until there are real ones to go by
BOOTSTRAP = 2000


# ---------- the clock and the AI of a replay ----------

_local = threading.local()


class ReplayClock(datetime):
    """Stands in for datetime in analyze.py: now() is the point in time the thread is replaying."""

    @classmethod
    def now(cls, tz=None):
        return _local.now


def install(provider: str, model: str, chat=None) -> None:
    """Makes analyze.py, in this process only, use the replayed time and the AI of the experiment."""
    real = chat or analyze._chat

    def call_ai(messages, model, temperature=0.3, call=None):
        call["provider"] = provider
        return real(messages, model, temperature, call=call)

    analyze.datetime = ReplayClock
    analyze.now_iso = lambda: _local.now.isoformat(timespec="seconds")
    analyze.model_name = lambda: model
    analyze._chat = call_ai


# ---------- the data ----------

def insert(db: sqlite3.Connection, table: str, rows: list[dict]) -> None:
    for r in rows:
        db.execute(f"INSERT INTO {table} ({', '.join(r)}) VALUES ({', '.join('?' * len(r))})", tuple(r.values()))


def copy_data(path: Path) -> None:
    """What the replays need, in a database of its own: the companies, their messages and mails, the user's mail address
    (which mails are the user's own). No password, key, state or note."""
    src, db = connect(), sqlite3.connect(path)
    try:
        for table in COPIED:
            db.execute(src.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone()[0])
        db.executescript(OUTBOX_TABLE + SCHEMA)  # analysis_runs, when the app has not made it yet
        insert(db, "offers", [{**dict(o), "updated_at": o["created_at"]} for o in src.execute("SELECT id, company, position, created_at FROM offers")])
        for table, where in (("messages", ""), ("emails", "WHERE offer_id IS NOT NULL AND excluded = 0")):
            rows = [dict(r) for r in src.execute(f"SELECT * FROM {table} {where}")]
            insert(db, table, [r for r in rows if analyze.sent_day(r["sent_at"])])  # without a date it has no place in time
        insert(db, "settings", [{"key": "login_gmail_email", "value": json.dumps(analyze.get_login(src, "gmail").get("email") or "")}])
        db.commit()
    finally:
        db.close()
        src.close()


def open_data(folder: Path) -> sqlite3.Connection:
    db = sqlite3.connect(f"{(folder / 'data.db').resolve().as_uri()}?mode=ro", uri=True, check_same_thread=False)
    db.row_factory = sqlite3.Row
    return db


def timeline(db: sqlite3.Connection, offer_id: int) -> list[tuple[str, dict]]:
    items = [(s, dict(r)) for s, t in TABLES.items() for r in db.execute(f"SELECT * FROM {t} WHERE offer_id = ?", (offer_id,))]
    return sorted(items, key=lambda it: (it[1]["sent_at"], it[0], it[1]["id"]))


def cut_points(items: list[tuple[str, dict]], steps: int) -> list[str]:
    """The points in time of a company: the last item of a day each, at most steps of them, with about as many items between
    them; the last one is the end of the timeline."""
    ends = {r["sent_at"][:10]: (r["sent_at"], n) for n, (_, r) in enumerate(items, 1)}  # day -> (its last item, items until then)
    days = list(ends.values())
    if len(days) <= steps:
        return [at for at, _ in days]
    chosen = []
    for k in range(1, steps):
        left = [d for d in days if not chosen or d[1] > chosen[-1][1]]
        left = left[:len(left) - (steps - k)]  # leaves a day for each of the points to come
        chosen.append(min(left, key=lambda d: abs(d[1] - len(items) * k / steps)))
    return [at for at, _ in (*chosen, days[-1])]


def prepare(folder: Path, args) -> dict:
    """The plan of the experiment; made by the first command and then kept, so every later call belongs to the same one."""
    path = folder / "plan.json"
    if path.exists():
        plan = json.loads(path.read_text("utf-8"))
        changed = [k for k in ("provider", "model", "lang", "steps") if getattr(args, k) is not None and getattr(args, k) != plan[k]]
        if plan["prompt"] != analyze.PROMPT_HASH:
            changed.append("prompt")
        if changed:
            sys.exit(f"{path} was made with another {', '.join(changed)}: use another folder (--out), results must not be mixed.")
        return plan
    if args.command != "plan":
        sys.exit("There is no plan yet: start with `plan`.")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "data.db").unlink(missing_ok=True)  # left by a plan that was not finished
    copy_data(folder / "data.db")
    provider, steps = args.provider or "deepseek", args.steps or 8
    db = connect()
    try:
        model = args.model or get_settings(db)[f"{provider}_model"]
    finally:
        db.close()
    data = open_data(folder)
    try:
        companies = []
        for (offer_id,) in data.execute("SELECT id FROM offers ORDER BY id").fetchall():
            items = timeline(data, offer_id)
            if {s for s, _ in items} == set(TABLES):  # one that writes on one channel only cannot tell the conditions apart
                companies.append({"offer_id": offer_id, "points": cut_points(items, steps)})
    finally:
        data.close()
    random.Random(SEED).shuffle(companies)
    plan = {"provider": provider, "model": model, "lang": args.lang or "zh", "steps": steps, "prompt": analyze.PROMPT_HASH, "companies": companies}
    path.write_text(json.dumps(plan, ensure_ascii=False, indent=1), "utf-8")
    return plan


# ---------- the replay ----------

_data_lock = threading.Lock()  # the copied data is shared by the replays


def replay(data: sqlite3.Connection, company: dict, condition: str, done: list[dict], lang: str, save) -> None:
    """One company under one condition, point after point; done = the points an earlier run has (they are not analyzed again).
    save gets a record per point. Stops at an analysis that fails: the points after it build on it."""
    channels, full = CONDITIONS[condition]
    offer_id = company["offer_id"]
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        with _data_lock:
            data.backup(db)
        items = timeline(db, offer_id)
        for table in TABLES.values():
            db.execute(f"DELETE FROM {table}")
        offer = db.execute("SELECT * FROM offers WHERE id = ?", (offer_id,)).fetchone()
        before = ""
        for step, at in enumerate(company["points"]):
            for source, row in items:
                if source in channels and before < row["sent_at"] <= at:
                    insert(db, TABLES[source], [row])
            before = at
            _local.now = datetime.fromisoformat(at[:19]).replace(tzinfo=None) + timedelta(minutes=1)
            if step < len(done):
                if done[step]["analysis"]:
                    analyze.save_analysis(db, offer_id, done[step]["analysis"])
                continue
            error = None
            try:
                for _ in range(1 if full else MAX_RUNS):
                    content = analyze.analyze_offer(db, offer, lang, full)
                    if content is None:
                        break
                    analyze.save_analysis(db, offer_id, content)
            except HTTPException as e:
                if e.detail["code"] != "analyze.no_items":  # nothing on this channel yet: an empty list, not a failure
                    error = e.detail
            runs = [dict(r) for r in db.execute("SELECT mode, ok, seconds, usage, changes FROM analysis_runs ORDER BY id")]
            db.execute("DELETE FROM analysis_runs")
            saved = analyze.get_analysis(db, offer_id)
            save({"offer_id": offer_id, "condition": condition, "step": step, "at": at, "error": error,
                  "calls": [{**r, "usage": json.loads(r["usage"] or "null"), "changes": json.loads(r["changes"] or "null")} for r in runs],
                  # the マイページ login is no part of the comparison: it does not go into the file
                  "analysis": {**analyze.stored(saved), "mypage": None, "digests": {}} if saved else None})
            if error:
                return
    finally:
        db.close()


def read_records(folder: Path) -> tuple[dict[tuple[int, str], list[dict]], list[dict]]:
    """(company, condition) -> its finished points in order, and the points that failed."""
    done, failed = {}, []
    path = folder / "runs.jsonl"
    for line in path.read_text("utf-8").split("\n") if path.exists() else ():
        try:
            r = json.loads(line)
        except ValueError:  # the line that was being written when the run was stopped
            continue
        if r["error"]:
            failed.append(r)
        elif len(points := done.setdefault((r["offer_id"], r["condition"]), [])) == r["step"]:
            points.append(r)
    return done, failed


def run(folder: Path, plan: dict, companies: int | None, workers: int) -> None:
    done, _ = read_records(folder)
    jobs = [(c, condition) for c in plan["companies"][:companies] for condition in CONDITIONS
            if len(done.get((c["offer_id"], condition), [])) < len(c["points"])]
    path = folder / "runs.jsonl"
    if path.exists() and not path.read_bytes().endswith(b"\n"):  # stopped in the middle of a line
        with path.open("a", encoding="utf-8") as f:
            f.write("\n")
    lock, failures, finished = threading.Lock(), [], 0
    data = open_data(folder)

    def save(record: dict) -> None:
        with lock, path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            if record["error"]:
                failures.append(record)

    def one(job) -> None:
        nonlocal finished
        company, condition = job
        replay(data, company, condition, done.get((company["offer_id"], condition), []), plan["lang"], save)
        with lock:
            finished += 1
            print(f"{finished}/{len(jobs)} C{company['offer_id']:03d} {condition}", flush=True)

    try:
        with ThreadPoolExecutor(workers) as pool:
            list(pool.map(one, jobs))
    finally:
        data.close()
    if failures:
        codes = sorted({f"{r['error']['code']} {r['error'].get('params', {})}" for r in failures})
        print(f"{len(failures)} replays stopped at an error; run the command again to go on:\n  " + "\n  ".join(codes))


# ---------- what it will take ----------

def tokens_of(text: str) -> float:
    """About: 0.6 token per Chinese / Japanese character and 0.3 per other one (DeepSeek's rule of thumb)."""
    wide = sum(ord(c) > 0x2E7F for c in text)
    return wide * 0.6 + (len(text) - wide) * 0.3


def estimate(folder: Path, plan: dict, companies: int | None) -> None:
    """Goes through the whole replay with an AI that answers at once, and counts what it would have been sent."""
    sizes = {c: [] for c in CONDITIONS}
    condition = ""

    def count(messages, model, temperature=0.3, call=None):
        sizes[condition].append(sum(tokens_of(m["content"]) for m in messages))
        # a to-do more each time: the earlier ones are part of what an incremental analysis is sent
        return {"summary": "概" * 60, "waiting": ["等" * 20], "actions": [{"title": f"{len(sizes[condition])}{'题' * 12}", "detail": "说" * 60}]}

    install(plan["provider"], plan["model"], count)
    chosen = plan["companies"][:companies]
    data = open_data(folder)
    try:
        for company in chosen:
            for condition in CONDITIONS:
                replay(data, company, condition, [], plan["lang"], lambda record: None)
    finally:
        data.close()
    done, _ = read_records(folder)
    used = [x["usage"] for points in done.values() for r in points for x in r["calls"] if x["usage"]]
    answer = sum(u["completion_tokens"] for u in used) / len(used) if used else OUTPUT_GUESS
    calls, total = sum(map(len, sizes.values())), sum(map(sum, sizes.values()))
    print(f"{plan['provider']} / {plan['model']}, answers in {plan['lang']}; {len(chosen)} companies, {sum(len(c['points']) for c in chosen)} points in time")
    for name, s in sizes.items():
        print(f"  {name:12} {len(s):5} calls, about {sum(s) / 1e6:.2f} M input tokens")
    print(f"  {'together':12} {calls:5} calls, about {total / 1e6:.2f} M input and {calls * answer / 1e6:.2f} M output tokens"
          f" ({answer:.0f} per answer, {'as measured so far' if used else 'a guess'})")
    if plan["provider"] == "deepseek" and plan["model"] in PRICES:
        price = PRICES[plan["model"]]
        print(f"  about ${(total * price[0] + calls * answer * price[1]) / 1e6:.2f} at the peak price, half of it off-peak")
    print("This is the whole experiment, with the calls already made." if done else "Nothing was sent to the AI.")


# ---------- judging ----------

def lists_at(done: dict, offer_id: int, step: int) -> dict[str, list[dict]]:
    """The to-dos of each condition at a point in time."""
    out = {c: (done[offer_id, c][step]["analysis"] or {"actions": []})["actions"] for c in CONDITIONS}
    mine = done[offer_id, "incremental"][step]["analysis"]
    kept = list(out["incremental"])
    for r in mine["resolved"] if mine else ():
        # one may have been resolved, listed again and resolved again: once is enough
        if r["type"] == "action" and not any(analyze.same_action(k, r["item"]) for k in kept):
            kept.append(r["item"])
    return {**out, "no_resolve": kept}


def finished_companies(plan: dict, done: dict) -> list[dict]:
    return [c for c in plan["companies"] if all(len(done.get((c["offer_id"], k), [])) == len(c["points"]) for k in CONDITIONS)]


def make_labels(folder: Path, plan: dict, per_company: int) -> None:
    """label.html: the points that are judged (the end of each company's timeline and others drawn at random), each with what
    had been written by then and the to-dos of all conditions together, in random order. pool.json: which condition listed what."""
    done, _ = read_records(folder)
    companies = finished_companies(plan, done)
    if not companies:
        sys.exit("No company is finished under every condition yet: `run --go` first.")
    if list(folder.glob("labels-*.json")):
        sys.exit("There are labels already; a new page would not fit them. Move labels-*.json away first.")
    data = open_data(folder)
    mine = (analyze.get_login(data, "gmail").get("email") or "").strip().lower()
    pool, pages = {}, []
    for c in companies:
        rng = random.Random(f"{SEED}-{c['offer_id']}")  # its own: the choice does not depend on which companies are finished
        last = len(c["points"]) - 1
        for step in sorted([*rng.sample(range(last), min(per_company - 1, last)), last]):
            entries = []
            for condition, actions in lists_at(done, c["offer_id"], step).items():
                for a in actions:
                    # worded the same or from the same place, and due at the same time: one judgement holds for both
                    entry = next((e for e in entries if e["item"]["due"] == a["due"] and analyze.same_action(e["item"], a)), None)
                    if entry is None:
                        entries.append(entry := {"item": a, "by": []})
                    entry["by"].append(condition)
            rng.shuffle(entries)
            key, at = f"C{c['offer_id']:03d}-{step + 1}", c["points"][step]
            pool[key] = [e["by"] for e in entries]
            pages.append({"key": key, "at": at[:16].replace("T", " "), "thread": [
                {"ref": f"{s}:{r['id']}", "kind": s, "at": r["sent_at"][:16].replace("T", " "),
                 "who": r["sender"] if s == "message" else f"{r['sender_name']} <{r['sender_addr']}>",
                 "mine": r["direction"] == "out" if s == "message" else bool(mine) and r["sender_addr"] == mine,
                 "subject": r["subject"] if s == "mail" else "", "body": r["body"] or ""}
                for s, r in timeline(data, c["offer_id"]) if r["sent_at"] <= at],
                "items": [{"title": e["item"]["title"], "detail": e["item"]["detail"], "due": e["item"]["due"],
                           "ref": f"{e['item']['source']}:{e['item']['ref_id']}" if e["item"]["source"] else ""} for e in entries]})
    data.close()
    random.Random(SEED).shuffle(pages)
    (folder / "pool.json").write_text(json.dumps(pool, ensure_ascii=False), "utf-8")
    page = Path(__file__).with_name("eval_label.html").read_text("utf-8")
    (folder / "label.html").write_text(page.replace("/*PAGES*/[]", json.dumps(pages, ensure_ascii=False).replace("<", "\\u003c")), "utf-8")
    print(f"{len(pages)} points of {len(companies)} companies, {sum(len(p['items']) for p in pages)} to-dos to judge\n-> {folder / 'label.html'}")


# ---------- the results ----------

def judged(pool: dict, labels: dict) -> list[dict]:
    """What one person's labels say about each condition, per point that is judged completely."""
    out = []
    for key, entries in pool.items():
        page = labels.get(key)
        if not page or not page.get("finished"):
            continue
        marks = page["items"]
        # the to-dos that are the same thing share the one that was judged (the page allows no chains)
        root = [i if m.get("same") is None else m["same"] for i, m in enumerate(marks)]
        verdict = [marks[r]["verdict"] for r in root]
        wanted = len({r for r, v in zip(root, verdict) if v == "open"}) + int(page.get("missed") or 0)
        row = {"company": key.split("-")[0], "key": key, "verdicts": verdict}
        for c in LISTS:
            mine = [i for i, by in enumerate(entries) for b in by if b == c]
            right = [i for i in mine if verdict[i] == "open"]
            hit = len({root[i] for i in right})
            row[c] = {"listed": len(mine), "hit": hit, "wanted": wanted, "right": len(right), "double": len(right) - hit,
                      "stale": sum(verdict[i] == "settled" for i in mine), "wrong": sum(verdict[i] == "wrong" for i in mine),
                      "due_wrong": sum(bool(marks[i].get("due_wrong")) for i in right)}
        out.append(row)
    return out


def ratio(a: float, b: float) -> float | None:
    return a / b if b else None


def measures(rows: list[dict], c: str) -> dict[str, float | None]:
    """precision = different open things listed / to-dos listed; recall = the same / all open things known (found by any
    condition or counted as missed by the judge); stale, wrong, double = the shares of the list that make up the rest."""
    n = {k: sum(r[c][k] for r in rows) for k in rows[0][c]}
    p, r = ratio(n["hit"], n["listed"]), ratio(n["hit"], n["wanted"])
    f1 = None if p is None or r is None else 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": p, "recall": r, "f1": f1, "stale": ratio(n["stale"], n["listed"]), "wrong": ratio(n["wrong"], n["listed"]),
            "double": ratio(n["double"], n["listed"]), "due_wrong": ratio(n["due_wrong"], n["right"])}


def interval(values: list[float | None]) -> tuple[float, float] | None:
    v = sorted(x for x in values if x is not None)
    return (v[int(len(v) * 0.025)], v[min(len(v) - 1, int(len(v) * 0.975))]) if v else None


def with_intervals(rows: list[dict]) -> list[dict]:
    """The measures of each condition with 95% bootstrap intervals, and the interval of incremental minus the condition.
    Companies are drawn, not points: the points of one company are not independent."""
    by_company = {}
    for r in rows:
        by_company.setdefault(r["company"], []).append(r)
    rng, names = random.Random(SEED), sorted(by_company)
    draws = [[r for n in rng.choices(names, k=len(names)) for r in by_company[n]] for _ in range(BOOTSTRAP)]
    sampled = {c: [measures(d, c) for d in draws] for c in LISTS}
    out = []
    for c in LISTS:
        for m, value in measures(rows, c).items():
            diff = [a[m] - b[m] for a, b in zip(sampled["incremental"], sampled[c]) if a[m] is not None and b[m] is not None]
            out.append({"condition": c, "measure": m, "value": value, "ci": interval([s[m] for s in sampled[c]]),
                        "diff": interval(diff) if c != "incremental" else None})
    return out


def kappa(a: list[str], b: list[str]) -> float | None:
    if not a:
        return None
    agree = sum(x == y for x, y in zip(a, b)) / len(a)
    chance = sum(a.count(k) * b.count(k) for k in set(a)) / len(a) ** 2
    return 1.0 if chance == 1 else (agree - chance) / (1 - chance)


def costs(companies: list[dict], done: dict, failed: list[dict]) -> list[dict]:
    """What needs no judging: calls, tokens, seconds, quotes, and how the lists changed from one point to the next.
    gone = a to-do that is not on the next list, neither by its id nor worded the same or from the same place: a 已完成 mark
    on it would be lost; gone_unexplained = the run gave no reason for it."""
    out = []
    ids = {c["offer_id"] for c in companies}
    for condition in CONDITIONS:
        replays = [done[i, condition] for i in sorted(ids)]
        points = sum(map(len, replays))
        calls = [x for p in replays for r in p for x in r["calls"] if x["ok"]]
        usage = [x["usage"] for x in calls if x["usage"]]
        read, written = (sum(u[k] or 0 for u in usage) for k in ("prompt_tokens", "completion_tokens"))
        todos = {(i, a["id"]): a for i, p in enumerate(replays) for r in p if r["analysis"] for a in r["analysis"]["actions"]}
        quotes = [a["quote_ok"] for a in todos.values() if a.get("quote_ok") is not None]
        carried = gone = unexplained = 0
        for p in replays:
            for old, new in zip(p, p[1:]):
                if not old["analysis"]:
                    continue
                told = {x["id"] for call in new["calls"] for x in (call["changes"] or {}).get("resolved", [])}
                lost = [a for a in old["analysis"]["actions"]
                        if not any(a["id"] == b["id"] or analyze.same_action(a, b) for b in new["analysis"]["actions"])]
                carried += len(old["analysis"]["actions"])
                gone += len(lost)
                unexplained += sum(a["id"] not in told for a in lost)
        out.append({"condition": condition, "points": points, "calls": len(calls),
                    "failed": sum(r["condition"] == condition and r["offer_id"] in ids for r in failed),
                    "input_tokens": read, "output_tokens": written, "tokens_per_point": round((read + written) / points),
                    "seconds_per_call": round(sum(x["seconds"] or 0 for x in calls) / len(calls), 1) if calls else None,
                    "todos_per_point": round(sum(len(r["analysis"]["actions"]) for p in replays for r in p if r["analysis"]) / points, 2),
                    "quotes": len(quotes), "quotes_found": sum(quotes), "todos_before": carried, "gone": gone, "gone_unexplained": unexplained})
    return out


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as f:  # the BOM: Excel reads it as UTF-8
        out = csv.DictWriter(f, list(rows[0]))
        out.writeheader()
        out.writerows(rows)


def range_text(ci: tuple[float, float] | None, sign: str = "") -> str:
    return f"[{ci[0]:{sign}.3f}, {ci[1]:{sign}.3f}]" if ci else ""


def score(folder: Path, plan: dict) -> None:
    done, failed = read_records(folder)
    companies = finished_companies(plan, done)
    if not companies:
        sys.exit("No company is finished under every condition yet: `run --go` first.")
    print(f"{len(companies)} of {len(plan['companies'])} companies are finished under every condition; only these count.\n")
    table = costs(companies, done, failed)
    write_csv(folder / "costs.csv", table)
    for k in table[0]:
        print(f"  {k:18}" + "".join(f"{str(r[k]):>13}" for r in table))
    files = sorted(folder.glob("labels-*.json"))
    if not files:
        print("\nNo labels yet: `label`, judge the to-dos on the page, and put the file it saves into this folder.")
        return
    pool = json.loads((folder / "pool.json").read_text("utf-8"))
    results, people = [], {}
    for f in files:
        who = f.stem[len("labels-"):]
        rows = people[who] = judged(pool, json.loads(f.read_text("utf-8-sig")))
        print(f"\n{who}: {len(rows)} of {len(pool)} points judged\n  {'condition':12} {'measure':10} value  95% interval    incremental minus this")
        for r in with_intervals(rows) if rows else ():
            value = "    -" if r["value"] is None else f"{r['value']:.3f}"
            print(f"  {r['condition']:12} {r['measure']:10} {value}  {range_text(r['ci']):15} {range_text(r['diff'], '+')}")
            results.append({"judge": who, "condition": r["condition"], "measure": r["measure"], "value": r["value"],
                            **{f"{k}_{end}": r[k][i] if r[k] else None for k in ("ci", "diff") for i, end in enumerate(("low", "high"))}})
    if results:
        write_csv(folder / "scores.csv", results)
    names = list(people)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            theirs = {r["key"]: r["verdicts"] for r in people[b]}
            pairs = [pair for r in people[a] if r["key"] in theirs for pair in zip(r["verdicts"], theirs[r["key"]])]
            k = kappa([x for x, _ in pairs], [y for _, y in pairs])
            print(f"\n{a} / {b}: {len(pairs)} to-dos judged by both, Cohen's kappa " + ("-" if k is None else f"{k:.2f}"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Comparison experiment of the AI analysis (see the top of eval_compare.py)")
    parser.add_argument("command", choices=("plan", "run", "label", "score"))
    parser.add_argument("--out", type=Path, default=DB_PATH.parent / "eval" / "compare", help="the folder of the experiment")
    parser.add_argument("--provider", choices=("deepseek", "chatgpt", "qwen"), help="plan: the AI (default deepseek)")
    parser.add_argument("--model", help="plan: its model (default: the one on the settings page)")
    parser.add_argument("--lang", choices=("zh", "ja", "en"), help="plan: the language of the to-dos (default zh)")
    parser.add_argument("--steps", type=int, help="plan: points in time per company, at most (default 8)")
    parser.add_argument("--companies", type=int, help="plan, run: only the first N companies (their order is random but fixed)")
    parser.add_argument("--workers", type=int, default=6, help="run: replays at the same time")
    parser.add_argument("--per-company", type=int, default=2, help="label: points judged per company")
    parser.add_argument("--go", action="store_true", help="run: really call the AI")
    args = parser.parse_args()
    plan = prepare(args.out, args)
    if args.command == "label":
        make_labels(args.out, plan, args.per_company)
    elif args.command == "score":
        score(args.out, plan)
    elif args.command == "run" and args.go:
        install(plan["provider"], plan["model"])
        run(args.out, plan, args.companies, args.workers)
    else:
        estimate(args.out, plan, args.companies)
        if args.command == "run":
            print("Add --go to do it.")


if __name__ == "__main__":
    main()
