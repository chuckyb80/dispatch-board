#!/usr/bin/env python3
"""dispatch-board: turn a markdown team task board into a one-page dispatch board.

Usage:  python build.py path/to/handoff-tasks.md [out.html]

Reads the board (sections: Today, Waiting on <owner>, Backlog, Ideas inbox, Done),
plus crew.json (who is on the team, the goal, the daily run sheet) from this folder,
and writes one self-contained HTML page. No network, no dependencies.
"""
import hashlib
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
OWNER = ""  # lowercased name of the "owner" lane, set from crew.json


def clean(s):
    s = re.sub(r"\*\*|`|~~", "", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def short(s, n=96):
    s = clean(s)
    s = re.sub(r"^\((day \d+|carried[^)]*|in progress[^)]*)\)\s*", "", s, flags=re.I)
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0].rstrip(",;:.")
    return cut + "…"


def lane_of(owner, lanes):
    o = clean(owner).lower()
    if OWNER and o.startswith(OWNER):
        return "owner"
    for key, words in lanes:
        if any(w in o for w in words):
            return key
    return "chats"


def sections(text):
    out, name, buf = {}, None, []
    for line in text.split("\n"):
        if line.startswith("## "):
            if name:
                out[name] = buf
            name, buf = line[3:].strip(), []
        elif name:
            buf.append(line)
    if name:
        out[name] = buf
    return out


def find(secs, prefix):
    for k, v in secs.items():
        if k.lower().startswith(prefix.lower()):
            return k, v
    return prefix, []


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def goal_from_board(text, crew):
    """Overlay the board's own "## The goal" section on crew.json's goal, so the page
    never shows an older goal state than the board. Anything it can't read keeps the crew.json value."""
    _, rows = find(sections(text), "The goal")
    goal = crew.get("goal")
    if not rows or not goal:
        return
    for line in rows:
        m = re.match(r"^\*\*(.+?)\*\*", line.strip())
        if m:
            goal["line"] = clean(m.group(1))
            break
    for line in rows:
        m = re.match(r"^- \*\*(.+?):?\*\*:?\s*(.*)", line)
        if not m:
            continue
        head, body = clean(m.group(1)).rstrip(":"), clean(m.group(2))
        name, _, what = head.partition(",")
        state, _, gate = body.partition(" Gate: ")
        for tr in goal.get("tracks", []):
            if tr.get("name", "").lower() == name.strip().lower():
                if what.strip():
                    tr["what"] = what.strip()
                if state.strip():
                    tr["state"] = state.strip()
                if gate.strip():
                    tr["gate"] = gate.strip()
    goal["from_board"] = True


def parse(text, crew):
    global OWNER
    OWNER = next((l["name"].lower() for l in crew["lanes"] if l["id"] == "owner"), "")
    lanes = [(l["id"], l.get("match", [])) for l in crew["lanes"] if l.get("match")]
    secs = sections(text)
    m = re.search(r'^updated:\s*"?([^"\n]+)"?', text, re.M)
    data = {"board_date": m.group(1).strip() if m else "", "today": [], "waiting": [],
            "backlog": [], "queue": [], "ideas": 0, "done_today": {}, "done_total": 0}

    name, rows = find(secs, "Today")
    data["today_label"] = name
    for line in rows:
        if re.match(r"^\| T-\d+", line):
            c = cells(line)
            if len(c) >= 4:
                dm = re.search(r"\(day (\d+)\)", clean(c[2])[:60])
                data["today"].append({"id": c[0], "owner": clean(c[1]), "lane": lane_of(c[1], lanes),
                                      "days": int(dm.group(1)) if dm else 1,
                                      "title": short(c[2]), "full": clean(c[2])[:700],
                                      "done_when": clean(c[3])[:400]})

    _, rows = find(secs, "Waiting on")
    for line in rows:
        mm = re.match(r"^(\d+)\.\s+(.*)", line)
        if not mm:
            continue
        body = mm.group(2)
        b = re.match(r"\*\*(.+?)\*\*", body)
        head = clean(b.group(1)) if b else short(body, 70)
        tag = ""
        t = re.search(r"\(([^)]*)\)[:.]?\s*$", head)
        if t and re.search(r"risk|min\b|low|money|optional|decide|needs you", t.group(1), re.I):
            tag, head = t.group(1), head[:t.start()].strip()
        head = short(head.rstrip(":."), 84)
        rest = clean(body[b.end():] if b else "")
        key = "w-" + hashlib.sha1(re.sub(r"\W+", "", head.lower()).encode("utf-8")).hexdigest()[:8]
        data["waiting"].append({"n": int(mm.group(1)), "key": key, "title": head, "tag": tag,
                                "risk": "risk" in tag.lower(), "full": rest[:600]})

    _, rows = find(secs, "Backlog")
    for line in rows:
        if re.match(r"^\| T-\d+", line):
            c = cells(line)
            if len(c) < 5:
                continue
            if re.search(r"\bDone (Nov|Oct|Dec|Jan)", c[2]) or re.match(r"\W*Done\b", clean(c[3])):
                continue  # finished rows that are still listed in the backlog
            pm = re.match(r"\d", c[1])
            data["backlog"].append({"id": c[0], "p": int(pm.group(0)) if pm else 3,
                                    "owner": short(c[2], 60), "lane": lane_of(c[2], lanes),
                                    "title": short(c[3]), "ok": clean(c[4]).lower().startswith("yes")})

    _, rows = find(secs, "Job numbers")
    for line in rows:
        mm = re.match(r"^- (\d+): \(reserved[^)]*\)\s*(.*)", line)
        if mm and re.search(r"Claude Code|nightly|batch item", line):
            data["queue"].append({"id": "Job " + mm.group(1), "title": short(mm.group(2), 90)})
    nf = re.search(r"Next free (?:\w+ )?job number: (\d+)", text)
    data["next_job"] = int(nf.group(1)) if nf else None

    _, rows = find(secs, "Ideas inbox")
    data["ideas"] = sum(1 for l in rows if l.startswith("- "))

    _, rows = find(secs, "Done")
    for line in rows:
        mm = re.match(r"^\| (\d{4}-\d{2}-\d{2})(?: \d{1,2}:\d{2})? \|", line)
        if not mm:
            continue
        data["done_total"] += 1
        if mm.group(1) == data["board_date"][:10]:
            c = cells(line)
            who = lane_of(c[2], lanes) if len(c) > 2 else "chats"
            data["done_today"][who] = data["done_today"].get(who, 0) + 1
    return data


