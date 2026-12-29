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
  apply  FILE                            apply a changes file exported from the dashboard (status moves,
                                         notes, follow-ups); rules re-checked; safe to run twice
  report [--job NAME]                    rebuild reports/dashboard.html (all leads, filters);
                                         with --job also reports/<job>.html and reports/<job>.csv
                                         (runs automatically after merge, status and suppress)
"""
import argparse
import base64
import copy
import csv
import hashlib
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


norm_phone, norm_name = V.norm_phone, V.norm_name


def csv_safe(v):
    """Stop spreadsheets from running a cell as a formula. Plain phone numbers (+971 4 ...) stay as they are."""
    if isinstance(v, str) and re.match(r"\s*[=+\-@\t\r]", v) and not re.fullmatch(r"\+?[\d\s().-]+", v):
        return "'" + v
    return v


def make_key(rec):
    if rec.get("dedupe_key"):
        key = rec["dedupe_key"].strip().lower()
        if not key.startswith("|"):  # older versions wrote "|city" for names in non-Latin scripts
            return key
    company = rec.get("company") or rec
    dom = V.normalize_domain(company.get("website"))
    if dom:
        return dom
    city = ""
    locs = rec.get("locations") or []
    if locs:
        city = locs[0].get("city") or ""
    city = city or rec.get("city") or ""
    return V.name_key(company.get("name"), city)


def lead_domains(lead):
    """Website domains of a lead or candidate: its key (when that is a domain) and its website."""
    key = make_key(lead)
    company = lead.get("company") or lead
    return {key if key and "|" not in key else None, V.normalize_domain(company.get("website"))} - {None, ""}


def lead_cities(lead):
    return {norm_name(l.get("city")) for l in lead.get("locations") or []} | {norm_name(lead.get("city"))} - {""}


def find_existing(master, rec, key):
    """(stored key, other possible matches) for a record. The key decides; when either side has no website,
    the same name in the same city decides. Different websites, branches and unclear cases are never joined."""
    leads = master["leads"]
    if key in leads:
        return key, []
    name = norm_name((rec.get("company") or rec).get("name"))
    cities, doms = lead_cities(rec) - {""}, lead_domains(rec)
    if not name or not cities or rec.get("parent_lead_id"):
        return None, []
    hits = [k for k, l in leads.items()
            if not l.get("parent_lead_id") and not (doms and lead_domains(l))
            and norm_name((l.get("company") or {}).get("name")) == name and cities & lead_cities(l)]
    return (hits[0], []) if len(hits) == 1 else (None, [leads[k]["lead_id"] for k in hits])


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
        if os.name != "nt":  # contact details: only this account may read them (Windows home folders already are)
            os.chmod(self.root, 0o700)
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


# Mail services many unrelated people share: blocking one as a domain would block them all.
SHARED_MAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "msn.com", "yahoo.com",
               "ymail.com", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com", "zoho.com",
               "yandex.com", "rediffmail.com", "eim.ae", "emirates.net.ae"}


def in_domain(domain, blocked):
    return bool(domain) and (domain == blocked or domain.endswith("." + blocked))


def email_in_domain(email, blocked):
    return bool(email) and blocked not in SHARED_MAIL and in_domain(email.rsplit("@", 1)[-1], blocked)


def suppressed_match(lead_or_candidate, supp):
    domains = lead_domains(lead_or_candidate)
    emails = lead_emails(lead_or_candidate) | {norm_email(lead_or_candidate.get("email"))} - {None}
    phones = lead_phones(lead_or_candidate) | {norm_phone(lead_or_candidate.get("phone"))} - {None}
    for e in supp["entries"]:
        if e["type"] == "domain" and (any(in_domain(d, e["value"]) for d in domains) or
                                      any(email_in_domain(m, e["value"]) for m in emails)):
            return e
        if e["type"] == "email" and e["value"] in emails:
            return e
        if e["type"] == "phone" and any(V.same_phone(e["value"], p) for p in phones):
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


def record_approval(lead, approval):
    """Record the user's own approval from the dashboard checklist. The caller has already checked the
    do-not-contact list. Returns a reason if it is refused; the lead is only changed when it is accepted."""
    if not isinstance(approval, dict):
        return "the approval checklist is missing"
    if approval.get("allowed") is not True or approval.get("no_opt_out") is not True:
        return "both checks in the approval checklist must be confirmed"
    if (lead.get("compliance") or {}).get("outreach_approval") == "rejected":
        return "outreach to this lead was rejected earlier; ask your agent to review that decision first"

    def details(c):
        return (norm_email((c.get("business_email") or {}).get("value")),
                norm_phone((c.get("business_phone") or {}).get("value")))
    contacts = lead.get("contacts") or []
    chosen = []
    for want in approval.get("contacts") or []:
        want = want if isinstance(want, dict) else {}
        found = [c for c in contacts if (c.get("name") or None) == (want.get("name") or None)
                 and details(c) == (norm_email(want.get("email")), norm_phone(want.get("phone")))]
        if not found:
            return "a chosen contact has changed since the dashboard was made; reopen it and approve again"
        chosen += [c for c in found if c not in chosen]
    if not any(any(details(c)) for c in chosen):
        return "choose at least one contact with an email or phone"
    for c in chosen:
        email, phone = details(c)
        for other in contacts:
            oemail, ophone = details(other)
            if other.get("outreach_permission") in BLOCKED_PERMISSIONS and (
                    other is c or (email and email == oemail) or (phone and ophone and V.same_phone(phone, ophone))):
                return f"{c.get('name') or 'the general contact'} has opted out or is blocked"
    at = now_iso()
    for c in chosen:
        c["outreach_permission"] = "permitted"
    lead["compliance"] = dict(lead.get("compliance") or {}, outreach_approval="approved", suppression_checked=True,
                              suppression_checked_at=at, approved_at=at,
                              approved_by=str(approval.get("by") or "").strip()[:200] or "dashboard user")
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


CHECKED = {"syntax_checked", "domain_checked", "deliverability_checked", "phone_format_checked", "company_confirmed"}


def is_empty(v):
    return v is None or v == "" or v == [] or v == {}


def merge_field(of, nf):
    """Combine two records of the same email or phone value: keep an earlier check the new research did not repeat."""
    out = dict(of, **{k: v for k, v in nf.items() if not is_empty(v)})
    out["source_ids"] = list(dict.fromkeys((of.get("source_ids") or []) + (nf.get("source_ids") or [])))
    if of.get("verification_status") in CHECKED and nf.get("verification_status") not in CHECKED | {"stale", "conflicting"}:
        out["verification_status"] = of["verification_status"]
    return out


def merge_contacts(old_contacts, new_contacts, sources_by_id, notes):
    result = [copy.deepcopy(c) for c in old_contacts]
    for nc in new_contacts:
        nc = copy.deepcopy(nc)
        nname, nemail = contact_key(nc)
        nphone = norm_phone((nc.get("business_phone") or {}).get("value"))
        match = None
        for oc in result:
            oname, oemail = contact_key(oc)
            ophone = norm_phone((oc.get("business_phone") or {}).get("value"))
            if bool(nname) != bool(oname) and "general_contact" in {nc.get("role_normalized"), oc.get("role_normalized")}:
                continue  # a named person who shares the general inbox is still a separate contact
            if (nname and nname == oname) or (nemail and nemail == oemail) \
                    or (not nname and not oname and V.same_phone(nphone, ophone)) \
                    or (not (nname or nemail or nphone or oname or oemail or ophone)
                        and nc.get("role_normalized") == oc.get("role_normalized")):
                match = oc
                break
        if match is None:
            blocked = next((c["outreach_permission"] for c in result if nemail and contact_key(c)[1] == nemail
                            and c.get("outreach_permission") in BLOCKED_PERMISSIONS), None)
            if blocked:
                nc["outreach_permission"] = blocked
            result.append(nc)
            continue
        # Opt-outs are permanent, and new research that did not review permission never undoes a review.
        if match.get("outreach_permission") in BLOCKED_PERMISSIONS or \
                nc.get("outreach_permission") in {None, "not_reviewed"}:
            nc["outreach_permission"] = match.get("outreach_permission") or "not_reviewed"
        for fkey in ("business_email", "business_phone"):
            of, nf = match.get(fkey) or {}, nc.get(fkey) or {}
            ov, nv = of.get("value"), nf.get("value")
            if not ov:
                continue
            if not nv:
                nc[fkey] = of
                notes.append(f"kept saved {fkey} {ov!r}: this research did not find one")
            elif norm_email(ov) == norm_email(nv) if fkey == "business_email" else norm_phone(ov) == norm_phone(nv):
                nc[fkey] = merge_field(of, nf)
            elif is_official(of, sources_by_id) and not is_official(nf, sources_by_id):
                alts = of.setdefault("alternatives", [])
                if not any(a.get("value") == nv for a in alts):
                    alts.append({"value": nv, "source_ids": nf.get("source_ids", [])})
                notes.append(f"kept official {fkey} {ov!r}; new value stored as alternative")
                nc[fkey] = of
        same_title = not nc.get("title_exact") or norm_name(nc.get("title_exact")) == norm_name(match.get("title_exact"))
        if same_title and nc.get("authority_level") in {None, "unknown"} and match.get("authority_level"):
            nc["authority_level"] = match["authority_level"]
            nc["authority_rationale"] = match.get("authority_rationale")
        match.update({k: v for k, v in nc.items() if not is_empty(v) or k not in match})
    return result


def merge_notes(old, new):
    """Saved notes (calls, dashboard notes) are never replaced; new text is added once, with its date."""
    old, new = (old or "").strip(), (new or "").strip()
    if not new or new in old:
        return old or None
    return f"{old}\n[{now_iso()[:10]}] {new}" if old else new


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

    for k in ("service_fit", "buying_signals", "scores", "priority_tier"):
        if k in body:
            merged[k] = body[k]
    # new research replaces a value only when it found one
    for k in ("company", "field_provenance"):
        if k in body:
            merged[k] = dict(stored.get(k) or {}, **{f: v for f, v in (body[k] or {}).items()
                                                     if not is_empty(v) or f not in (stored.get(k) or {})})
    for k in ("recommended_next_action", "last_researched_at"):
        if not is_empty(body.get(k)):
            merged[k] = body[k]
    if not stored.get("locations") or any(l.get("city") or l.get("address_original") for l in body.get("locations") or []):
        merged["locations"] = body.get("locations") or []
    if "notes" in stored or "notes" in body:
        merged["notes"] = merge_notes(stored.get("notes"), body.get("notes"))
    merged["contacts"] = merge_contacts(stored.get("contacts") or [], body.get("contacts") or [], sources_by_id, notes)

    # a compliance decision stays until someone makes a new one; "not reviewed" is not a decision
    comp = dict(stored.get("compliance") or {})
    for k, v in (body.get("compliance") or {}).items():
        undecided = is_empty(v) or (k == "outreach_approval" and v == "not_reviewed") or \
            (k == "suppression_checked" and not v) or k == "notes"
        if not undecided or is_empty(comp.get(k)):
            comp[k] = v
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
    dom = V.normalize_domain((merged.get("company") or {}).get("website"))
    if dom and "|" in stored["dedupe_key"]:
        merged["dedupe_key"] = dom
        notes.append(f"website found: key changed from {stored['dedupe_key']!r} to {dom!r}")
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
        skey, unclear = find_existing(master, c, key) if key else (None, [])
        stored = master["leads"].get(skey)
        if hit:
            res, detail = "suppressed", f"{hit['type']} {hit['value']}: {hit.get('reason', '')}"
        elif not key:
            res, detail = "no_key", "needs a website, or a name plus city"
        elif stored is None:
            res, detail = "new", f"same name and city as {', '.join(unclear)}: check for a duplicate" if unclear else ""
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
            if not key:
                summary["rejected"] += 1
                print(f"REJECTED {label}: needs a website, or a name plus city")
                continue
            rep = V.Report()
            V.validate_lead(rep, copy.deepcopy(rec), cfg, today)
            if rep.errors and not args.force:
                summary["rejected"] += 1
                print(f"REJECTED {label}: {len(rep.errors)} validation error(s)")
                for e in rep.errors:
                    print("   ", e)
                continue
            hit = suppressed_match(rec, supp)
            skey, unclear = find_existing(master, rec, key)
            stored = master["leads"].get(skey)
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
                if unclear:
                    print(f"   note: same name and city as {', '.join(unclear)}; check for a duplicate")
                repo.log("added", rec["lead_id"], args.job, key=key, status=rec.get("status"),
                         tier=rec.get("priority_tier"))
                continue
            merged, notes = merge_lead(stored, rec, args.job)
            key = merged["dedupe_key"]
            if merged == stored:
                summary["unchanged"] += 1
                print(f"SAME     {stored['lead_id']} {key}")
                if args.job:
                    repo.log("seen", stored["lead_id"], args.job, key=key)
                continue
            if key != skey:
                del master["leads"][skey]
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
    if not val:
        die(f"that is not a usable {typ}")
    if typ == "domain" and val in SHARED_MAIL:
        die(f"{val} is a shared mail service; use --email with the person's full address")
    with locked(repo.root):
        master, supp = repo.load()
        if not any(e["type"] == typ and e["value"] == val for e in supp["entries"]):
            supp["entries"].append({"type": typ, "value": val, "reason": args.reason, "added_at": now_iso()})
            write_json(repo.supp_path, supp)
        changed = []
        for key, lead in master["leads"].items():
            own_domain = typ == "domain" and any(in_domain(d, val) for d in lead_domains(lead))
            if own_domain:
                if lead.get("status") != "suppressed":
                    lead["status"] = "suppressed"
                    changed.append(lead["lead_id"])
            for c in lead.get("contacts") or []:
                e = norm_email((c.get("business_email") or {}).get("value"))
                p = norm_phone((c.get("business_phone") or {}).get("value"))
                if (typ == "email" and e == val) or (typ == "phone" and V.same_phone(p, val)) or \
                        own_domain or (typ == "domain" and email_in_domain(e, val)):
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
        if typ == "phone" and not any(e["type"] == typ and e["value"] == val for e in supp["entries"]):
            same = [e["value"] for e in supp["entries"] if e["type"] == typ and V.same_phone(e["value"], val)]
            if len(same) == 1:  # the same line, saved in another format
                val = same[0]
        supp["entries"] = [e for e in supp["entries"] if not (e["type"] == typ and e["value"] == val)]
        if len(supp["entries"]) == before:
            die(f"{typ} {val} is not on the suppression list")
        write_json(repo.supp_path, supp)
        reopened = []
        if typ == "domain":
            for key, lead in master["leads"].items():
                if any(in_domain(d, val) for d in lead_domains(lead)) and lead.get("status") == "suppressed":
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
                    row = {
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
                        "last_researched_at": lead.get("last_researched_at")}
                    w.writerow({k: csv_safe(v) for k, v in row.items()})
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
        "services": sorted({str(f.get("service")).strip() for f in lead.get("service_fit") or [] if f.get("service")}),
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
        "do_not_contact": bool(contacts) and all(c["permission"] in BLOCKED_PERMISSIONS for c in contacts),
        "compliance_ok": compliance_ok(lead),
        "approval": (lead.get("compliance") or {}).get("outreach_approval"),
        "compliance_note": (lead.get("compliance") or {}).get("notes"),
        "moves": sorted((TRANSITIONS.get(lead.get("status"), set()) | {"disqualified"}) - {lead.get("status")})
                 if lead.get("status") != "suppressed" else [],
        "follow_up": lead.get("follow_up") if isinstance(lead.get("follow_up"), dict) else None,
        "next": lead.get("recommended_next_action"), "notes": lead.get("notes"),
        "unknowns": lead.get("unknowns") or sc.get("unknowns") or [],
        "sources": [{"id": s.get("source_id"), "name": s.get("source_name"), "url": s.get("source_url"),
                     "type": s.get("source_type"), "date": s.get("retrieved_at")} for s in lead.get("sources") or []],
        "researched": (lead.get("last_researched_at") or "")[:10],
        "sessions": jobs, "outside_target": outside,
        "history": [{"at": (h.get("at") or "")[:10], "tier": h.get("priority_tier"),
                     "fit": h.get("icp_fit"), "data": h.get("data_confidence")} for h in lead.get("score_history") or []],
    }


def compliance_ok(lead):
    comp = lead.get("compliance") or {}
    return (comp.get("outreach_approval") == "approved" and bool(comp.get("suppression_checked"))
            and any(c.get("outreach_permission") == "permitted" for c in lead.get("contacts") or []))


def seller_config():
    """company_name, sender_signature and logo from SKILL.md's seller block (None when unset)."""
    out = {"company_name": None, "sender_signature": None, "logo": None}
    if not SKILL_MD.exists():
        return out
    m = re.search(r"^seller:\s*\n((?:[ \t]+.*\n)+)", SKILL_MD.read_text(encoding="utf-8"), re.M)
    for k in out:
        v = re.search(rf"^\s+{k}:\s*(.*?)\s*(?:#.*)?$", m.group(1), re.M) if m else None
        v = v.group(1).strip().strip('"').strip("'") if v else ""
        out[k] = None if v in {"", "null", "~"} else v
    return out


