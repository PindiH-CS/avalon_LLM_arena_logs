"""Export LLM-arena runs (PA_dataset/llm_arena/runs) into this dataset repo, reformatted.

    python tools/export.py               # export, write only what changed
    python tools/export.py --check       # report what would change, write nothing
    python tools/export.py --prune       # also delete exported files whose source is gone
    python tools/export.py --commit      # then git commit here   (--push: commit and push)

Source folder, first found: --src, env ARENA_RUNS_DIR, "src" in config.local.json (not committed).
The source is only read. Each game's event log becomes one readable JSON file plus rows in per-run CSV tables;
per-call prompts are dropped (one example system prompt per role and condition is kept). Unfinished games,
STOP files and .npz files are skipped; local paths are removed. Seats are numbered from 1, as players saw them.
Output is deterministic, so re-running without new games changes nothing.
"""
import argparse, csv, gzip, io, json, os, re, subprocess, sys
from pathlib import Path

SCHEMA_VERSION = 2
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs"
EVIL = {"Assassin", "Morgana", "Mordred", "Oberon", "Minion"}
SUMMARY_KEYS = {"deal_id", "n", "roles", "players", "winner", "how", "results"}
SETTINGS = ("players", "roles", "model", "effort", "memory", "framing", "chat", "bot", "advice", "deal_seed")
STATUSES = ("experiment", "measurement", "test", "archived", "unlabelled")
TABLES = {
    "proposals": ["condition", "game_id", "mission", "proposal", "leader", "team_size", "team", "approve", "reject",
                  "approved"],
    "votes": ["condition", "game_id", "mission", "proposal", "seat", "role", "vote"],
    "chat": ["condition", "game_id", "phase", "mission", "proposal", "order", "seat", "role", "type", "to_seat",
             "text"],
    "missions": ["condition", "game_id", "mission", "team", "fails", "success", "fail_cards_by"],
    "decisions": ["condition", "game_id", "mission", "proposal", "seat", "role", "player", "kind", "action",
                  "fallback", "tries", "errors", "model", "input_tokens", "cache_read_tokens", "output_tokens",
                  "list_usd", "seconds", "notes"],
}
QUOTED = re.compile(r"«(.*)»", re.S)
TEAM_SIZE = re.compile(r"Team size: (\d+)")


def die(msg):
    sys.exit(f"export: {msg}")


def source(arg):
    src = arg or os.environ.get("ARENA_RUNS_DIR")
    local = ROOT / "config.local.json"
    if not src and local.exists():
        src = json.loads(local.read_text(encoding="utf-8")).get("src")
    if not src:
        die("no source folder: pass --src, set ARENA_RUNS_DIR, or copy config.example.json to config.local.json")
    src = Path(src).expanduser().resolve()
    if not src.is_dir():
        die(f"source folder not found: {src}")
    if ROOT == src or ROOT in src.parents or src in ROOT.parents:
        die("source and dataset folders must not contain each other")
    return src


