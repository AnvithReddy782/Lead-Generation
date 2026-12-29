#!/usr/bin/env python3
"""Validate lead records produced by the lead-intelligence skill.

Usage:
    python scripts/validate_leads.py LEADS.json [--skill SKILL.md] [--today YYYY-MM-DD]

LEADS.json may hold one record, a list of records, or {"leads": [...]}.
Standard library only. Exit code 1 if any error is found.

Checks: required fields, vocabulary values (references/vocabulary.md),
source-id references, score breakdowns and totals, signal decay,
priority tier, status/approval consistency, duplicates, and freshness.
Thresholds are read from the `Active configuration` block in SKILL.md.
"""
import argparse
import json
import re
import sys
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # Windows consoles default to a code page that cannot print Arabic or emoji
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

STATUS = {"discovered", "company_researched", "contact_identified", "enrichment_pending",
          "contact_data_checked", "research_queue", "qualified", "needs_human_review",
          "approved_for_outreach", "contacted", "responded", "disqualified", "suppressed"}
VERIFICATION = {"not_checked", "not_found", "source_found", "provider_asserted", "syntax_checked",
                "domain_checked", "deliverability_checked", "phone_format_checked",
                "company_confirmed", "conflicting", "stale"}
AUTHORITY = {"confirmed", "likely", "unknown"}
PERMISSION = {"not_reviewed", "permitted", "opted_out", "do_not_contact"}
APPROVAL = {"not_reviewed", "approved", "rejected", "not_applicable"}
SOURCE_TYPES = {"official", "government_register", "association", "licensed_provider",
                "public_directory", "search_discovery", "user_supplied", "inferred"}
TIERS = {"A", "B", "research_queue", "disqualify", "suppress"}
EVIDENCE = {"verified_fact", "reasonable_hypothesis", "unknown", "conflicting", "stale"}
FIT_LEVEL = {"category_level", "company_specific"}
CONFIDENCE = {"high", "medium", "low", "unknown"}

RUBRICS = {
    "icp_fit": {"geography": 20, "industry_model": 25, "company_profile": 20,
                "service_relevance": 25, "commercial_suitability": 10},
    "data_confidence": {"company_identity": 20, "website_domain": 10, "location": 15,
                        "contact_role": 25, "email": 15, "phone": 10, "freshness": 5},
}
SIGNAL_WEIGHTS = {"inbound_or_referral": 30, "rfp_or_request": 30, "stated_problem": 20,
                  "expansion": 20, "relevant_hiring": 15, "initiative_partnership": 15}
# Caps when only a weak check was done (references/lead-quality-framework.md)
WEAK_CAPS = {("email", frozenset({"syntax_checked", "domain_checked"})): 4,
             ("phone", frozenset({"phone_format_checked"})): 3}

DEFAULTS = {
    "priority_a": {"icp_fit": 80, "data_confidence": 75, "engage_reason_signal": 15},
    "priority_b": {"icp_fit": 65, "data_confidence": 60},
    "signal_decay_months": {"full": 6, "half": 12, "quarter": 24},
    "freshness_months": {"company_identity": 12, "website_address": 12, "title_role": 6,
                         "email_deliverability": 1, "phone": 6},
}


def load_config(skill_path):
    """Read the few numeric settings we need from SKILL.md's yaml block."""
    cfg = json.loads(json.dumps(DEFAULTS))
    if not skill_path or not Path(skill_path).exists():
        return cfg
    text = Path(skill_path).read_text(encoding="utf-8")
    for key in ("priority_a", "priority_b", "signal_decay_months"):
        m = re.search(rf"^\s*{key}:\s*\{{([^}}]*)\}}", text, re.M)
        if m:
            for k, v in re.findall(r"(\w+)\s*:\s*(\d+)", m.group(1)):
                cfg[key][k] = int(v)
    m = re.search(r"^freshness_months:.*?\n((?:\s+\w+:\s*\d+.*\n)+)", text, re.M)
    if m:
        for k, v in re.findall(r"^\s+(\w+):\s*(\d+)", m.group(1), re.M):
            cfg["freshness_months"][k] = int(v)
    return cfg