LOGO_TYPES = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
              ".webp": "image/webp"}


def logo_data(path):
    """The seller's logo as a data URI, so reports stay one self-contained offline file."""
    if not path:
        return None
    p = Path(path).expanduser()
    p = p if p.is_absolute() else SKILL_MD.parent / p
    mime = LOGO_TYPES.get(p.suffix.lower())
    if not mime:
        print(f"WARNING: seller.logo {path}: use one of {', '.join(LOGO_TYPES)}; showing no logo", file=sys.stderr)
        return None
    try:
        return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode('ascii')}"
    except OSError as e:
        print(f"WARNING: seller.logo {path} cannot be read ({e.strerror}); showing no logo", file=sys.stderr)
        return None


def data_id(repo):
    return hashlib.sha1(str(repo.root.resolve()).lower().encode("utf-8")).hexdigest()[:12]


def dashboard_log(repo):
    """(ids of dashboard changes applied, {id: reason} of those rejected and not applied since)."""
    ids, rejected = set(), {}
    if repo.events_path.exists():
        for line in repo.events_path.read_text(encoding="utf-8").splitlines():
            if '"dashboard_change' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("action") == "dashboard_change" and e.get("change_id"):
                ids.add(e["change_id"])
            elif e.get("action") == "dashboard_change_rejected" and e.get("change_id"):
                rejected[e["change_id"]] = e.get("reason")
    return ids, {k: v for k, v in rejected.items() if k not in ids}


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
    log = dashboard_log(repo)
    seller = seller_config()
    seller["logo"] = logo_data(seller["logo"])
    leads.sort(key=lambda r: ({"A": 0, "B": 1}.get(r["tier"], 2), -(r["fit"] or 0) - (r["data"] or 0)))
    return {"generated_at": now_iso(), "focus_job": focus_job, "jobs": jobs, "leads": leads,
            "suppressed_count": len(supp["entries"]), "seller": seller, "data_id": data_id(repo),
            "applied": sorted(log[0]), "rejected": log[1], "script": home_path(Path(__file__).resolve()),
            "python": "python" if os.name == "nt" else "python3",
            "transitions": {k: sorted(v) for k, v in TRANSITIONS.items()},
            "data_dir": home_path(repo.root.resolve())}