class Scrub:
    """Removes absolute local paths: the source repo becomes 'PA_dataset', home folders become '~'."""
    def __init__(self, src):
        repo = src.parent.parent
        forms = {str(repo), str(repo).replace("\\", "/"), str(repo).replace("\\", "\\\\")}
        self.repo = re.compile("|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True)), re.I)
        self.home = re.compile(r"[A-Za-z]:(\\\\|\\|/)(Users|home)(\\\\|\\|/)[^\\/\"'\s]+|/(home|Users)/[^/\"'\s]+")

    def __call__(self, text):
        return self.home.sub("~", self.repo.sub("PA_dataset", text))


def git(args, cwd):
    try:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def conditions(run):
    if (run / "config.json").exists():
        return [("main", run)]
    return sorted((d.name, d) for d in run.iterdir() if (d / "config.json").exists())


def finished_games(folder):
    g = folder / "games"
    if not g.is_dir():
        return []
    return [f.stem for f in sorted(g.glob("[0-9][0-9][0-9][0-9][0-9].json")) if f.with_suffix(".jsonl").exists()]


def seats(xs):
    return [x + 1 for x in xs]


def quoted(text):
    m = QUOTED.search(text)
    return m.group(1) if m else text


def call_meta(d):
    """Sums over a decision's model calls (retries included)."""
    out = {"input_tokens": 0, "cache_read_tokens": 0, "output_tokens": 0, "list_usd": 0.0, "seconds": 0.0}
    model, errors = None, []
    for t in d.get("tries") or []:
        m = t.get("meta") or {}
        model = model or m.get("model")
        for k in out:
            out[k] += m.get(k) or 0
        if t.get("error"):
            errors.append(str(t["error"]))
    out["list_usd"] = round(out["list_usd"], 6)
    out["seconds"] = round(out["seconds"], 2)
    return model, errors, out


def parse_game(summary, events):
    """Event log -> (nested game dict, rows per table). Seats are 1-based from here on."""
    roles = summary["roles"]
    role = lambda s: roles[s - 1]
    rows = {k: [] for k in TABLES}
    missions, cur_m, cur_p, chat_order = [], None, None, 0
    evil_talk, shot, seat_model = [], None, {}
    phase = "game"

    def chat(kind, seat, text, to=None):
        nonlocal chat_order
        chat_order += 1
        item = {"seat": seat, "type": kind, "text": text}
        if to:
            item["to_seat"] = to
        (evil_talk if phase == "evil_talk" else cur_p["chat"]).append(item)
        rows["chat"].append({"phase": phase, "mission": cur_m["mission"] if cur_m else None,
                             "proposal": cur_p["proposal"] if cur_p and phase == "game" else None,
                             "order": chat_order, "seat": seat, "role": role(seat), "type": kind, "to_seat": to,
                             "text": text})

    for e in events:
        if e["type"] == "decision":
            s = e["seat"] + 1
            model, errors, meta = call_meta(e)
            if model:
                seat_model.setdefault(s, model)
            act = dict(e["action"])
            if "team" in act:
                act["team"] = seats(act["team"])
            if act.get("target") is not None:
                act["target"] += 1
            in_game = phase == "game" and e["kind"] != "assassinate"
            rows["decisions"].append({
                "mission": cur_m["mission"] if cur_m and in_game else None,
                "proposal": cur_p["proposal"] if cur_p and in_game else None, "seat": s, "role": role(s),
                "player": e.get("player"), "kind": e["kind"], "action": json.dumps(act, ensure_ascii=False),
                "fallback": bool(e.get("fallback")), "tries": len(e.get("tries") or []), "errors": " | ".join(errors),
                "model": model, **meta, "notes": e.get("notes") or ""})
            if e["kind"] == "quest" and act.get("fail"):
                cur_m["fail_cards_by"].append(s)
            continue
        k = e["kind"]
        if k == "header":
            if not cur_m or cur_m["mission"] != e["mission"]:
                cur_m = {"mission": e["mission"], "proposals": [], "result": None, "fail_cards_by": []}
                missions.append(cur_m)
            m = TEAM_SIZE.search(e["text"])
            cur_p = {"proposal": e["prop"], "leader": e["leader"] + 1, "team_size": int(m.group(1)) if m else None,
                     "chat": [], "team": None, "approve": None, "reject": None, "approved": None}
            cur_m["proposals"].append(cur_p)
            chat_order = 0
        elif k == "evil_header":
            phase, chat_order = "evil_talk", 0
        elif k == "speech":
            chat("speak", e["seat"] + 1, quoted(e["text"]))
        elif k == "pass":
            chat("pass", e["seat"] + 1, "")
        elif k == "ask":
            chat("ask", e["seat"] + 1, "", e["target"] + 1)
        elif k == "answer":
            chat("answer", e["seat"] + 1, quoted(e["text"]), e["asker"] + 1)
        elif k == "proposal":
            cur_p["team"] = seats(e["team"])
        elif k == "votes":
            app = seats(e["approve"])
            cur_p.update(approve=app, reject=[s for s in range(1, summary["n"] + 1) if s not in app],
                         approved=bool(e["passed"]))
        elif k == "mission":
            team = next(p["team"] for p in reversed(cur_m["proposals"]) if p["approved"])
            cur_m["result"] = {"team": team, "fails": e["fails"], "success": bool(e["success"]),
                               "fail_cards_by": sorted(cur_m.pop("fail_cards_by"))}
        elif k == "shot":
            shot = {"assassin": e["seat"] + 1, "target": e["target"] + 1, "hit": role(e["target"] + 1) == "Merlin"}

    for m in missions:
        m.pop("fail_cards_by", None)
        for p in m["proposals"]:
            rows["proposals"].append({"mission": m["mission"], "proposal": p["proposal"], "leader": p["leader"],
                                      "team_size": p["team_size"], "team": p["team"], "approve": p["approve"],
                                      "reject": p["reject"], "approved": p["approved"]})
            for s in range(1, summary["n"] + 1):
                if p["approve"] is not None:
                    rows["votes"].append({"mission": m["mission"], "proposal": p["proposal"], "seat": s,
                                          "role": role(s), "vote": "approve" if s in p["approve"] else "reject"})
        if m["result"]:
            rows["missions"].append({"mission": m["mission"], **m["result"]})

    models = [p if p != "llm" else seat_model.get(s + 1, "llm") for s, p in enumerate(summary["players"])]
    game = {
        "setup": {"deal_id": summary["deal_id"], "n": summary["n"], "first_leader": summary["first_leader"] + 1,
                  "seats": [{"seat": s + 1, "role": r, "side": "evil" if r in EVIL else "good", "player": models[s]}
                            for s, r in enumerate(roles)]},
        "result": {"winner": summary["winner"], "how": summary["how"],
                   "missions": "".join("S" if x else "F" for x in summary["results"]),
                   "assassination": shot},
        "missions": missions,
        "evil_talk": evil_talk,
        "usage": {k: summary.get(k) for k in ("calls", "retries", "fallbacks", "refusals", "input_tokens",
                                              "output_tokens", "list_usd", "minutes", "llm_seconds")},
    }
    game["usage"]["cache_read_tokens"] = sum(r["cache_read_tokens"] for r in rows["decisions"])
    if [m["result"]["success"] for m in missions if m["result"]] != list(summary["results"]):
        raise ValueError("mission results in the event log don't match the summary")
    return game, rows, models


def example_prompts(gamesdir, gid, roles):
    """System prompt per role from one game (seat numbers and what the role knows differ between games)."""
    f = gamesdir / f"{gid}.prompts.jsonl.gz"
    if not f.exists():
        return {}
    out = {}
    with gzip.open(f, "rt", encoding="utf-8") as fh:
        for line in fh:
            d = json.loads(line)
            if "system" in d and roles[d["seat"]] not in out:
                out[roles[d["seat"]]] = (d["seat"] + 1, d["system"])
    return out


class Writer:
    def __init__(self, dry):
        self.dry, self.written, self.kept, self.paths = dry, 0, 0, set()

    def put(self, path, data):
        self.paths.add(path.resolve())
        data = data.encode("utf-8")
        if path.exists() and path.read_bytes() == data:
            self.kept += 1
            return
        self.written += 1
        if self.dry:
            print("  would write", path.relative_to(ROOT))
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def dumps(obj):
    return json.dumps(obj, indent=1, ensure_ascii=False) + "\n"


def to_csv(rows, fields):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n", extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow({k: " ".join(map(str, v)) if isinstance(v, list) else ("" if v is None else v)
                    for k, v in r.items()})
    return buf.getvalue()