def parse_dt(value):
    if not value:
        return None
    try:
        if len(value) == 10:
            return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def months_between(earlier, today):
    return (today - earlier).days / 30.44


def decay_factor(observed_at, today, cfg):
    d = parse_dt(observed_at)
    if d is None:
        return 0.5  # undated signal counts half and must be flagged
    age = months_between(d, today)
    m = cfg["signal_decay_months"]
    if age <= m["full"]:
        return 1.0
    if age <= m["half"]:
        return 0.5
    if age <= m["quarter"]:
        return 0.25
    return 0.0


def normalize_domain(url):
    if not url:
        return None
    d = re.sub(r"^[a-z]+://", "", url.strip().lower())
    d = d.split("/")[0].split("?")[0].split(":")[0]
    return d[4:] if d.startswith("www.") else d


# ---- identity helpers shared by build_record.py and lead_repo.py
LEGAL_SUFFIX = re.compile(r"\b(llc|l\.l\.c|fze|fz-llc|fzco|pvt|private|ltd|limited|inc|co|company|est|establishment)\b\.?")
ARABIC_LEGAL_SUFFIX = re.compile(r"(?<!\w)(?:ش\s*\.?\s*)?ذ\s*\.\s*م\s*\.\s*م\.?(?!\w)")


def norm_name(n):
    """Comparable form of a name or city in any script: case, accents, Arabic vowel marks,
    alef variants, punctuation and legal suffixes are ignored."""
    n = unicodedata.normalize("NFKD", n or "").lower()
    n = re.sub("[\u0300-\u036f\u0640\u064b-\u0655\u0670]", "", n)
    n = unicodedata.normalize("NFC", n).replace("\u0649", "\u064a").replace("\u0629", "\u0647")
    n = ARABIC_LEGAL_SUFFIX.sub(" ", LEGAL_SUFFIX.sub(" ", n))
    # keep letters, digits and combining marks (Hindi vowel signs are marks)
    n = "".join(ch if unicodedata.category(ch)[0] in "LNM" else " " for ch in n)
    return " ".join(n.split())


def name_key(name, city):
    """dedupe_key for a company without a website, or None without a usable name."""
    n = norm_name(name)
    return f"{n}|{norm_name(city)}" if n else None


TRUNK_ZERO_CODES = ("971", "966", "974", "973", "968", "965", "91", "44")  # numbers never start with 0 after these


def norm_phone(p):
    """Digits only, in one form: +971 4.., 00971 4.. and +971 (0)4.. give the same result.
    A national number (04..) keeps its leading 0; same_phone() compares it with the full form."""
    p = re.sub(r"\s*(?:ext\.?|extension|x)\s*\d+\s*$", "", (p or "").strip(), flags=re.I)
    p = p.replace("(0)", "")
    digits = re.sub(r"\D", "", p)
    full = p.lstrip(" (").startswith("+") or digits.startswith("00")
    if digits.startswith("00"):
        digits = digits[2:]
    if full:
        for cc in TRUNK_ZERO_CODES:
            if digits.startswith(cc + "0"):
                digits = cc + digits[len(cc) + 1:]
                break
    return digits or None


def same_phone(a, b):
    """True when two numbers are the same line, also when only one has its country code.
    Without a country code this can match a number in another country; for a do-not-contact
    check that is the safe direction."""
    a, b = norm_phone(a), norm_phone(b)
    if not a or not b:
        return False
    if a == b:
        return True
    a, b = sorted((a.lstrip("0"), b.lstrip("0")), key=len)
    if a == b:
        return True
    return len(a) >= 7 and b.endswith(a) and 1 <= len(b) - len(a) <= 3


class Report:
    def __init__(self):
        self.errors, self.warnings, self.hints = [], [], []
        self.want_hints = False

    def err(self, lead, msg):
        self.errors.append(f"[{lead}] ERROR: {msg}")

    def warn(self, lead, msg):
        self.warnings.append(f"[{lead}] WARN:  {msg}")


