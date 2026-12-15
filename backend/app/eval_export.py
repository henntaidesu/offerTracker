"""Exports the recorded runs of the AI 分析 (analysis_runs) for an evaluation. Reads the database only, sends nothing anywhere.

Usage, in the backend folder:  python -m app.eval_export [output folder]     (default: data/eval, which git ignores)

- runs.csv: one row per run: mode, model, prompt, how much was read, tokens, seconds, how many items were added / repeated / resolved.
- items.csv: one row per to-do / 日程 a run added or resolved, with its basis; the columns correct / comment are empty, to be filled
  in by whoever judges it.
- a summary is printed.

Companies are numbered (C001 …) instead of named, but titles, reasons and quotes come from real messages and may name people or
companies: go over them before passing the files on.
"""
import csv
import json
import sys
from pathlib import Path

from .database import DB_PATH, connect

RUN_COLUMNS = ["run", "company", "started_at", "mode", "model", "lang", "prompt", "ok", "error", "seconds", "messages", "mails",
               "prompt_tokens", "completion_tokens", "added", "repeated", "resolved", "unknown_resolved"]
ITEM_COLUMNS = ["run", "company", "change", "type", "item_id", "title", "kind", "when", "source", "ref_id", "quote", "quote_ok", "reason",
                "restored", "correct", "comment"]


def item_row(item: dict, kind: str) -> dict:
    return {"type": kind, "item_id": item["id"], "title": item["title"], "kind": item.get("kind") or item.get("type"),
            "when": item.get("due") if kind == "action" else item.get("start_at"), "source": item["source"], "ref_id": item["ref_id"],
            "quote": item.get("quote") or "", "quote_ok": item.get("quote_ok")}


def collect(db) -> tuple[list[dict], list[dict]]:
    runs, items = [], []
    for r in db.execute("SELECT * FROM analysis_runs ORDER BY id"):
        company = f"C{r['offer_id']:03d}"
        read, usage = json.loads(r["input"]), json.loads(r["usage"] or "{}")
        changes = json.loads(r["changes"] or "{}")
        runs.append({"run": r["id"], "company": company, **{k: r[k] for k in ("started_at", "mode", "model", "lang", "prompt", "ok", "seconds")},
                     "error": json.loads(r["error"])["code"] if r["error"] else "",
                     "messages": len(read.get("message", [])), "mails": len(read.get("mail", [])),
                     "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"),
                     "added": len(changes.get("added", [])), "repeated": changes.get("repeated", 0),
                     "resolved": len(changes.get("resolved", [])), "unknown_resolved": len(changes.get("unknown", []))})
        after, added = json.loads(r["after"] or "{}"), set(changes.get("added", []))
        for key, kind in (("actions", "action"), ("schedules", "schedule")):
            items += [{"run": r["id"], "company": company, "change": "added", **item_row(x, kind)} for x in after.get(key, []) if x["id"] in added]
        for x in changes.get("resolved", []):
            # source / ref_id here = the message or mail that settled it, not the one it came from
            items.append({"run": r["id"], "company": company, "change": "resolved", **item_row(x["item"], x["type"]), "source": x["source"],
                          "ref_id": x["ref_id"], "reason": x["reason"], "restored": x.get("restored_at", "")})
    return runs, items


def write(path: Path, columns: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as f:  # the BOM: Excel reads it as UTF-8
        out = csv.DictWriter(f, columns)
        out.writeheader()
        out.writerows(rows)


def main() -> None:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else DB_PATH.parent / "eval"
    db = connect()
    try:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'analysis_runs'").fetchone():
            sys.exit("No runs are recorded yet: start the app once, then run an AI analysis.")
        runs, items = collect(db)
    finally:
        db.close()
    folder.mkdir(parents=True, exist_ok=True)
    write(folder / "runs.csv", RUN_COLUMNS, runs)
    write(folder / "items.csv", ITEM_COLUMNS, items)
    added, gone = ([x for x in items if x["change"] == c] for c in ("added", "resolved"))
    for mode in ("first", "incremental", "full"):
        mine = [r for r in runs if r["mode"] == mode and r["ok"]]
        tokens = [r["prompt_tokens"] for r in mine if r["prompt_tokens"]]
        print(f"{mode}: {len(mine)} runs" + (f", {sum(tokens) / len(tokens):.0f} prompt tokens on average" if tokens else ""))
    print(f"failed: {sum(not r['ok'] for r in runs)} runs")
    print(f"added: {len(added)} items, {sum(x['quote_ok'] is True for x in added)} with a quote found in the original,"
          f" {sum(x['quote_ok'] is False for x in added)} with one that is not there, {sum(x['quote_ok'] is None for x in added)} without")
    print(f"resolved: {len(gone)} items, {sum(bool(x['restored']) for x in gone)} taken back by the user")
    print(f"-> {folder}")


if __name__ == "__main__":
    main()