FONT_RANGES = {
    "latin-ext": "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,"
                 "U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C4,U+2113,U+2C60-2C7F,U+A720-A7FF",
    "latin": "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,"
             "U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"}


def font_css():
    """Poppins as embedded fonts, so reports look the same offline and never contact a font service."""
    css = []
    for weight in (400, 500, 600, 700):
        for part, chars in FONT_RANGES.items():
            f = SKILL_MD.parent / "assets" / "fonts" / f"poppins-{weight}-{part}.woff2"
            if f.exists():  # without the file the page uses its fallback fonts
                css.append("@font-face{font-family:Poppins;font-style:normal;font-display:swap;"
                           f"font-weight:{weight};src:url(data:font/woff2;base64,"
                           f"{base64.b64encode(f.read_bytes()).decode('ascii')}) format('woff2');unicode-range:{chars}}}")
    return "\n".join(css)


def csp_tag(tpl):
    """Browser-enforced rules: only this page's own script runs, and nothing can be sent or loaded over the network."""
    hashes = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(s.encode("utf-8")).digest()).decode("ascii") + "'"
                      for s in re.findall(r"<script>(.*?)</script>", tpl, re.S))
    return ("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; img-src data:; font-src data:; "
            f"style-src 'unsafe-inline'; script-src {hashes}; base-uri 'none'; form-action 'none'\">")