def export_run(run, label, scrub, w, commit):
    status = label.get("status", "unlabelled")
    config = {"schema_version": SCHEMA_VERSION, "run_id": run.name, "status": status,
              "notes": label.get("notes", ""), "created": None, "source_commit_at_export": commit,
              "conditions": {}}
    tables = {k: [] for k in TABLES}
    games, models = [], set()
    for cname, folder in conditions(run):
        cfg = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        frozen = cfg.get("_frozen") or {}
        if frozen.get("dry_run"):
            print(f"  skipped {run.name}: dry run (fake players)")
            return None
        settings = {k: cfg.get(k) for k in SETTINGS if k in cfg}
        settings.setdefault("memory", "stateless")
        ids = finished_games(folder)
        config["created"] = min(filter(None, [config["created"], frozen.get("created")]), default=None)
        config["conditions"][cname] = {"settings": settings, "weight": cfg.get("weight"),
                                       "code_hashes": frozen.get("hashes", {}), "games": len(ids)}
        for i, gid in enumerate(ids):
            base = folder / "games" / gid
            summary = json.loads(base.with_suffix(".json").read_text(encoding="utf-8"))
            missing = SUMMARY_KEYS - set(summary)
            if missing:
                die(f"{base}.json: missing {sorted(missing)}; the log format changed, update export.py")
            events = [json.loads(l) for l in scrub(base.with_suffix(".jsonl").read_text(encoding="utf-8"))
                      .splitlines() if l.strip()]
            try:
                game, rows, seat_models = parse_game(summary, events)
            except (KeyError, StopIteration, ValueError, TypeError) as err:
                die(f"{base}.jsonl: can't read the game ({err!r}); the log format changed, update export.py")
            game = {"schema_version": SCHEMA_VERSION, "run_id": run.name, "condition": cname, "game_id": gid,
                    "deal_seed": cfg.get("deal_seed"), **game}
            w.put(OUT / run.name / cname / f"{gid}.json", dumps(game))
            for k, rs in rows.items():
                tables[k].extend({"condition": cname, "game_id": gid, **r} for r in rs)
            models.update(m for m in seat_models if not m.startswith("bot"))
            if i == 0:
                for r, (seat, text) in sorted(example_prompts(folder / "games", gid, summary["roles"]).items()):
                    head = f"<!-- System prompt for {r}, condition {cname}: example from game {gid}, seat {seat}. " \
                           f"Other games differ in seat numbers and what the role was shown. -->\n\n"
                    w.put(OUT / run.name / "prompts" / cname / f"{r}.md", head + scrub(text).rstrip() + "\n")
            u, res = game["usage"], game["result"]
            games.append({
                "run_id": run.name, "status": status, "condition": cname, "game_id": gid,
                "deal_seed": cfg.get("deal_seed"), "deal_id": summary["deal_id"], "n": summary["n"],
                "roles": " ".join(summary["roles"]), "players": " ".join(seat_models),
                "first_leader": game["setup"]["first_leader"], "winner": res["winner"], "how": res["how"],
                "missions": res["missions"],
                "assassin_target": res["assassination"]["target"] if res["assassination"] else None,
                "chat": (settings.get("chat") or {}).get("on", True), "advice": bool(settings.get("advice")),
                "bot": json.dumps(settings.get("bot"), sort_keys=True) if settings.get("bot") else "",
                "memory": settings["memory"], "effort": settings.get("effort") or "default",
                **{k: u.get(k) for k in ("calls", "retries", "fallbacks", "refusals", "input_tokens",
                                         "cache_read_tokens", "output_tokens")},
                "list_usd": round(u["list_usd"], 4) if u.get("list_usd") is not None else None,
                "minutes": u.get("minutes")})
    w.put(OUT / run.name / "config.json", dumps(config))
    for log in ("run.log", "errors.log"):
        if (run / log).exists():
            w.put(OUT / run.name / log, scrub((run / log).read_text(encoding="utf-8", errors="replace")))
    for k, fields in TABLES.items():
        w.put(OUT / run.name / f"{k}.csv", to_csv(tables[k], fields))
    return games, {"run_id": run.name, "status": status, "created": config["created"],
                   "conditions": " ".join(config["conditions"]), "games": len(games),
                   "models": " ".join(sorted(models)), "notes": config["notes"]}