def decisions_from_board(text):
    """Say what came of each Yes/No tap: read the board's Decisions log, the Done table and
    blocked backlog rows. Returns outcomes keyed by T-number and by title, plus the YES taps
    whose next step is the owner's own (shown at the top of the owner's row)."""
    secs = sections(text)
    norm = lambda s: re.sub(r"[^a-z0-9]+", "", clean(s).lower())[:40]
    m = re.search(r'^updated:\s*"?(\d{4}-\d{2}-\d{2})', text, re.M)
    try:
        cutoff = (datetime.strptime(m.group(1), "%Y-%m-%d") - timedelta(days=10)).strftime("%Y-%m-%d") if m else ""
    except ValueError:
        cutoff = ""

    def classify(note):
        n = note.lower()
        if re.search(r"stale|already done|no new action|no action", n):
            return "nothing to do"
        if re.search(r"own step|chuck runs|your step|sign-in is his|his own", n):
            return "your step"
        if re.search(r"\bdone\b|\bpaused\b", n):
            return "done"
        if re.search(r"confirm in chat|chat confirm", n):
            return "waiting for your word in chat"
        if re.search(r"safe work", n):
            return "OK'd for safe work"
        return "recorded"

    keys, titles, steps, confirmed = {}, {}, [], set()
    _, rows = find(secs, "Decisions log")
    for line in rows:  # newest first: the first line seen for an item is its latest
        mm = re.match(r"^- (\d{4}-\d{2}-\d{2})[^|]*\|\s*(YES|NO|CHAT)\s*\|\s*([^|]+?)\s*(?:\|\s*(.*))?$", line)
        if not mm:
            continue
        day, ans, what, note = mm.groups()
        note = re.sub(r"dispatch board click( \+ chat word)?[;:]?\s*|YES recorded;?\s*", "", note or "").strip(" ;:")
        if ans == "CHAT":
            confirmed.update(re.findall(r"T-\d+", what + " " + note))
            continue
        r = re.match(r"^(T-\d+|#\d+)\s+(.*)", clean(what))
        ref, title = (r.group(1), r.group(2)) if r else ("", clean(what))
        o = {"status": classify(note) if ans == "YES" else "you said no", "note": short(note, 90)}
        store, k = (keys, ref) if ref.startswith("T-") else (titles, norm(title))
        if k in store:
            continue
        store[k] = o
        if ans == "YES" and o["status"] == "your step" and day >= cutoff:
            steps.append({"ref": ref or "-", "title": short(title, 70), "note": o["note"]})

    for tid in confirmed:
        if keys.get(tid, {}).get("status") == "waiting for your word in chat":
            keys[tid] = {"status": "confirmed in chat", "note": ""}
    seen = set()
    _, rows = find(secs, "Done")
    for line in rows:  # newest first
        mm = re.match(r"^\| \d{4}-\d{2}-\d{2}(?: \d{1,2}:\d{2})? \| (T-\d+)( \(part\))? \|", line)
        if not mm or mm.group(1) not in keys or mm.group(1) in seen:
            continue
        seen.add(mm.group(1))
        c = cells(line)
        keys[mm.group(1)] = {"status": "part done" if mm.group(2) else "done", "note": short(c[3], 90) if len(c) > 3 else ""}
    _, rows = find(secs, "Backlog")
    for line in rows:
        if not re.match(r"^\| T-\d+", line):
            continue
        c = cells(line)
        if len(c) > 3 and c[0] in keys and "**Blocked" in c[3]:
            keys[c[0]] = {"status": "blocked", "note": short(re.sub(r"^\*\*Blocked[^*]*\*\*\s*", "", c[3]), 90)}
    steps = [s for s in steps if not s["ref"].startswith("T-") or keys.get(s["ref"], {}).get("status") == "your step"]
    return {"keys": keys, "titles": titles, "mysteps": steps[:8]}


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    board = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / "dist" / "index.html"
    crew = json.loads((HERE / "crew.json").read_text(encoding="utf-8"))
    text = board.read_text(encoding="utf-8").replace("\r\n", "\n")
    goal_from_board(text, crew)
    data = parse(text, crew)
    data["outcomes"] = decisions_from_board(text)
    data["crew"] = crew
    data["built"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data["board_mtime"] = datetime.fromtimestamp(board.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    page = (HERE / "template.html").read_text(encoding="utf-8")
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    assert "/*__DATA__*/null" in page
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page.replace("/*__DATA__*/null", blob), encoding="utf-8", newline="")
    print(f"today {len(data['today'])} | waiting {len(data['waiting'])} | backlog {len(data['backlog'])} "
          f"| queue {len(data['queue'])} | ideas {data['ideas']} | done today {sum(data['done_today'].values())} -> {out}")


if __name__ == "__main__":
    main()