def session_data(data, job):
    """Report data for one session: only its own leads, so sharing the file never shares the rest of the list."""
    leads = [dict(l, sessions={job: l["sessions"][job]}) for l in data["leads"] if job in l["sessions"]]
    return dict(data, focus_job=job, jobs={job: data["jobs"][job]}, leads=leads, suppressed_count=0)


def home_path(p):
    """Path for commands shown in reports, without the user's account name."""
    p, home = str(p), str(Path.home())
    return "$HOME" + p[len(home):] if p.lower().startswith(home.lower() + os.sep) else p


def write_dashboard(data, out):
    tpl = (SKILL_MD.parent / "templates" / "dashboard.html").read_text(encoding="utf-8")
    tpl = tpl.replace("<!--CSP-->", csp_tag(tpl)).replace("/*FONTS*/", font_css())
    blob = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")  # no text in a record can open or close a tag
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
            w.writerow({k: csv_safe(v) for k, v in dict(r, outside_target_area="yes" if r["outside_target"] else "").items()})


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
            write_dashboard(session_data(data, name), rdir / f"{name}.html")
            write_session_csv(rows, rdir / f"{name}.csv")
    if job and job in data["jobs"]:
        rows = [dict(r, session_result=r["sessions"][job]) for r in data["leads"] if job in r["sessions"]]
        write_dashboard(session_data(data, job), rdir / f"{job}.html")
        write_session_csv(rows, rdir / f"{job}.csv")
        msg += [f"Session report: {rdir / (job + '.html')}", f"Session CSV: {rdir / (job + '.csv')} ({len(rows)} lead(s))"]
    print("\n".join(msg) if verbose or job else msg[0])