def check_enum(rep, lid, value, allowed, where):
    if value not in allowed:
        rep.err(lid, f"{where} = {value!r} is not allowed; use one of: {', '.join(sorted(allowed))}")


def check_field(rep, lid, field, where, source_ids, today, fresh_months):
    if field is None:
        return
    if not isinstance(field, dict):
        rep.err(lid, f"{where} must be a field record object with value and verification_status")
        return
    check_enum(rep, lid, field.get("verification_status"), VERIFICATION, f"{where}.verification_status")
    for sid in field.get("source_ids", []) or []:
        if sid not in source_ids:
            rep.err(lid, f"{where} cites unknown source_id {sid!r}")
    status = field.get("verification_status")
    if status in {"deliverability_checked", "domain_checked", "syntax_checked", "phone_format_checked",
                  "company_confirmed"} and not (field.get("checked_at") and field.get("check_method")):
        rep.err(lid, f"{where} is {status} but has no checked_at and check_method")
    if status == "source_found" and not field.get("source_ids"):
        rep.err(lid, f"{where} is source_found but cites no source")
    checked = parse_dt(field.get("checked_at"))
    if checked and fresh_months and months_between(checked, today) > fresh_months and status != "stale":
        rep.warn(lid, f"{where} last checked {field.get('checked_at')}, older than {fresh_months} months; mark stale or re-check")


def check_score(rep, lid, name, score, source_ids, lead):
    if not isinstance(score, dict) or "total" not in score or "breakdown" not in score:
        rep.err(lid, f"scores.{name} must be an object with total and breakdown")
        return None
    total_calc = 0.0
    seen = set()
    rubric = RUBRICS.get(name)
    for item in score["breakdown"]:
        dim, pts, mx = item.get("dimension"), item.get("points", 0), item.get("max")
        if rubric is not None:
            if dim not in rubric:
                rep.err(lid, f"scores.{name}: unknown dimension {dim!r}")
                continue
            if dim in seen:
                rep.err(lid, f"scores.{name}: dimension {dim!r} appears twice")
            seen.add(dim)
            if mx != rubric[dim]:
                rep.err(lid, f"scores.{name}.{dim}: max {mx} should be {rubric[dim]}")
        elif dim not in SIGNAL_WEIGHTS:
            rep.err(lid, f"scores.{name}: unknown signal {dim!r}")
        if mx is not None and pts > mx:
            rep.err(lid, f"scores.{name}.{dim}: {pts} points exceeds max {mx}")
        if pts > 0 and not item.get("source_ids"):
            rep.err(lid, f"scores.{name}.{dim}: non-zero score with no source_ids")
        for sid in item.get("source_ids", []) or []:
            if sid not in source_ids:
                rep.err(lid, f"scores.{name}.{dim} cites unknown source_id {sid!r}")
        total_calc += pts
    if rubric is not None:
        missing = set(rubric) - seen
        if missing:
            rep.warn(lid, f"scores.{name}: dimensions not recorded (treated as 0/unknown): {', '.join(sorted(missing))}")
    expected = min(100, round(total_calc))
    if score["total"] != expected:
        rep.err(lid, f"scores.{name}.total is {score['total']} but breakdown sums to {expected}")
    return expected


def expected_tier(lead, icp, dc, bs, svc_points, cfg):
    if lead.get("status") == "suppressed":
        return "suppress"
    if lead.get("status") == "disqualified":
        return "disqualify"
    a, b = cfg["priority_a"], cfg["priority_b"]
    engage = bs >= a["engage_reason_signal"] or svc_points > 10
    if icp >= a["icp_fit"] and dc >= a["data_confidence"] and engage:
        return "A"
    if icp >= b["icp_fit"] and dc >= b["data_confidence"]:
        return "B"
    return "research_queue"


