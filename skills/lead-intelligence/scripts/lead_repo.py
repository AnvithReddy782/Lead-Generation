#!/usr/bin/env python3
"""Lead repository and state handler for the lead-intelligence skill.

Keeps one master list of every lead ever researched, a do-not-contact list,
an event history, and saved job progress, so work is never repeated and
nobody suppressed is ever re-added. Standard library only.

Data folder (first match wins): --data, env LEAD_DATA_DIR, `data_dir` in
SKILL.md, ~/lead-intelligence-data.

    lead-data/
      leads-master.json     every lead, keyed by dedupe_key
      suppression.json      do-not-contact entries (domain / email / phone)
      events.jsonl          append-only history of every change
      jobs/<job>.json       saved progress of each research job
      backups/              copy of the master list before each write

Commands
  init                                   create the data folder
  check  FILE | --website URL --name N --city C
                                         before research: new / known / stale / suppressed
  merge  FILE --job JOB [--force]        after research: add new leads, update known ones
  status LEAD_ID NEW_STATUS --note TEXT  change a lead's status (rules enforced)
  suppress (--domain D | --email E | --phone P) --reason R
  unsuppress (--domain D | --email E | --phone P) --reason R   (user instruction only)
  stale                                  leads / fields past their freshness window
  show   LEAD_ID | --domain D            print one lead
  list   [--tier A,B] [--status S,...]   short table
  export --out FILE [--format csv|json] [--tier ..] [--status ..] [--outreach-ready]
  stats                                  counts by tier and status
  job start NAME --brief TEXT [targets] create a job with the standard steps
            [--from-brief B]             ...or copy a saved standing brief (plan counts as approved)
  job set   NAME [targets]               change a job's targets
            targets: --country --city --industry --size --count N --sources "a.com,b.com"
  job source NAME SOURCE STATE [--note]  record what a requested source gave: used|blocked|no_results|skipped
  job step  NAME STEP STATE [--note T]   STATE: pending|in_progress|awaiting_approval|done|blocked|skipped
  job show  NAME | job list | job resume NAME
  brief save NAME --brief TEXT [targets] --every daily|weekdays|weekly|monthly [--day mon] [--day-of-month N] [--time HH:MM]
                                         store a standing brief the user approved, with its timing
  brief setup NAME [--tool T]            how to schedule it in Claude, Codex, Antigravity, Cursor, Windows, cron...
  brief due                              which briefs are due now (catches up a missed run once)
  brief start NAME [--now]               begin the due run (job NAME-<date>); does nothing if not due or already run
  brief finish NAME [--notify]           after merge: close the run, write reports/NAME-digest.md, optional notification
  brief list | show | history | pause | resume | delete NAME
  report [--job NAME]                    rebuild reports/dashboard.html (all leads, filters);
                                         with --job also reports/<job>.html and reports/<job>.csv
                                         (runs automatically after merge, status and suppress)
"""
import argparse
import copy
import csv
import io
import json
import os
import re
import shutil
import sys
import time
from contextlib import contextmanager, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate_leads as V  # noqa: E402
import brief_schedule as S  # noqa: E402

for _s in (sys.stdout, sys.stderr):  # Windows consoles default to a code page that cannot print Arabic or emoji
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

SKILL_MD = Path(__file__).resolve().parent.parent / "SKILL.md"

TRANSITIONS = {
    "discovered": {"company_researched", "research_queue"},
    "company_researched": {"contact_identified", "enrichment_pending", "research_queue", "needs_human_review", "qualified"},
    "contact_identified": {"enrichment_pending", "contact_data_checked", "research_queue", "needs_human_review", "qualified"},
    "enrichment_pending": {"contact_data_checked", "research_queue", "needs_human_review"},
    "contact_data_checked": {"qualified", "needs_human_review", "research_queue"},
    "research_queue": {"company_researched", "contact_identified", "enrichment_pending", "contact_data_checked",
                       "needs_human_review", "qualified"},
    "needs_human_review": {"qualified", "research_queue", "approved_for_outreach"},
    "qualified": {"approved_for_outreach", "needs_human_review", "research_queue"},
    "approved_for_outreach": {"contacted", "needs_human_review"},
    "contacted": {"responded"},
    "responded": {"needs_human_review"},
    "disqualified": {"research_queue"},
    "suppressed": set(),
}
JOB_STEPS = ["intake", "search_plan_approved", "discovery", "repo_check", "company_research",
             "decision_makers", "enrichment", "scoring", "quality_check", "repo_merge", "delivered"]
STEP_STATES = {"pending", "in_progress", "awaiting_approval", "done", "blocked", "skipped"}
BLOCKED_PERMISSIONS = {"opted_out", "do_not_contact"}


# ---------------------------------------------------------------- utilities
def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def die(msg, code=2):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def data_dir(arg):
    if arg:
        return Path(arg).expanduser()
    if os.environ.get("LEAD_DATA_DIR"):
        return Path(os.environ["LEAD_DATA_DIR"]).expanduser()
    if SKILL_MD.exists():
        m = re.search(r'^data_dir:\s*"?([^"#\n]+?)"?\s*(?:#.*)?$', SKILL_MD.read_text(encoding="utf-8"), re.M)
        if m and m.group(1).strip() not in {"null", "~", ""}:
            return Path(m.group(1).strip()).expanduser()
    return Path("~/lead-intelligence-data").expanduser()