def export(src, dry, prune):
    scrub, w = Scrub(src), Writer(dry)
    meta_path = ROOT / "runs_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    commit = git(["rev-parse", "--short", "HEAD"], src)
    all_games, runs = [], []
    for run in sorted(d for d in src.iterdir() if d.is_dir() and conditions(d)):
        label = meta.get(run.name, {})
        if label.get("status", "unlabelled") not in STATUSES:
            die(f"runs_meta.json: {run.name}: status must be one of {STATUSES}")
        if not label:
            print(f"  note: {run.name} has no entry in runs_meta.json (exported as 'unlabelled')")
        got = export_run(run, label, scrub, w, commit)
        if got:
            all_games += got[0]
            runs.append(got[1])
    w.put(ROOT / "games.csv", to_csv(all_games, list(all_games[0]) if all_games else ["run_id"]))
    w.put(ROOT / "runs.csv", to_csv(runs, list(runs[0]) if runs else ["run_id"]))

    stale = [p for p in OUT.rglob("*") if p.is_file() and p.resolve() not in w.paths] if OUT.exists() else []
    if stale:
        print(f"  {len(stale)} exported file(s) no longer produced" + ("" if prune else " (kept; --prune deletes)"))
        if prune and not dry:
            for p in stale:
                p.unlink()
            for d in sorted((d for d in OUT.rglob("*") if d.is_dir()), key=lambda d: -len(d.parts)):
                if not any(d.iterdir()):
                    d.rmdir()
    print(f"export: {len(runs)} runs, {len(all_games)} games; {w.written} file(s) "
          f"{'to write' if dry else 'written'}, {w.kept} unchanged")
    return w.written + (len(stale) if prune else 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src")
    ap.add_argument("--check", action="store_true", help="report only, write nothing")
    ap.add_argument("--prune", action="store_true", help="delete exported files that are no longer produced")
    ap.add_argument("--commit", action="store_true", help="git commit the export")
    ap.add_argument("--push", action="store_true", help="git commit and push")
    a = ap.parse_args()
    changed = export(source(a.src), a.check, a.prune)
    if (a.commit or a.push) and not a.check:
        git(["add", "-A"], ROOT)
        if git(["diff", "--cached", "--quiet"], ROOT) is None:
            msg = f"Export: {changed} changed file(s)"
            print(f"committed: {msg}" if git(["commit", "-q", "-m", msg], ROOT) is not None else "commit failed")
        else:
            print("nothing to commit")
        if a.push:
            print("pushed" if git(["push", "-q"], ROOT) is not None else "push failed (is a remote set? git remote -v)")


if __name__ == "__main__":
    main()