def validate_lead(rep, lead, cfg, today):
    lid = lead.get("lead_id", "<no lead_id>")
    for req in ("lead_id", "dedupe_key", "company", "locations", "status", "scores",
                "priority_tier", "sources", "last_researched_at"):
        if req not in lead:
            rep.err(lid, f"missing required field {req!r}")

    sources = lead.get("sources") or []
    source_ids = set()
    for s in sources:
        sid = s.get("source_id")
        if not sid:
            rep.err(lid, "a source has no source_id")
            continue
        if sid in source_ids:
            rep.err(lid, f"duplicate source_id {sid!r}")
        source_ids.add(sid)
        check_enum(rep, lid, s.get("source_type"), SOURCE_TYPES, f"sources[{sid}].source_type")
        if not parse_dt(s.get("retrieved_at")):
            rep.err(lid, f"sources[{sid}] has no valid retrieved_at")

    check_enum(rep, lid, lead.get("status"), STATUS, "status")
    check_enum(rep, lid, lead.get("priority_tier"), TIERS, "priority_tier")

    company = lead.get("company") or {}
    dom = normalize_domain(company.get("website"))
    if dom and lead.get("dedupe_key") and lead["dedupe_key"] != dom:
        rep.warn(lid, f"dedupe_key {lead['dedupe_key']!r} differs from normalized website {dom!r}")

    for i, loc in enumerate(lead.get("locations") or []):
        for sid in loc.get("source_ids", []) or []:
            if sid not in source_ids:
                rep.err(lid, f"locations[{i}] cites unknown source_id {sid!r}")

    fm = cfg["freshness_months"]
    for path, field in (lead.get("field_provenance") or {}).items():
        check_field(rep, lid, field, f"field_provenance[{path}]", source_ids, today, fm.get("website_address"))

    contacts = lead.get("contacts") or []
    for i, c in enumerate(contacts):
        where = f"contacts[{i}]"
        check_enum(rep, lid, c.get("authority_level"), AUTHORITY, f"{where}.authority_level")
        check_enum(rep, lid, c.get("outreach_permission"), PERMISSION, f"{where}.outreach_permission")
        if c.get("authority_level") in {"confirmed", "likely"} and not c.get("authority_rationale"):
            rep.warn(lid, f"{where}: authority {c.get('authority_level')} with no authority_rationale")
        check_field(rep, lid, c.get("business_email"), f"{where}.business_email", source_ids, today, fm.get("email_deliverability"))
        check_field(rep, lid, c.get("business_phone"), f"{where}.business_phone", source_ids, today, fm.get("phone"))
        for sid in c.get("source_ids", []) or []:
            if sid not in source_ids:
                rep.err(lid, f"{where} cites unknown source_id {sid!r}")
        checked = parse_dt(c.get("last_checked_at"))
        if checked and months_between(checked, today) > fm.get("title_role", 6):
            rep.warn(lid, f"{where}: title/role last checked {c.get('last_checked_at')}; older than {fm.get('title_role')} months")

    for i, sf in enumerate(lead.get("service_fit") or []):
        check_enum(rep, lid, sf.get("fit_level"), FIT_LEVEL, f"service_fit[{i}].fit_level")
        check_enum(rep, lid, sf.get("evidence_label"), EVIDENCE, f"service_fit[{i}].evidence_label")
        check_enum(rep, lid, sf.get("confidence"), CONFIDENCE, f"service_fit[{i}].confidence")

    for i, sig in enumerate(lead.get("buying_signals") or []):
        where = f"buying_signals[{i}]"
        if sig.get("signal") not in SIGNAL_WEIGHTS:
            rep.err(lid, f"{where}.signal {sig.get('signal')!r} is not an allowed signal")
            continue
        if sig.get("source_id") not in source_ids:
            rep.err(lid, f"{where} cites unknown source_id {sig.get('source_id')!r}")
        if not sig.get("observed_at"):
            rep.warn(lid, f"{where} has no observed_at; counted at half weight")
        exp = decay_factor(sig.get("observed_at"), today, cfg)
        if "decay_factor" in sig and abs(sig["decay_factor"] - exp) > 1e-9:
            rep.warn(lid, f"{where}.decay_factor {sig['decay_factor']} but date implies {exp}")

    scores = lead.get("scores") or {}
    icp = check_score(rep, lid, "icp_fit", scores.get("icp_fit"), source_ids, lead) or 0
    dc = check_score(rep, lid, "data_confidence", scores.get("data_confidence"), source_ids, lead) or 0
    bs = check_score(rep, lid, "buying_signal_strength", scores.get("buying_signal_strength"), source_ids, lead) or 0

    # Weak-check caps and contact-route cap on data confidence
    dc_items = {it.get("dimension"): it for it in (scores.get("data_confidence") or {}).get("breakdown", [])}
    official_ids = {s.get("source_id") for s in sources if s.get("source_type") == "official"}
    for (dim, weak), cap in WEAK_CAPS.items():
        field_key = "business_email" if dim == "email" else "business_phone"
        fields = [c.get(field_key) for c in contacts if isinstance(c.get(field_key), dict)]
        # Published on an official company page earns full points whatever extra check was run.
        if any(set(f.get("source_ids") or []) & official_ids for f in fields):
            continue
        statuses = {f.get("verification_status") for f in fields} - {None}
        if statuses and statuses <= weak and dc_items.get(dim, {}).get("points", 0) > cap:
            rep.err(lid, f"data_confidence.{dim}: only {', '.join(sorted(statuses))} done; max {cap} points")
    named = any(c.get("name") for c in contacts)
    if not named and dc_items.get("contact_role", {}).get("points", 0) > 8:
        rep.err(lid, "data_confidence.contact_role: no named contact; max 8 points for a general contact route")

    sigs = [s for s in lead.get("buying_signals") or [] if s.get("signal") in SIGNAL_WEIGHTS]
    expected_bs = min(100, round(sum(SIGNAL_WEIGHTS[s["signal"]] * decay_factor(s.get("observed_at"), today, cfg)
                                     for s in sigs)))
    if bs != expected_bs:
        rep.warn(lid, f"buying_signal_strength is {bs} but default weights with decay give {expected_bs}; "
                      "re-score or explain the custom weighting")

    icp_items = {it.get("dimension"): it for it in (scores.get("icp_fit") or {}).get("breakdown", [])}
    svc_points = icp_items.get("service_relevance", {}).get("points", 0)
    company_specific = any(sf.get("fit_level") == "company_specific" for sf in lead.get("service_fit") or [])
    if svc_points > 10 and not company_specific:
        rep.err(lid, "icp_fit.service_relevance > 10 requires a service_fit entry with fit_level company_specific")

    exp_tier = expected_tier(lead, icp, dc, bs, svc_points, cfg)
    if lead.get("priority_tier") in TIERS and lead.get("priority_tier") != exp_tier:
        rep.err(lid, f"priority_tier is {lead.get('priority_tier')!r} but scores imply {exp_tier!r}")

    comp = lead.get("compliance") or {}
    if comp.get("outreach_approval") is not None:
        check_enum(rep, lid, comp.get("outreach_approval"), APPROVAL, "compliance.outreach_approval")
    if lead.get("status") in {"approved_for_outreach", "contacted"}:
        if comp.get("outreach_approval") != "approved" or not comp.get("suppression_checked"):
            rep.err(lid, f"status {lead['status']} requires compliance.outreach_approval = approved and suppression_checked = true")
        if not any(c.get("outreach_permission") == "permitted" for c in contacts):
            rep.err(lid, f"status {lead['status']} requires at least one contact with outreach_permission = permitted")
    if lead.get("status") == "qualified" and exp_tier not in {"A", "B"}:
        rep.err(lid, f"status qualified but tier is {exp_tier}")
    if contacts and all(c.get("outreach_permission") in {"opted_out", "do_not_contact"} for c in contacts) \
            and lead.get("status") not in {"suppressed", "disqualified"}:
        rep.warn(lid, "every contact is opted out / do-not-contact; consider status suppressed")

    last = parse_dt(lead.get("last_researched_at"))
    if last is None:
        rep.err(lid, "last_researched_at is missing or not ISO 8601")

    if rep.want_hints and exp_tier in {"B", "research_queue"}:
        rep.hints.append(upgrade_hint(lid, exp_tier, icp, dc, bs, svc_points, icp_items, dc_items, cfg))
    return lead.get("dedupe_key")