def is_date(s):
    try:
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(s))) and bool(datetime.strptime(str(s), "%Y-%m-%d"))
    except ValueError:
        return False


def cmd_apply(repo, args):
    """Apply a changes file exported from the dashboard. Every status move is re-checked."""
    repo.require()
    try:
        doc = json.loads(Path(args.file).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        die(f"cannot read {args.file}: {e}")
    if not isinstance(doc, dict) or doc.get("format") != "lead-dashboard-changes" or not isinstance(doc.get("changes"), list):
        die(f"{args.file} is not a dashboard changes file")
    if doc.get("data_id") and doc["data_id"] != data_id(repo) and not args.force:
        die(f"this file was exported from a dashboard of another data folder ({doc.get('data_dir') or doc['data_id']}); "
            f"this one is {repo.root}. Use --data to pick the right folder, or --force.")
    changes = sorted((c for c in doc["changes"] if isinstance(c, dict)), key=lambda c: str(c.get("at") or ""))
    result = {"applied": 0, "already_applied": 0, "rejected": 0}
    with locked(repo.root):
        master, supp = repo.load()
        done, was_rejected = dashboard_log(repo)
        by_id = {l.get("lead_id"): l for l in master["leads"].values()}
        for c in changes:
            cid, lid, kind = str(c.get("id") or ""), c.get("lead_id"), c.get("type")
            label = f"{lid} {kind}"
            def reject(why):
                result["rejected"] += 1
                print(f"REJECTED {label}: {why}")
                if cid and was_rejected.get(cid) != why:
                    repo.log("dashboard_change_rejected", lid, getattr(args, "job", None), change_id=cid, reason=why)
            if not cid:
                reject("change has no id"); continue
            if cid in done:
                result["already_applied"] += 1; continue
            lead = by_id.get(lid)
            if not lead:
                reject("no such lead"); continue
            if lead.get("status") == "suppressed" or suppressed_match(lead, supp):
                reject("lead is on the do-not-contact list; nothing changed"); continue
            day = str(c.get("at") or "")[:10]
            day = day if is_date(day) else now_iso()[:10]
            note = str(c.get("note") or "").strip()[:4000]
            detail = {}
            if kind == "status":
                new, old = c.get("to"), lead.get("status")
                if new == "suppressed":
                    reject("use `suppress` with a reason to add someone to the do-not-contact list"); continue
                if new == "research_queue" and old == "disqualified" and not note:
                    reject("re-opening a disqualified lead needs a note"); continue
                checked = lead
                if new == "approved_for_outreach" and old != new and c.get("approval") is not None:
                    checked = copy.deepcopy(lead)  # a refused approval must leave nothing behind
                    problem = record_approval(checked, c["approval"])
                    if problem:
                        reject(problem); continue
                problem = transition_problem(checked, new)
                if problem:
                    reject(problem); continue
                lead.update(checked)
                lead["status"] = new
                if note:
                    lead["notes"] = ((lead.get("notes") or "") + f"\n[{day}] {old} -> {new}: {note}").strip()
                detail = {"status_from": old, "status_to": new, "note": note or None}
                if checked is not lead:
                    detail["approval"] = {"by": lead["compliance"]["approved_by"], "allowed": True, "no_opt_out": True,
                                          "contacts": [x.get("name") or "general contact" for x in lead["contacts"]
                                                       if x.get("outreach_permission") == "permitted"]}
                print(f"STATUS   {lid}: {old} -> {new}")
            elif kind == "note":
                if not note:
                    reject("empty note"); continue
                lead["notes"] = ((lead.get("notes") or "") + f"\n[{day}] {note}").strip()
                detail = {"note": note}
                print(f"NOTE     {lid}: {note[:60]}{'...' if len(note) > 60 else ''}")
            elif kind == "follow_up":
                due = c.get("due")
                if due and not is_date(due):
                    reject(f"follow-up date {due!r} is not a real date (YYYY-MM-DD)"); continue
                if due:
                    lead["follow_up"] = {"due": due, "action": str(c.get("action") or "").strip()[:500] or None,
                                         "set_at": day}
                    print(f"FOLLOWUP {lid}: {due} {lead['follow_up']['action'] or ''}".rstrip())
                else:
                    lead.pop("follow_up", None)
                    print(f"FOLLOWUP {lid}: cleared")
                detail = {"due": due or None, "follow_up_action": c.get("action")}
            else:
                reject(f"unknown change type {kind!r}"); continue
            result["applied"] += 1
            done.add(cid)
            repo.log("dashboard_change", lid, getattr(args, "job", None), change_id=cid, change=kind, **detail)
        if result["applied"]:
            repo.save_master(master)
    print("\nSummary:", ", ".join(f"{k}={v}" for k, v in result.items()))
    refresh_reports(repo, verbose=True)
    if result["rejected"]:
        sys.exit(1)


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
    p = sub.add_parser("apply", parents=[common])
    p.add_argument("file", help="lead-changes-*.json exported from the dashboard")
    p.add_argument("--force", action="store_true", help="apply even if exported from another data folder's dashboard")

    args = ap.parse_args()
    repo = Repo(data_dir(args.data))
    {"init": cmd_init, "check": cmd_check, "merge": cmd_merge, "status": cmd_status, "suppress": cmd_suppress,
     "unsuppress": cmd_unsuppress, "stale": cmd_stale, "show": cmd_show, "list": cmd_list, "export": cmd_export,
     "stats": cmd_stats, "job": cmd_job, "brief": cmd_brief, "report": cmd_report, "apply": cmd_apply}[args.cmd](repo, args)
    if args.cmd in {"status", "suppress", "unsuppress"}:
        refresh_reports(repo, getattr(args, "job", None))


if __name__ == "__main__":
    main()