def read_json(path, default):
    if not path.exists():
        return copy.deepcopy(default)
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, data):
    """Atomic write: temp file then replace, so a crash never leaves half a file."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


@contextmanager
def locked(root, timeout=30):
    lock = root / ".lock"
    start = time.time()
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            break
        except FileExistsError:
            if time.time() - lock.stat().st_mtime > 600:  # stale lock from a crashed run
                lock.unlink(missing_ok=True)
                continue
            if time.time() - start > timeout:
                die(f"data folder is locked by another run ({lock}); try again shortly")
            time.sleep(0.5)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def norm_email(e):
    return (e or "").strip().lower() or None


def norm_phone(p):
    digits = re.sub(r"\D", "", p or "")
    return digits or None


def norm_name(n):
    n = (n or "").lower()
    n = re.sub(r"\b(llc|l\.l\.c|fze|fz-llc|fzco|pvt|private|ltd|limited|inc|co|company|est|establishment)\b\.?", " ", n)
    return re.sub(r"[^a-z0-9]+", " ", n).strip()


def make_key(rec):
    if rec.get("dedupe_key"):
        return rec["dedupe_key"].strip().lower()
    company = rec.get("company") or rec
    dom = V.normalize_domain(company.get("website"))
    if dom:
        return dom
    city = ""
    locs = rec.get("locations") or []
    if locs:
        city = locs[0].get("city") or ""
    city = city or rec.get("city") or ""
    name = norm_name(company.get("name"))
    return f"{name}|{norm_name(city)}" if name else None


def lead_emails(lead):
    return {norm_email((c.get("business_email") or {}).get("value")) for c in lead.get("contacts") or []} - {None}


def lead_phones(lead):
    return {norm_phone((c.get("business_phone") or {}).get("value")) for c in lead.get("contacts") or []} - {None}


# ---------------------------------------------------------------- repository
class Repo:
    def __init__(self, root):
        self.root = root
        self.master_path = root / "leads-master.json"
        self.supp_path = root / "suppression.json"
        self.events_path = root / "events.jsonl"
        self.jobs = root / "jobs"

    def require(self):
        if not self.master_path.exists():
            die(f"no repository at {self.root}. Run: lead_repo.py init")

    def init(self):
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "jobs").mkdir(exist_ok=True)
        (self.root / "backups").mkdir(exist_ok=True)
        if not self.master_path.exists():
            write_json(self.master_path, {"version": 1, "updated_at": now_iso(), "leads": {}})
        if not self.supp_path.exists():
            write_json(self.supp_path, {"version": 1, "entries": []})
        self.events_path.touch(exist_ok=True)

    def load(self):
        self.require()
        return read_json(self.master_path, {"leads": {}}), read_json(self.supp_path, {"entries": []})

    def save_master(self, master):
        backups = self.root / "backups"
        backups.mkdir(exist_ok=True)
        if self.master_path.exists():
            shutil.copy2(self.master_path, backups / f"leads-master.{datetime.now().strftime('%Y%m%d-%H%M%S')}.json")
            old = sorted(backups.glob("leads-master.*.json"))
            for f in old[:-20]:  # keep the last 20 backups
                f.unlink(missing_ok=True)
        master["updated_at"] = now_iso()
        write_json(self.master_path, master)

    def log(self, action, lead_id=None, job=None, **detail):
        with self.events_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"at": now_iso(), "action": action, "lead_id": lead_id, "job": job, **detail},
                                ensure_ascii=False) + "\n")


def suppressed_match(lead_or_candidate, supp):
    key = make_key(lead_or_candidate)
    domain = key if key and "|" not in key else None
    emails = lead_emails(lead_or_candidate) | {norm_email(lead_or_candidate.get("email"))} - {None}
    phones = lead_phones(lead_or_candidate) | {norm_phone(lead_or_candidate.get("phone"))} - {None}
    for e in supp["entries"]:
        if e["type"] == "domain" and domain and (domain == e["value"] or domain.endswith("." + e["value"])):
            return e
        if e["type"] == "email" and e["value"] in emails:
            return e
        if e["type"] == "phone" and e["value"] in phones:
            return e
    return None


def stale_fields(lead, cfg, today):
    """Return a list of 'field (date)' strings older than freshness_months."""
    fm = cfg["freshness_months"]
    out = []

    def old(ts, months):
        d = V.parse_dt(ts)
        return d is not None and V.months_between(d, today) > months

    if old(lead.get("last_researched_at"), fm.get("company_identity", 12)):
        out.append(f"company research ({lead.get('last_researched_at', '')[:10]})")
    for i, c in enumerate(lead.get("contacts") or []):
        if old(c.get("last_checked_at"), fm.get("title_role", 6)):
            out.append(f"contacts[{i}] title/role ({c.get('last_checked_at', '')[:10]})")
        e = c.get("business_email") or {}
        if e.get("verification_status") == "deliverability_checked" and old(e.get("checked_at"), fm.get("email_deliverability", 1)):
            out.append(f"contacts[{i}] email check ({e.get('checked_at', '')[:10]})")
        p = c.get("business_phone") or {}
        if old(p.get("checked_at"), fm.get("phone", 6)):
            out.append(f"contacts[{i}] phone ({p.get('checked_at', '')[:10]})")
    return out


# ---------------------------------------------------------------- state handler
def transition_problem(lead, new):
    """Return None if the move is allowed, else a reason string."""
    old = lead.get("status")
    if new not in V.STATUS:
        return f"{new!r} is not a valid status"
    if old == new:
        return None
    if old == "suppressed":
        return "lead is suppressed; only `unsuppress` on the user's instruction can change that"
    if new in {"disqualified", "suppressed"}:
        return None
    if new not in TRANSITIONS.get(old, set()):
        allowed = ", ".join(sorted(TRANSITIONS.get(old, set()) | {"disqualified", "suppressed"}))
        return f"{old} -> {new} is not allowed (allowed: {allowed})"
    if new == "approved_for_outreach":
        comp = lead.get("compliance") or {}
        if comp.get("outreach_approval") != "approved" or not comp.get("suppression_checked"):
            return "approved_for_outreach needs compliance.outreach_approval = approved and suppression_checked = true"
        if not any(c.get("outreach_permission") == "permitted" for c in lead.get("contacts") or []):
            return "approved_for_outreach needs a contact with outreach_permission = permitted"
    return None


# ---------------------------------------------------------------- merge
def remap_sources(old, new):
    """Give incoming sources ids that don't clash with the stored lead's ids.
    Same URL (or same name when no URL) reuses the stored id."""
    by_url = {}
    used = set()
    for s in old.get("sources") or []:
        used.add(s["source_id"])
        by_url[(s.get("source_url") or s.get("source_name") or "").lower()] = s["source_id"]
    mapping, add = {}, []
    n = len(used)
    for s in new.get("sources") or []:
        k = (s.get("source_url") or s.get("source_name") or "").lower()
        if k in by_url:
            mapping[s["source_id"]] = by_url[k]
            continue
        n += 1
        while f"S{n}" in used:
            n += 1
        nid = f"S{n}"
        used.add(nid)
        mapping[s["source_id"]] = nid
        s2 = dict(s, source_id=nid)
        add.append(s2)
        by_url[k] = nid

    def rewrite(obj):
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                if k == "source_ids" and isinstance(v, list):
                    out[k] = [mapping.get(x, x) for x in v]
                elif k == "source_id" and isinstance(v, str):
                    out[k] = mapping.get(v, v)
                else:
                    out[k] = rewrite(v)
            return out
        if isinstance(obj, list):
            return [rewrite(x) for x in obj]
        return obj

    body = {k: v for k, v in new.items() if k != "sources"}
    return rewrite(body), add


def is_official(field, sources_by_id):
    return any(sources_by_id.get(s, {}).get("source_type") == "official" for s in (field or {}).get("source_ids") or [])


def contact_key(c):
    return (norm_name(c.get("name")) or None, norm_email((c.get("business_email") or {}).get("value")))


def merge_contacts(old_contacts, new_contacts, sources_by_id, notes):
    result = [copy.deepcopy(c) for c in old_contacts]
    for nc in new_contacts:
        nname, nemail = contact_key(nc)
        nphone = norm_phone((nc.get("business_phone") or {}).get("value"))
        match = None
        for oc in result:
            oname, oemail = contact_key(oc)
            ophone = norm_phone((oc.get("business_phone") or {}).get("value"))
            if (nname and nname == oname) or (nemail and nemail == oemail) \
                    or (not nname and not oname and nphone and nphone == ophone) \
                    or (not (nname or nemail or nphone or oname or oemail or ophone)
                        and nc.get("role_normalized") == oc.get("role_normalized")):
                match = oc
                break
        if match is None:
            result.append(copy.deepcopy(nc))
            continue
        # Opt-outs are permanent: never relax them.
        if match.get("outreach_permission") in BLOCKED_PERMISSIONS:
            keep_perm = match["outreach_permission"]
        else:
            keep_perm = nc.get("outreach_permission", match.get("outreach_permission"))
        for fkey in ("business_email", "business_phone"):
            of, nf = match.get(fkey), nc.get(fkey)
            if of and nf and of.get("value") != nf.get("value") and is_official(of, sources_by_id) \
                    and not is_official(nf, sources_by_id):
                alts = of.setdefault("alternatives", [])
                alts.append({"value": nf.get("value"), "source_ids": nf.get("source_ids", [])})
                notes.append(f"kept official {fkey} {of.get('value')!r}; new value stored as alternative")
                nc = dict(nc, **{fkey: of})
        match.update(copy.deepcopy(nc))
        match["outreach_permission"] = keep_perm
    return result


def merge_lead(stored, incoming, job):
    """Return (merged, notes). Stored identity, history and opt-outs win."""
    notes = []
    body, new_sources = remap_sources(stored, incoming)
    merged = copy.deepcopy(stored)
    merged["sources"] = (stored.get("sources") or []) + new_sources
    sources_by_id = {s["source_id"]: s for s in merged["sources"]}

    # score history
    old_scores = stored.get("scores") or {}
    if old_scores and old_scores != body.get("scores"):
        merged.setdefault("score_history", []).append({
            "at": stored.get("last_researched_at") or now_iso(),
            "icp_fit": (old_scores.get("icp_fit") or {}).get("total"),
            "data_confidence": (old_scores.get("data_confidence") or {}).get("total"),
            "buying_signal_strength": (old_scores.get("buying_signal_strength") or {}).get("total"),
            "priority_tier": stored.get("priority_tier"),
            "reason": f"re-scored in job {job}",
        })

    for k in ("company", "locations", "field_provenance", "service_fit", "buying_signals", "scores",
              "priority_tier", "recommended_next_action", "last_researched_at", "notes"):
        if k in body:
            merged[k] = body[k]
    merged["contacts"] = merge_contacts(stored.get("contacts") or [], body.get("contacts") or [], sources_by_id, notes)

    comp = dict(stored.get("compliance") or {})
    comp.update({k: v for k, v in (body.get("compliance") or {}).items() if v is not None})
    if (stored.get("compliance") or {}).get("outreach_approval") == "approved" and \
            (body.get("compliance") or {}).get("outreach_approval") in {None, "not_reviewed"}:
        comp["outreach_approval"] = "approved"
    merged["compliance"] = comp

    new_status = body.get("status", stored.get("status"))
    problem = transition_problem(merged, new_status)
    if problem:
        notes.append(f"status kept as {stored.get('status')}: {problem}")
        merged["status"] = stored.get("status")
    else:
        merged["status"] = new_status
    merged["lead_id"] = stored["lead_id"]
    merged["dedupe_key"] = stored["dedupe_key"]
    return merged, notes


def next_lead_id(master):
    nums = [int(m.group(1)) for lid in (l.get("lead_id", "") for l in master["leads"].values())
            if (m := re.match(r"LEAD-(\d+)$", lid))]
    return f"LEAD-{(max(nums) + 1 if nums else 1):05d}"


def load_records(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data.get("leads", [data]) if isinstance(data, dict) else data


# ---------------------------------------------------------------- commands
def cmd_init(repo, args):
    repo.init()
    print(f"Repository ready at {repo.root}")


def cmd_check(repo, args):
    master, supp = repo.load()
    cfg = V.load_config(str(SKILL_MD))
    today = datetime.now(timezone.utc)
    if args.file:
        cands = load_records(args.file)
    else:
        cands = [{"company": {"name": args.name, "website": args.website}, "city": args.city,
                  "email": args.email, "phone": args.phone}]
    counts = {}
    rows = []
    for c in cands:
        key = make_key(c)
        name = (c.get("company") or c).get("name")
        hit = suppressed_match(c, supp)
        stored = master["leads"].get(key) if key else None
        if hit:
            res, detail = "suppressed", f"{hit['type']} {hit['value']}: {hit.get('reason', '')}"
        elif not key:
            res, detail = "no_key", "needs a website, or a name plus city"
        elif stored is None:
            res, detail = "new", ""
        elif stored.get("status") in {"suppressed"}:
            res, detail = "suppressed", f"{stored['lead_id']} is suppressed"
        elif stored.get("status") == "disqualified":
            res, detail = "known_disqualified", f"{stored['lead_id']}: {stored.get('notes') or 'disqualified'}"
        else:
            st = stale_fields(stored, cfg, today)
            res = "known_stale" if st else "known_fresh"
            detail = f"{stored['lead_id']} tier {stored.get('priority_tier')} status {stored.get('status')}" + \
                     (f"; refresh: {', '.join(st)}" if st else "")
        counts[res] = counts.get(res, 0) + 1
        rows.append({"key": key, "name": name, "result": res, "detail": detail})
        print(f"{res:<19} {key or '-':<35} {name or ''}  {detail}")
    print("\nSummary:", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    print("Research only `new` and the stale fields of `known_stale`. Never research `suppressed`.")
    if args.out:
        write_json(Path(args.out), rows)


def cmd_merge(repo, args):
    records = load_records(args.file)
    cfg = V.load_config(str(SKILL_MD))
    today = datetime.now(timezone.utc)
    with locked(repo.root):
        master, supp = repo.load()
        summary = {"added": 0, "updated": 0, "skipped_suppressed": 0, "rejected": 0, "unchanged": 0}
        for rec in records:
            key = make_key(rec)
            rec["dedupe_key"] = key
            label = rec.get("lead_id") or key
            rep = V.Report()
            V.validate_lead(rep, copy.deepcopy(rec), cfg, today)
            if rep.errors and not args.force:
                summary["rejected"] += 1
                print(f"REJECTED {label}: {len(rep.errors)} validation error(s)")
                for e in rep.errors:
                    print("   ", e)
                continue
            hit = suppressed_match(rec, supp)
            stored = master["leads"].get(key)
            if hit or (stored and stored.get("status") == "suppressed"):
                summary["skipped_suppressed"] += 1
                print(f"SKIPPED  {label}: on do-not-contact list" + (f" ({hit['type']} {hit['value']})" if hit else ""))
                repo.log("merge_skipped_suppressed", stored.get("lead_id") if stored else None, args.job, key=key)
                continue
            if stored is None:
                rec = copy.deepcopy(rec)
                rec["lead_id"] = next_lead_id(master)
                rec.setdefault("score_history", [])
                master["leads"][key] = rec
                summary["added"] += 1
                print(f"ADDED    {rec['lead_id']} {key}")
                repo.log("added", rec["lead_id"], args.job, key=key, status=rec.get("status"),
                         tier=rec.get("priority_tier"))
                continue
            merged, notes = merge_lead(stored, rec, args.job)
            if merged == stored:
                summary["unchanged"] += 1
                print(f"SAME     {stored['lead_id']} {key}")
                if args.job:
                    repo.log("seen", stored["lead_id"], args.job, key=key)
                continue
            master["leads"][key] = merged
            summary["updated"] += 1
            print(f"UPDATED  {stored['lead_id']} {key}" + (f" (tier {stored.get('priority_tier')} -> {merged.get('priority_tier')})"
                                                          if stored.get("priority_tier") != merged.get("priority_tier") else ""))
            for n in notes:
                print("   note:", n)
            repo.log("updated", stored["lead_id"], args.job, key=key, notes=notes,
                     status_from=stored.get("status"), status_to=merged.get("status"),
                     tier_from=stored.get("priority_tier"), tier_to=merged.get("priority_tier"))
        repo.save_master(master)
    print("\nSummary:", ", ".join(f"{k}={v}" for k, v in summary.items()))
    if args.job:
        job_note(repo, args.job, "repo_merge", "done", json.dumps(summary))
    refresh_reports(repo, args.job)


def find_lead(master, lead_id=None, domain=None):
    for key, lead in master["leads"].items():
        if (lead_id and lead.get("lead_id") == lead_id) or (domain and key == V.normalize_domain(domain)):
            return key, lead
    return None, None


def cmd_status(repo, args):
    with locked(repo.root):
        master, _ = repo.load()
        key, lead = find_lead(master, lead_id=args.lead_id)
        if not lead:
            die(f"no lead {args.lead_id}")
        if args.new_status == "research_queue" and lead.get("status") == "disqualified" and not args.note:
            die("re-opening a disqualified lead needs --note")
        problem = transition_problem(lead, args.new_status)
        if problem:
            die(problem, 1)
        old = lead.get("status")
        lead["status"] = args.new_status
        if args.note:
            lead["notes"] = ((lead.get("notes") or "") + f"\n[{now_iso()[:10]}] {old} -> {args.new_status}: {args.note}").strip()
        repo.save_master(master)
        repo.log("status", lead["lead_id"], args.job, status_from=old, status_to=args.new_status, note=args.note)
    print(f"{lead['lead_id']}: {old} -> {args.new_status}")


def supp_entry(args):
    if args.domain:
        return "domain", V.normalize_domain(args.domain)
    if args.email:
        return "email", norm_email(args.email)
    if args.phone:
        return "phone", norm_phone(args.phone)
    die("give --domain, --email or --phone")


def cmd_suppress(repo, args):
    typ, val = supp_entry(args)
    with locked(repo.root):
        master, supp = repo.load()
        if not any(e["type"] == typ and e["value"] == val for e in supp["entries"]):
            supp["entries"].append({"type": typ, "value": val, "reason": args.reason, "added_at": now_iso()})
            write_json(repo.supp_path, supp)
        changed = []
        for key, lead in master["leads"].items():
            if typ == "domain" and (key == val or key.endswith("." + val)):
                if lead.get("status") != "suppressed":
                    lead["status"] = "suppressed"
                    changed.append(lead["lead_id"])
            for c in lead.get("contacts") or []:
                e = norm_email((c.get("business_email") or {}).get("value"))
                p = norm_phone((c.get("business_phone") or {}).get("value"))
                if (typ == "email" and e == val) or (typ == "phone" and p == val) or \
                        (typ == "domain" and (key == val or key.endswith("." + val))):
                    if c.get("outreach_permission") not in BLOCKED_PERMISSIONS:
                        c["outreach_permission"] = "do_not_contact"
                        changed.append(f"{lead['lead_id']} contact")
        repo.save_master(master)
        repo.log("suppress", None, args.job, type=typ, value=val, reason=args.reason, affected=changed)
    print(f"Suppressed {typ} {val}. Affected: {', '.join(changed) or 'none in master'}")


def cmd_unsuppress(repo, args):
    typ, val = supp_entry(args)
    with locked(repo.root):
        master, supp = repo.load()
        before = len(supp["entries"])
        supp["entries"] = [e for e in supp["entries"] if not (e["type"] == typ and e["value"] == val)]
        if len(supp["entries"]) == before:
            die(f"{typ} {val} is not on the suppression list")
        write_json(repo.supp_path, supp)
        reopened = []
        if typ == "domain":
            for key, lead in master["leads"].items():
                if (key == val or key.endswith("." + val)) and lead.get("status") == "suppressed":
                    lead["status"] = "needs_human_review"
                    reopened.append(lead["lead_id"])
        repo.save_master(master)
        repo.log("unsuppress", None, args.job, type=typ, value=val, reason=args.reason, reopened=reopened)
    print(f"Removed {typ} {val} from suppression. Leads set to needs_human_review: {', '.join(reopened) or 'none'}. "
          "Contact-level opt-outs are unchanged.")


def cmd_stale(repo, args):
    master, _ = repo.load()
    cfg = V.load_config(str(SKILL_MD))
    today = datetime.now(timezone.utc)
    n = 0
    for key, lead in master["leads"].items():
        if lead.get("status") in {"suppressed", "disqualified"}:
            continue
        st = stale_fields(lead, cfg, today)
        if st:
            n += 1
            print(f"{lead['lead_id']} {key}: {', '.join(st)}")
    print(f"\n{n} lead(s) need a refresh.")


def cmd_show(repo, args):
    master, _ = repo.load()
    _, lead = find_lead(master, lead_id=args.lead_id, domain=args.domain)
    if not lead:
        die("lead not found")
    print(json.dumps(lead, indent=2, ensure_ascii=False))


def filtered(master, tiers=None, statuses=None, outreach_ready=False):
    for key, lead in master["leads"].items():
        if tiers and lead.get("priority_tier") not in tiers:
            continue
        if statuses and lead.get("status") not in statuses:
            continue
        if outreach_ready and not (lead.get("status") == "approved_for_outreach" and
                                   any(c.get("outreach_permission") == "permitted" for c in lead.get("contacts") or [])):
            continue
        yield key, lead


def split(s):
    return set(x.strip() for x in s.split(",")) if s else None


def cmd_list(repo, args):
    master, _ = repo.load()
    for key, lead in filtered(master, split(args.tier), split(args.status)):
        sc = lead.get("scores") or {}
        print(f"{lead['lead_id']:<11} {lead.get('priority_tier', ''):<15} {lead.get('status', ''):<22} "
              f"{(sc.get('icp_fit') or {}).get('total', ''):>3}/{(sc.get('data_confidence') or {}).get('total', ''):>3}/"
              f"{(sc.get('buying_signal_strength') or {}).get('total', ''):>3}  {(lead.get('company') or {}).get('name', '')} ({key})")


def cmd_export(repo, args):
    master, supp = repo.load()
    rows = []
    for key, lead in filtered(master, split(args.tier), split(args.status), args.outreach_ready):
        if lead.get("status") == "suppressed" or suppressed_match(lead, supp):
            continue
        lead = copy.deepcopy(lead)
        if args.outreach_ready:
            lead["contacts"] = [c for c in lead.get("contacts") or [] if c.get("outreach_permission") == "permitted"]
        rows.append(lead)
    out = Path(args.out)
    if args.format == "json":
        write_json(out, {"exported_at": now_iso(), "leads": rows})
    else:
        cols = ["lead_id", "company", "website", "city", "country", "priority_tier", "status", "icp_fit",
                "data_confidence", "buying_signal_strength", "contact_name", "contact_title", "authority_level",
                "email", "email_status", "phone", "phone_status", "outreach_permission",
                "recommended_next_action", "last_researched_at"]
        with out.open("w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            for lead in rows:
                loc = (lead.get("locations") or [{}])[0]
                sc = lead.get("scores") or {}
                contacts = lead.get("contacts") or [{}]
                for c in contacts:
                    e, p = c.get("business_email") or {}, c.get("business_phone") or {}
                    w.writerow({
                        "lead_id": lead.get("lead_id"), "company": (lead.get("company") or {}).get("name"),
                        "website": (lead.get("company") or {}).get("website"), "city": loc.get("city"),
                        "country": loc.get("country"), "priority_tier": lead.get("priority_tier"),
                        "status": lead.get("status"),
                        "icp_fit": (sc.get("icp_fit") or {}).get("total"),
                        "data_confidence": (sc.get("data_confidence") or {}).get("total"),
                        "buying_signal_strength": (sc.get("buying_signal_strength") or {}).get("total"),
                        "contact_name": c.get("name"), "contact_title": c.get("title_exact"),
                        "authority_level": c.get("authority_level"), "email": e.get("value"),
                        "email_status": e.get("verification_status"), "phone": p.get("value"),
                        "phone_status": p.get("verification_status"),
                        "outreach_permission": c.get("outreach_permission"),
                        "recommended_next_action": lead.get("recommended_next_action"),
                        "last_researched_at": lead.get("last_researched_at")})
    repo.log("export", None, args.job, out=str(out), count=len(rows), format=args.format)
    print(f"Exported {len(rows)} lead(s) to {out} (suppressed leads excluded).")


def cmd_stats(repo, args):
    master, supp = repo.load()
    by_tier, by_status = {}, {}
    for lead in master["leads"].values():
        by_tier[lead.get("priority_tier")] = by_tier.get(lead.get("priority_tier"), 0) + 1
        by_status[lead.get("status")] = by_status.get(lead.get("status"), 0) + 1
    print(f"Repository: {repo.root}")
    print(f"Leads: {len(master['leads'])}   do-not-contact entries: {len(supp['entries'])}   updated: {master.get('updated_at')}")
    print("By tier:  ", ", ".join(f"{k}={v}" for k, v in sorted(by_tier.items(), key=lambda kv: str(kv[0]))))
    print("By status:", ", ".join(f"{k}={v}" for k, v in sorted(by_status.items(), key=lambda kv: str(kv[0]))))
    jobs = sorted(repo.jobs.glob("*.json")) if repo.jobs.exists() else []
    open_jobs = [j.stem for j in jobs if read_json(j, {}).get("state") != "done"]
    print(f"Jobs: {len(jobs)} ({len(open_jobs)} open: {', '.join(open_jobs) or 'none'})")


# ---------------------------------------------------------------- jobs
def job_path(repo, name):
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name):
        die("job names may use letters, digits, dot, dash and underscore only")
    return repo.jobs / f"{name}.json"


def job_note(repo, name, step, state, note=None):
    path = job_path(repo, name)
    if not path.exists():
        return
    job = read_json(path, {})
    idx = JOB_STEPS.index(step)
    if state in {"in_progress", "done"}:
        gate = next((s for s in job["steps"][:idx] if s["state"] == "awaiting_approval"), None)
        if gate:
            print(f"WARNING: job {name} step {gate['step']} is still awaiting the user's approval; "
                  f"{step} not marked {state}.")
            return False
    for s in job["steps"]:
        if s["step"] == step:
            s.update({"state": state, "at": now_iso()})
            if note:
                s["note"] = note
    job["updated_at"] = now_iso()
    job["state"] = "done" if all(s["state"] in {"done", "skipped"} for s in job["steps"]) else "open"
    write_json(path, job)
    return True


def cmd_job(repo, args):
    repo.require()
    repo.jobs.mkdir(exist_ok=True)
    if args.job_cmd == "list":
        for p in sorted(repo.jobs.glob("*.json")):
            j = read_json(p, {})
            cur = next((s for s in j["steps"] if s["state"] not in {"done", "skipped"}), None)
            print(f"{p.stem:<30} {j.get('state'):<6} next: {cur['step'] + ' (' + cur['state'] + ')' if cur else '-':<40} "
                  f"updated {j.get('updated_at', '')[:16]}")
        return
    path = job_path(repo, args.name)
    if args.job_cmd == "start":
        if path.exists():
            die(f"job {args.name} already exists; use `job resume {args.name}`")
        cfg_mode = "free"
        if SKILL_MD.exists():
            m = re.search(r"^data_mode:\s*(\w+)", SKILL_MD.read_text(encoding="utf-8"), re.M)
            cfg_mode = m.group(1) if m else cfg_mode
        standing = None
        if args.from_brief:
            standing = read_json(brief_path(repo, args.from_brief), None)
            if standing is None:
                die(f"no standing brief {args.from_brief!r}; see `brief list`")
        brief = args.brief or (standing or {}).get("brief")
        if not brief:
            die("give --brief TEXT or --from-brief NAME")
        targets = dict((standing or {}).get("targets") or {})
        targets.update(targets_from_args(args))
        job = {"name": args.name, "brief": brief, "targets": targets, "data_mode": cfg_mode, "state": "open",
               "created_at": now_iso(), "updated_at": now_iso(), "source_results": {},
               "steps": [{"step": s, "state": "pending", "at": None} for s in JOB_STEPS]}
        if standing:
            job["standing_brief"] = args.from_brief
            for s in job["steps"][:2]:
                s.update({"state": "done", "at": now_iso(),
                          "note": f"standing brief {args.from_brief} approved {standing.get('approved_at', '')[:10]}"})
        write_json(path, job)
        repo.log("job_start", None, args.name, brief=brief, targets=targets, standing_brief=args.from_brief)
        print(f"Job {args.name} started. Targets: {fmt_targets(targets)}")
        print(f"Steps: {', '.join(JOB_STEPS)}" + ("  (intake and plan approval done by the standing brief)" if standing else ""))
        return
    if not path.exists():
        die(f"no job {args.name}")
    job = read_json(path, {})
    if args.job_cmd == "set":
        job.setdefault("targets", {}).update(targets_from_args(args))
        job["updated_at"] = now_iso()
        write_json(path, job)
        repo.log("job_set", None, args.name, targets=job["targets"])
        print(f"{args.name} targets: {fmt_targets(job['targets'])}")
        return
    if args.job_cmd == "source":
        if args.state not in SOURCE_STATES:
            die(f"unknown source state {args.state!r}; use one of: {', '.join(sorted(SOURCE_STATES))}")
        job.setdefault("source_results", {})[args.source] = {"state": args.state, "note": args.note, "at": now_iso()}
        job["updated_at"] = now_iso()
        write_json(path, job)
        repo.log("job_source", None, args.name, source=args.source, state=args.state, note=args.note)
        print(f"{args.name}: source {args.source} -> {args.state}")
        return
    if args.job_cmd == "step":
        if args.step not in JOB_STEPS:
            die(f"unknown step {args.step!r}; steps: {', '.join(JOB_STEPS)}")
        if args.state not in STEP_STATES:
            die(f"unknown state {args.state!r}; states: {', '.join(sorted(STEP_STATES))}")
        if not job_note(repo, args.name, args.step, args.state, args.note):
            sys.exit(1)
        repo.log("job_step", None, args.name, step=args.step, state=args.state, note=args.note)
        print(f"{args.name}: {args.step} -> {args.state}")
        return
    if args.job_cmd in {"show", "resume"}:
        print(f"Job {job['name']} ({job['state']}), data_mode {job.get('data_mode')}, created {job['created_at'][:16]}")
        print(f"Brief: {job.get('brief')}")
        print(f"Targets: {fmt_targets(job.get('targets') or {})}")
        wanted = (job.get("targets") or {}).get("sources") or []
        done = job.get("source_results") or {}
        for src in list(wanted) + [s for s in done if s not in wanted]:
            r = done.get(src) or {"state": "not recorded"}
            print(f"  source {src:<35} {r['state']:<12} {(r.get('note') or '')[:60]}")
        for s in job["steps"]:
            mark = {"done": "x", "skipped": "-", "in_progress": ">", "awaiting_approval": "?", "blocked": "!"}.get(s["state"], " ")
            print(f"  [{mark}] {s['step']:<22} {s['state']:<18} {(s.get('note') or '')[:80]}")
        if args.job_cmd == "resume":
            cur = next((s for s in job["steps"] if s["state"] not in {"done", "skipped"}), None)
            if cur is None:
                print("All steps done.")
            elif cur["state"] == "awaiting_approval":
                print(f"\nWaiting on the user to approve: {cur['step']}. Ask them before continuing.")
            elif cur["state"] == "blocked":
                print(f"\nBlocked at {cur['step']}: {cur.get('note')}. Resolve this first.")
            else:
                print(f"\nResume at: {cur['step']}")

SOURCE_STATES = {"used", "blocked", "no_results", "skipped"}
TARGET_FIELDS = ("country", "city", "industry", "size", "count", "sources")


def targets_from_args(args):
    out = {}
    for f in TARGET_FIELDS:
        v = getattr(args, f, None)
        if v is None:
            continue
        if f == "sources":
            v = [s.strip() for s in v.split(",") if s.strip()]
        out[f] = v
    return out


def fmt_targets(t):
    return ", ".join(f"{k}={','.join(v) if isinstance(v, list) else v}" for k, v in t.items() if v) or "none set"


def add_target_args(p):
    p.add_argument("--country")
    p.add_argument("--city", help="city or emirate to stay inside; leads elsewhere are flagged in reports")
    p.add_argument("--industry")
    p.add_argument("--size", choices=["micro", "small", "mid", "large", "any"],
                   help="target company size band (see references/lead-quality-framework.md)")
    p.add_argument("--count", type=int, help="how many qualified leads are wanted")
    p.add_argument("--sources", help='comma-separated sites the user wants searched, e.g. "dubaichamber.com,yellowpages-uae.com"')


# ---------------------------------------------------------------- standing briefs
def brief_path(repo, name):
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name):
        die("brief names may use letters, digits, dot, dash and underscore only")
    return repo.root / "briefs" / f"{name}.json"


def brief_local(iso_utc):
    """UTC ISO string -> naive local datetime (schedules use the computer's local time)."""
    if not iso_utc:
        return None
    return datetime.fromisoformat(iso_utc.replace("Z", "+00:00")).astimezone().replace(tzinfo=None)


def brief_state(b, now):
    """(state, slot, next) where state is due | running | not_due | paused | manual."""
    s = b.get("schedule")
    if not isinstance(s, dict):
        return "manual", None, None
    nxt = S.next_slot(s, now)
    if b.get("paused"):
        return "paused", None, nxt
    run = b.get("current_run")
    if run:
        started = datetime.fromisoformat(run["started_local"])
        if now - started < timedelta(hours=6):
            return "running", datetime.fromisoformat(run["slot"]), nxt
    slot = S.last_slot(s, now)
    approved = brief_local(b.get("approved_at"))
    done = datetime.fromisoformat(b["last_done_slot"]) if b.get("last_done_slot") else None
    if slot and (approved is None or slot > approved - S.GRACE) and (done is None or slot > done):
        return "due", slot, nxt
    return "not_due", slot, nxt


def brief_digest(repo, b, job):
    """Plain-language digest of one run, built only from saved records and the event log."""
    master = read_json(repo.master_path, {"leads": {}})["leads"]
    by_id = {l["lead_id"]: l for l in master.values()}
    added, changed, seen = [], [], 0
    if repo.events_path.exists():
        for line in repo.events_path.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("job") != job["name"]:
                continue
            if e.get("action") == "added":
                added.append(e["lead_id"])
            elif e.get("action") == "updated" and e.get("tier_from") != e.get("tier_to"):
                changed.append((e["lead_id"], e.get("tier_from"), e.get("tier_to")))
            elif e.get("action") == "seen":
                seen += 1
    label = {"A": "Priority A", "B": "Priority B", "research_queue": "needs research", "disqualify": "not a fit",
             "suppress": "do not contact"}
    count = lambda tier: sum(1 for i in added if by_id.get(i, {}).get("priority_tier") == tier)
    lines = [f"Scheduled search {b['name']}, run {job['name']}, finished {S.fmt(datetime.now())}", ""]
    if added:
        lines.append(f"New leads: {len(added)} ({count('A')} Priority A, {count('B')} Priority B, "
                     f"{count('research_queue')} need more research).")
    else:
        lines.append("No new leads this run.")
    want = (b.get("targets") or {}).get("count")
    if want and len(added) < int(want):
        lines.append(f"The brief asks for {want} per run; only {len(added)} new companies fitted.")
    top = [by_id[i] for i in added if by_id.get(i, {}).get("priority_tier") in {"A", "B"}
           and by_id[i].get("status") in {"qualified", "needs_human_review"}]
    top.sort(key=lambda l: (l.get("priority_tier") != "A", -(l.get("scores", {}).get("icp_fit", {}).get("total") or 0)))
    if top:
        lines += ["", "Contact first:"]
        for l in top[:3]:
            city = next((x.get("city") for x in l.get("locations", []) if x.get("city")), "")
            lines.append(f"- {l['company']['name']}{f' ({city})' if city else ''}: {l.get('recommended_next_action') or 'see report'}")
    if changed:
        lines += ["", "Changed priority:"]
        for i, a, z in changed:
            lines.append(f"- {by_id.get(i, {}).get('company', {}).get('name', i)}: was {label.get(a, a)}, now {label.get(z, z)}")
    if seen:
        lines.append(f"Already known and unchanged: {seen}.")
    bad = {k: v for k, v in (job.get("source_results") or {}).items() if v.get("state") in {"blocked", "no_results"}}
    if bad:
        lines += ["", "Sources that didn't work: " + ", ".join(
            f"{k} ({'blocked' if v['state'] == 'blocked' else 'nothing found'})" for k, v in bad.items())]
    rdir = repo.root / "reports"
    lines += ["", "Nobody has been contacted.", "", f"Report: {rdir / (job['name'] + '.html')}",
              f"All leads: {rdir / 'dashboard.html'}"]
    return lines, {"added": len(added), "A": count("A"), "B": count("B"), "changed": len(changed), "seen": seen}


def cmd_brief(repo, args):
    repo.require()
    bdir = repo.root / "briefs"
    bdir.mkdir(exist_ok=True)
    now = datetime.now()
    if args.brief_cmd in {"list", "due"}:
        rows = []
        for p in sorted(bdir.glob("*.json")):
            b = read_json(p, {})
            st, slot, nxt = brief_state(b, now)
            rows.append((p.stem, st, b, slot, nxt))
        if args.brief_cmd == "due":
            due = [r for r in rows if r[1] == "due"]
            if not due:
                print("Nothing is due." + "".join(f"\n  {n}: next {S.fmt(x)}" for n, st, b, s, x in rows if st == "not_due"))
            for n, st, b, slot, nxt in due:
                print(f"DUE  {n}  (slot {S.fmt(slot)})  run: brief start {n}")
            for n, st, b, slot, nxt in rows:
                if st == "running":
                    print(f"RUNNING  {n}: started {b['current_run']['started_local'][:16]}; resume job {b['current_run']['job']}")
            return
        if not rows:
            print("No standing briefs yet. Save one with: brief save NAME --brief TEXT --every weekly --day mon --time 09:00")
        for n, st, b, slot, nxt in rows:
            sched = b["schedule"]["text"] if isinstance(b.get("schedule"), dict) else (b.get("schedule") or "no schedule")
            fin = (b.get("runs") or [{}])[-1].get("finished_local")
            last = S.fmt(datetime.fromisoformat(fin)) if fin else "never"
            print(f"{n:<26} {st:<8} {sched:<32} last run {last:<17} next {S.fmt(nxt) if st not in {'paused', 'manual'} else '-'}")
        return
    path = brief_path(repo, args.name)
    if args.brief_cmd == "save":
        b = read_json(path, {})
        sched = b.get("schedule") if isinstance(b.get("schedule"), dict) else None
        if args.every:
            try:
                sched = S.make_schedule(args.every, args.day, args.time or "09:00", args.day_of_month)
            except ValueError as e:
                die(str(e))
        elif args.schedule:
            sched = args.schedule  # plain words only: the user's own scheduler decides; `due` cannot track it
        b.update({"name": args.name, "brief": args.brief, "targets": targets_from_args(args), "schedule": sched,
                  "approved_at": now_iso(), "paused": False,
                  "rules": "find, score, save and report only; never contact prospects; no paid calls; "
                           "stay inside targets; stop and report if blocked"})
        b.setdefault("runs", [])
        write_json(path, b)
        repo.log("brief_saved", None, None, brief=args.name, targets=b["targets"], schedule=sched)
        print(f"Saved standing brief {args.name}: {fmt_targets(b['targets'])}")
        if isinstance(sched, dict):
            st, slot, nxt = brief_state(b, now)
            first = f"due now (slot {S.fmt(slot)})" if st == "due" else S.fmt(nxt)
            print(f"Runs {sched['text']} (computer's local time); first run {first}.")
            print(f"Next: brief setup {args.name}  (prints how to schedule it in the user's tool)")
        else:
            print("No timing given: add --every daily|weekdays|weekly|monthly --time HH:MM so runs can be tracked.")
        return
    if not path.exists():
        die(f"no standing brief {args.name}; see `brief list`")
    b = read_json(path, {})
    if args.brief_cmd == "show":
        st, slot, nxt = brief_state(b, now)
        print(json.dumps(dict(b, state=st, next_run=S.fmt(nxt)), indent=2, ensure_ascii=False))
        return
    if args.brief_cmd == "history":
        runs = b.get("runs") or []
        if not runs:
            print(f"{args.name} has not run yet.")
        for r in runs:
            s = r.get("summary") or {}
            print(f"{S.fmt(datetime.fromisoformat(r.get('finished_local') or r['started_local']))}  {r['job']:<34} new {s.get('added', '-')}"
                  f"  (A {s.get('A', '-')}, B {s.get('B', '-')})  priority changes {s.get('changed', '-')}")
        return
    if args.brief_cmd == "setup":
        if not isinstance(b.get("schedule"), dict):
            die(f"{args.name} has no timing; save it again with --every and --time first")
        print(S.setup_text(args.name, b["schedule"], args.tool))
        return
    if args.brief_cmd in {"pause", "resume"}:
        b["paused"] = args.brief_cmd == "pause"
        if not b["paused"]:
            b["approved_at"] = now_iso()  # slots missed while paused are not run on resume
        write_json(path, b)
        repo.log(f"brief_{args.brief_cmd}", None, None, brief=args.name)
        print(f"{args.name} {'paused: scheduled runs will do nothing until you resume it' if b['paused'] else 'resumed'}"
              + ("" if b["paused"] else f"; next run {S.fmt(S.next_slot(b['schedule'], now)) if isinstance(b.get('schedule'), dict) else '-'}"))
        return
    if args.brief_cmd == "delete":
        dest = repo.root / "backups" / f"brief-{args.name}-{now.strftime('%Y%m%d%H%M%S')}.json"
        dest.parent.mkdir(exist_ok=True)
        shutil.move(str(path), dest)
        repo.log("brief_deleted", None, None, brief=args.name, kept_copy=str(dest))
        print(f"Deleted standing brief {args.name} (a copy is in {dest}).")
        print("Also remove its entry from the scheduler that runs it, or that scheduler will keep starting empty runs.")
        return
    if args.brief_cmd == "start":
        st, slot, nxt = brief_state(b, now)
        if st == "paused":
            print(f"{args.name} is paused; nothing to do. Next slot after resuming: {S.fmt(nxt)}")
            return
        if st == "running":
            print(f"{args.name} is already running as job {b['current_run']['job']}; continue that job.")
            return
        if st == "not_due" and not args.now:
            print(f"Not due: {args.name} last ran for {S.fmt(slot)}; next run {S.fmt(nxt)}. Nothing to do.")
            return
        if st == "manual" and not args.now:
            # timing kept only by the outside scheduler: run at most once per day
            ran = [r for r in b.get("runs") or [] if (r.get("finished_local") or "")[:10] == now.date().isoformat()]
            if ran:
                print(f"{args.name} already ran today ({ran[-1]['job']}). Nothing to do.")
                return
            st, slot = "due", datetime(now.year, now.month, now.day)
        jname = f"{args.name}-{slot.strftime('%Y-%m-%d')}" + ("" if st == "due" else f"-{now.strftime('%H%M')}")
        if job_path(repo, jname).exists():
            j = read_json(job_path(repo, jname), {})
            if j.get("state") == "done":
                if st == "due":
                    b["last_done_slot"] = slot.isoformat(timespec="minutes")  # repair: run finished, brief not updated
                    write_json(path, b)
                print(f"Job {jname} already finished for this slot. Nothing to do.")
                return
            print(f"Resuming job {jname}.")
        else:
            ns = argparse.Namespace(job_cmd="start", name=jname, brief=None, from_brief=args.name,
                                    **{f: None for f in TARGET_FIELDS})
            cmd_job(repo, ns)
        b["current_run"] = {"job": jname, "slot": slot.isoformat(timespec="minutes"),
                            "started_local": now.isoformat(timespec="minutes")}
        write_json(path, b)
        repo.log("brief_run_started", None, jname, brief=args.name, slot=b["current_run"]["slot"])
        print(f"Run the normal flow inside the brief, merge with --job {jname}, then: brief finish {args.name}")
        return
    if args.brief_cmd == "finish":
        run = b.get("current_run")
        if not run:
            die(f"{args.name} has no run in progress; start one with `brief start {args.name}`")
        jp = job_path(repo, run["job"])
        job = read_json(jp, {})
        if not any(s["step"] == "repo_merge" and s["state"] == "done" for s in job.get("steps", [])) and not args.force:
            die(f"job {run['job']} has no merge yet: run `merge LEADS --job {run['job']}` first "
                f"(or --force to close a run that found nothing)")
        for s in job.get("steps", []):
            if s["state"] not in {"done", "skipped"}:
                s.update({"state": "done" if s["step"] == "delivered" else "skipped", "at": now_iso()})
        job["state"], job["updated_at"] = "done", now_iso()
        write_json(jp, job)
        lines, summary = brief_digest(repo, b, job)
        rdir = repo.root / "reports"
        rdir.mkdir(exist_ok=True)
        digest = rdir / f"{args.name}-digest.md"
        earlier = ""
        if digest.exists():
            body = digest.read_text(encoding="utf-8").split("\n", 2)[-1]  # drop the title line
            prev, _, rest = body.partition("\n## Earlier runs\n")
            earlier = "\n## Earlier runs\n\n" + "\n\n---\n\n".join(x for x in (prev.strip(), rest.strip()) if x)
        digest.write_text(f"# {args.name}: latest run\n\n" + "\n".join(lines) + "\n" + earlier.rstrip() + "\n",
                          encoding="utf-8")
        b.setdefault("runs", []).append(dict(run, finished_local=now.isoformat(timespec="minutes"), summary=summary))
        b["runs"] = b["runs"][-52:]
        b["last_done_slot"] = run["slot"]
        b.pop("current_run", None)
        write_json(path, b)
        repo.log("brief_run_finished", None, run["job"], brief=args.name, summary=summary)
        with redirect_stdout(io.StringIO()):
            refresh_reports(repo, run["job"])
        print("\n".join(lines))
        print(f"\nDigest: {digest}")
        if isinstance(b.get("schedule"), dict):
            print(f"Next run: {S.fmt(S.next_slot(b['schedule'], now))}")
        if args.notify:
            sent, how = S.notify(f"Leads: {args.name}",
                                 f"{summary['added']} new ({summary['A']} A, {summary['B']} B). Report in lead-intelligence-data/reports.")
            print(f"Notification: {'sent (' + how + ')' if sent else 'not sent: ' + how}")
        return


# ---------------------------------------------------------------- reports and dashboard
def lead_jobs(repo):
    """lead_id -> {job: how} from the event history (added / updated / seen)."""
    out = {}
    if not repo.events_path.exists():
        return out
    for line in repo.events_path.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("job") and e.get("lead_id") and e.get("action") in {"added", "updated", "seen"}:
            out.setdefault(e["lead_id"], {}).setdefault(e["job"], e["action"])
    return out


def clean_city(loc):
    """City for filters: the city field if it is a plain name, else the state/emirate."""
    c = (loc.get("city") or "").strip()
    if c and c.lower() != "unknown" and len(c) <= 30 and not re.search(r"[\d(),;\-\u2013\u2014\ufffd]", c):
        return c
    s = (loc.get("state_emirate") or "").strip()
    return s if s and s.lower() != "unknown" else None


def lead_row(lead, jobs, job_targets):
    comp = lead.get("company") or {}
    locs = lead.get("locations") or []
    sc = lead.get("scores") or {}
    srcs = {s.get("source_id"): s for s in lead.get("sources") or []}
    def src_url(s):
        sid = s.get("source_id") or (s.get("source_ids") or [None])[0]
        return (srcs.get(sid) or {}).get("source_url")
    contacts = []
    for c in lead.get("contacts") or []:
        e, p = c.get("business_email") or {}, c.get("business_phone") or {}
        contacts.append({"name": c.get("name"), "title": c.get("title_exact"), "type": c.get("role_normalized"),
                         "authority": c.get("authority_level"), "email": e.get("value"),
                         "email_status": e.get("verification_status"), "phone": p.get("value"),
                         "phone_status": p.get("verification_status"),
                         "permission": c.get("outreach_permission")})
    named = [c for c in contacts if c["name"]]
    best = named[0] if named else (contacts[0] if contacts else {})
    places = " ".join(" ".join(str(l.get(k) or "") for k in ("city", "state_emirate", "address_original"))
                      for l in locs).lower()
    outside = [j for j in jobs if (job_targets.get(j) or {}).get("city")
               and job_targets[j]["city"].lower() not in places]
    def dims(score):
        b = (score or {}).get("breakdown") or []
        if isinstance(b, dict):
            b = [dict(v, dimension=k) for k, v in b.items() if isinstance(v, dict)]
        return [{"dim": d.get("dimension"), "points": d.get("points"), "max": d.get("max"),
                 "evidence": d.get("evidence")} for d in b]
    return {
        "id": lead.get("lead_id"), "key": lead.get("dedupe_key"), "company": comp.get("name"),
        "website": comp.get("website"), "industry": comp.get("industry"), "size": comp.get("employee_range"), "category": comp.get("business_category"),
        "description": comp.get("description"), "parent": comp.get("parent_company"),
        "city": clean_city(locs[0]) if locs else None,
        "cities": sorted({c for c in (clean_city(l) for l in locs) if c}),
        "country": locs[0].get("country") if locs else None,
        "locations": [", ".join(str(l.get(k)) for k in ("address_original", "city", "state_emirate") if l.get(k))
                      for l in locs],
        "tier": lead.get("priority_tier"), "status": lead.get("status"),
        "fit": (sc.get("icp_fit") or {}).get("total"), "data": (sc.get("data_confidence") or {}).get("total"),
        "signals": (sc.get("buying_signal_strength") or {}).get("total"),
        "fit_dims": dims(sc.get("icp_fit")), "data_dims": dims(sc.get("data_confidence")),
        "why": (lead.get("service_fit") or [{}])[0].get("potential_implication"),
        "service_fit": [{"fact": f.get("observed_fact"), "implication": f.get("potential_implication"),
                         "level": f.get("fit_level"), "confidence": f.get("confidence"), "service": f.get("service")}
                        for f in lead.get("service_fit") or []],
        "signal_list": [{"type": s.get("signal") or s.get("signal_type"), "summary": s.get("description"),
                         "date": s.get("observed_at"), "url": src_url(s)}
                        for s in lead.get("buying_signals") or []],
        "contact": best.get("name") or ("general contact" if best else None), "contact_title": best.get("title"),
        "email": next((c["email"] for c in contacts if c["email"]), None),
        "phone": next((c["phone"] for c in contacts if c["phone"]), None),
        "contacts": contacts, "has_named": bool(named),
        "next": lead.get("recommended_next_action"), "notes": lead.get("notes"),
        "unknowns": lead.get("unknowns") or [],
        "sources": [{"id": s.get("source_id"), "name": s.get("source_name"), "url": s.get("source_url"),
                     "type": s.get("source_type"), "date": s.get("retrieved_at")} for s in lead.get("sources") or []],
        "researched": (lead.get("last_researched_at") or "")[:10],
        "sessions": jobs, "outside_target": outside,
        "history": [{"at": (h.get("at") or "")[:10], "tier": h.get("priority_tier"),
                     "fit": h.get("icp_fit"), "data": h.get("data_confidence")} for h in lead.get("score_history") or []],
    }


def build_report_data(repo, focus_job=None):
    master, supp = repo.load()
    jobs = {}
    if repo.jobs.exists():
        for p in sorted(repo.jobs.glob("*.json")):
            j = read_json(p, {})
            jobs[p.stem] = {"name": p.stem, "brief": j.get("brief"), "targets": j.get("targets") or {},
                            "state": j.get("state"), "created": (j.get("created_at") or "")[:10],
                            "updated": (j.get("updated_at") or "")[:16].replace("T", " "),
                            "standing_brief": j.get("standing_brief"),
                            "sources": j.get("source_results") or {},
                            "steps": [{"step": s["step"], "state": s["state"], "note": s.get("note")}
                                      for s in j.get("steps") or []]}
    membership = lead_jobs(repo)
    targets = {k: v["targets"] for k, v in jobs.items()}
    leads = [lead_row(l, membership.get(l.get("lead_id"), {}), targets) for l in master["leads"].values()
             if l.get("status") != "suppressed" and not suppressed_match(l, supp)]
    leads.sort(key=lambda r: ({"A": 0, "B": 1}.get(r["tier"], 2), -(r["fit"] or 0) - (r["data"] or 0)))
    return {"generated_at": now_iso(), "focus_job": focus_job, "jobs": jobs, "leads": leads,
            "suppressed_count": len(supp["entries"])}


def write_dashboard(data, out):
    tpl = (SKILL_MD.parent / "templates" / "dashboard.html").read_text(encoding="utf-8")
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(tpl.replace("__LEAD_DATA__", blob), encoding="utf-8")
    os.replace(tmp, out)


def write_session_csv(rows, out):
    cols = ["id", "company", "website", "city", "tier", "status", "fit", "data", "signals", "contact",
            "contact_title", "email", "phone", "next", "session_result", "outside_target_area"]
    with out.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(dict(r, session_result=r["session_result"], outside_target_area="yes" if r["outside_target"] else ""))


def refresh_reports(repo, job=None, verbose=False):
    if not (SKILL_MD.parent / "templates" / "dashboard.html").exists() or not repo.master_path.exists():
        return
    data = build_report_data(repo)
    rdir = repo.root / "reports"
    write_dashboard(data, rdir / "dashboard.html")
    msg = [f"Dashboard: {rdir / 'dashboard.html'}"]
    # keep every earlier session report in step too (opt-outs, status changes, updated details)
    for name in data["jobs"]:
        if name != job and (rdir / f"{name}.html").exists():
            rows = [dict(r, session_result=r["sessions"][name]) for r in data["leads"] if name in r["sessions"]]
            write_dashboard(dict(data, focus_job=name), rdir / f"{name}.html")
            write_session_csv(rows, rdir / f"{name}.csv")
    if job and job in data["jobs"]:
        rows = [dict(r, session_result=r["sessions"][job]) for r in data["leads"] if job in r["sessions"]]
        write_dashboard(dict(data, focus_job=job), rdir / f"{job}.html")
        write_session_csv(rows, rdir / f"{job}.csv")
        msg += [f"Session report: {rdir / (job + '.html')}", f"Session CSV: {rdir / (job + '.csv')} ({len(rows)} lead(s))"]
    print("\n".join(msg) if verbose or job else msg[0])


def cmd_report(repo, args):
    repo.require()
    if args.job and not job_path(repo, args.job).exists():
        die(f"no job {args.job}")
    refresh_reports(repo, args.job, verbose=True)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", help="data folder (default: LEAD_DATA_DIR, SKILL.md data_dir, ~/lead-intelligence-data)")
    ap.add_argument("--job", help="job name to attach to the event log")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data", default=argparse.SUPPRESS)
    common.add_argument("--job", default=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", parents=[common])
    p = sub.add_parser("check", parents=[common])
    p.add_argument("file", nargs="?")
    for f in ("--website", "--name", "--city", "--email", "--phone", "--out"):
        p.add_argument(f)
    p = sub.add_parser("merge", parents=[common])
    p.add_argument("file")
    p.add_argument("--force", action="store_true", help="merge records even if validation finds errors")
    p = sub.add_parser("status", parents=[common])
    p.add_argument("lead_id")
    p.add_argument("new_status")
    p.add_argument("--note")
    for name in ("suppress", "unsuppress"):
        p = sub.add_parser(name, parents=[common])
        p.add_argument("--domain")
        p.add_argument("--email")
        p.add_argument("--phone")
        p.add_argument("--reason", required=True)
    sub.add_parser("stale", parents=[common])
    p = sub.add_parser("show", parents=[common])
    p.add_argument("lead_id", nargs="?")
    p.add_argument("--domain")
    p = sub.add_parser("list", parents=[common])
    p.add_argument("--tier")
    p.add_argument("--status")
    p = sub.add_parser("export", parents=[common])
    p.add_argument("--out", required=True)
    p.add_argument("--format", choices=["csv", "json"], default="csv")
    p.add_argument("--tier")
    p.add_argument("--status")
    p.add_argument("--outreach-ready", action="store_true")
    sub.add_parser("stats", parents=[common])
    p = sub.add_parser("job", parents=[common])
    jsub = p.add_subparsers(dest="job_cmd", required=True)
    q = jsub.add_parser("start", parents=[common])
    q.add_argument("name")
    q.add_argument("--brief")
    q.add_argument("--from-brief", help="start from a saved standing brief")
    add_target_args(q)
    q = jsub.add_parser("set", parents=[common])
    q.add_argument("name")
    add_target_args(q)
    q = jsub.add_parser("source", parents=[common])
    q.add_argument("name")
    q.add_argument("source")
    q.add_argument("state")
    q.add_argument("--note")
    q = jsub.add_parser("step", parents=[common])
    q.add_argument("name")
    q.add_argument("step")
    q.add_argument("state")
    q.add_argument("--note")
    for n in ("show", "resume"):
        q = jsub.add_parser(n, parents=[common])
        q.add_argument("name")
    jsub.add_parser("list", parents=[common])
    p = sub.add_parser("brief", parents=[common])
    bsub = p.add_subparsers(dest="brief_cmd", required=True)
    q = bsub.add_parser("save", parents=[common])
    q.add_argument("name")
    q.add_argument("--brief", required=True)
    q.add_argument("--every", choices=S.EVERY, help="how often it runs")
    q.add_argument("--day", help="weekly: mon..sun")
    q.add_argument("--day-of-month", type=int, help="monthly: 1..28")
    q.add_argument("--time", help="HH:MM, the computer's local time (default 09:00)")
    q.add_argument("--schedule", help='plain words only, if the timing is managed elsewhere (not tracked)')
    add_target_args(q)
    bsub.add_parser("list", parents=[common])
    bsub.add_parser("due", parents=[common])
    for n in ("show", "history", "pause", "resume", "delete", "finish", "start", "setup"):
        q = bsub.add_parser(n, parents=[common])
        q.add_argument("name")
        if n == "start":
            q.add_argument("--now", action="store_true", help="run even though it is not due (user asked)")
        if n == "finish":
            q.add_argument("--notify", action="store_true", help="also show a desktop notification")
            q.add_argument("--force", action="store_true", help="close a run that merged nothing")
        if n == "setup":
            q.add_argument("--tool", choices=["claude-desktop", "claude-code", "codex", "antigravity", "cursor",
                                              "windows", "cron", "launchd", "other"])
    p = sub.add_parser("report", parents=[common])

    args = ap.parse_args()
    repo = Repo(data_dir(args.data))
    {"init": cmd_init, "check": cmd_check, "merge": cmd_merge, "status": cmd_status, "suppress": cmd_suppress,
     "unsuppress": cmd_unsuppress, "stale": cmd_stale, "show": cmd_show, "list": cmd_list, "export": cmd_export,
     "stats": cmd_stats, "job": cmd_job, "brief": cmd_brief, "report": cmd_report}[args.cmd](repo, args)
    if args.cmd in {"status", "suppress", "unsuppress"}:
        refresh_reports(repo, getattr(args, "job", None))


if __name__ == "__main__":
    main()