HINT_ACTIONS = {
    "geography": "confirm the operating address on the official contact page",
    "industry_model": "confirm services/business model on the official site",
    "company_profile": "confirm the size band (staff, branches) matches the target size",
    "service_relevance": "look for evidence about this company itself, not its industry (a job ad, a stated project, a tool or process they describe on their site)",
    "commercial_suitability": "show the company is active and can buy (current listing, recent posts, named owner)",
    "company_identity": "confirm identity on the official site or a public register",
    "website_domain": "confirm the official website resolves and matches",
    "location": "confirm address on the official contact page",
    "contact_role": "find a named, relevant person on the team page, or search LinkedIn manually",
    "email": "find a published email on the official site, then run check_email_domain.py",
    "phone": "find the published business number on the official site",
    "freshness": "re-check sources so they are within freshness_months",
}


def upgrade_hint(lid, tier, icp, dc, bs, svc_points, icp_items, dc_items, cfg):
    a = cfg["priority_a"]
    lines = [f"[{lid}] tier {tier}: ICP {icp}/{a['icp_fit']}, data {dc}/{a['data_confidence']}, signals {bs}"]
    gaps = []
    for name, rubric, items, have, need in (("icp_fit", RUBRICS["icp_fit"], icp_items, icp, a["icp_fit"]),
                                            ("data_confidence", RUBRICS["data_confidence"], dc_items, dc, a["data_confidence"])):
        if have >= need:
            continue
        lines.append(f"    {name}: needs +{need - have} for A")
        for dim, mx in sorted(rubric.items(), key=lambda kv: kv[1] - items.get(kv[0], {}).get("points", 0), reverse=True):
            room = mx - items.get(dim, {}).get("points", 0)
            if room > 0:
                gaps.append((room, f"      +{room:<3} {dim}: {HINT_ACTIONS[dim]}"))
                lines.append(gaps[-1][1])
    if not (bs >= a["engage_reason_signal"] or svc_points > 10):
        lines.append("    reason to engage: find a dated signal (news, new branch, relevant job ad) "
                     "or company-specific service evidence")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("leads")
    ap.add_argument("--skill", default=str(Path(__file__).resolve().parent.parent / "SKILL.md"))
    ap.add_argument("--today", help="override today's date (YYYY-MM-DD) for freshness and decay")
    ap.add_argument("--hints", action="store_true", help="for B / research-queue leads, list what would lift them to A")
    args = ap.parse_args()

    data = json.loads(Path(args.leads).read_text(encoding="utf-8"))
    leads = data.get("leads", [data]) if isinstance(data, dict) else data
    if isinstance(leads, dict):  # the repository master file: {"leads": {dedupe_key: lead}}
        leads = list(leads.values())
    cfg = load_config(args.skill)
    today = parse_dt(args.today) if args.today else datetime.now(timezone.utc)

    rep = Report()
    rep.want_hints = args.hints
    keys = {}
    for lead in leads:
        key = validate_lead(rep, lead, cfg, today)
        if key:
            keys.setdefault(key, []).append(lead.get("lead_id"))
    for key, lids in keys.items():
        if len(lids) > 1:
            rep.err(",".join(map(str, lids)), f"duplicate dedupe_key {key!r}")

    for line in rep.errors + rep.warnings:
        print(line)
    if rep.hints:
        print("\nUpgrade hints (manual, free steps that could lift each lead):")
        for h in rep.hints:
            print(h)
    print(f"\n{len(leads)} lead(s) checked: {len(rep.errors)} error(s), {len(rep.warnings)} warning(s).")
    sys.exit(1 if rep.errors else 0)


if __name__ == "__main__":
    main()
