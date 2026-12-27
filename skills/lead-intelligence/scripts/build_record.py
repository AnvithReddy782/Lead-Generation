#!/usr/bin/env python3
"""Build valid lead records from simple research notes. Standard library only.

Write one small notes object per company (see --example), then:

    build_record.py notes.json --out leads.json [--size small] [--today YYYY-MM-DD]

The script does the bookkeeping that is easy to get wrong by hand:
  - numbers sources S1, S2... and links every field to them
  - marks sources on the company's own domain as official
  - scores data confidence from the facts (official page, named person, published email...)
  - scores company_profile from the company's size band against the target size (--size)
  - weights and decays buying signals by date
  - adds totals, the priority tier, the status, the dedupe key and safe compliance defaults
  - runs validate_leads.py and explains any error in plain words

You still judge, with evidence, the parts that need judgment: geography, industry_model,
service_relevance and commercial_suitability (and company_profile when no size is known).
Exit code 1 if any record has an error; fix the notes and run again.
"""
import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate_leads as V  # noqa: E402

for _s in (sys.stdout, sys.stderr):  # Windows consoles default to a code page that cannot print Arabic or emoji
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

SKILL_MD = Path(__file__).resolve().parent.parent / "SKILL.md"
BANDS = ["micro", "small", "mid", "large"]
LOC_TYPES = {"headquarters", "registered_office", "branch", "operating_location", "service_area"}
RELEVANT_ROLES = {"owner", "founder", "owner_md", "ceo", "managing_director", "finance", "it", "operations",
                  "practice_manager", "property_manager", "procurement", "general_manager"}

EXAMPLE = [{
    "company": {"name": "Example Trading LLC", "website": "https://example-trading.ae",
                "industry": "Building materials distribution", "category": "B2B distributor",
                "description": "Distributes tiles and sanitaryware to contractors from two Dubai branches.",
                "size": "small", "employee_range": "20-40 (team page)", "parent_company": None},
    "country": "United Arab Emirates",
    "sources": {
        "site": {"url": "https://example-trading.ae/contact", "name": "Company contact page"},
        "team": {"url": "https://example-trading.ae/about", "name": "Company about page"},
        "news": {"url": "https://news.example.com/example-trading-new-branch", "name": "News article", "type": "search_discovery"}},
    "locations": [{"city": "Dubai", "state": "Dubai", "address": "Al Quoz 3, Warehouse 12", "type": "headquarters", "source": "site"}],
    "people": [{"name": "Jane Doe", "title": "Managing Director", "role": "owner_md", "authority": "likely",
                "authority_why": "Owner-managed company; MD named on about page", "source": "team"}],
    "general_contact": {"email": "info@example-trading.ae", "phone": "+971 4 000 0000", "source": "site"},
    "fit": [{"service": "E-invoicing", "level": "category_level",
             "fact": "VAT-registered B2B distributor invoicing contractors",
             "implication": "Must issue e-invoices from July 2027 (hypothesis: below AED 50M revenue)",
             "confidence": "medium", "source": "site"}],
    "signals": [{"type": "expansion", "date": "2026-10-02", "description": "Opened a second Dubai branch", "source": "news"}],
    "icp": {"geography": [20, "Dubai HQ on official contact page", "site"],
            "industry_model": [25, "B2B distributor to contractors", "site"],
            "service_relevance": [10, "Category-level: issues B2B VAT invoices", "site"],
            "commercial_suitability": [10, "Active: new branch 2026, named owner", "news"]},
    "next_action": "Call the main line and ask for Jane Doe about e-invoicing readiness.",
    "why": "Small owner-run distributor in the target area with a fresh expansion.",
    "unknowns": ["Annual revenue", "Current accounting software"],
    "notes": None,
    "needs_review": False,
    "disqualify": None,
}]


def die(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(2)


def iso(dt):
    return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def band_points(size, target):
    """Points for company_profile; None means the notes must score it by hand."""
    if size not in BANDS:
        return 0  # unknown size scores 0 (lead-quality-framework.md)
    if not target or target == "any":
        return 20
    if target not in BANDS:
        return None
    gap = abs(BANDS.index(size) - BANDS.index(target))
    return 20 if gap == 0 else 10 if gap == 1 else 0


class Builder:
    def __init__(self, notes, idx, target_size, now, cfg, problems):
        self.n, self.idx, self.target, self.now, self.cfg = notes, idx, target_size, now, cfg
        self.p = problems
        self.sources, self.key_to_id = [], {}
        self.p_note = None
        comp = notes.get("company") or {}
        self.site_dom = V.normalize_domain(comp.get("website"))

    # -- sources
    def add_sources(self):
        for key, s in (self.n.get("sources") or {}).items():
            if not isinstance(s, dict) or not s.get("url"):
                self.p.append(f"source {key!r} needs a url")
                continue
            dom = V.normalize_domain(s["url"])
            given = s.get("type")
            if self.site_dom and dom and (dom == self.site_dom or dom.endswith("." + self.site_dom)):
                typ = "official"
            elif given in V.SOURCE_TYPES:
                typ = given
            else:
                if given:
                    self.p.append(f"source {key!r} type {given!r} unknown; using search_discovery "
                                  f"(allowed: {', '.join(sorted(V.SOURCE_TYPES))})")
                typ = "search_discovery"
            sid = f"S{len(self.sources) + 1}"
            self.key_to_id[key] = sid
            self.sources.append({"source_id": sid, "source_name": s.get("name") or s["url"][:80], "source_url": s["url"],
                                 "retrieved_at": s.get("retrieved_at") or iso(self.now), "source_type": typ})
        if not self.sources:
            self.p.append("no sources: every lead needs at least the page its facts came from")

    def sid(self, key, what):
        if key is None:
            return None
        if key in self.key_to_id:
            return self.key_to_id[key]
        if key in self.key_to_id.values():
            return key
        self.p.append(f"{what} cites source {key!r}, which is not in sources ({', '.join(self.key_to_id) or 'none'})")
        return None

    def typ(self, sid):
        return next((s["source_type"] for s in self.sources if s["source_id"] == sid), None)

    # -- parts
    def locations(self):
        out = []
        for i, l in enumerate(self.n.get("locations") or []):
            sid = self.sid(l.get("source"), f"locations[{i}]")
            t = l.get("type") if l.get("type") in LOC_TYPES else "unknown"
            out.append({"country": l.get("country") or self.n.get("country"), "state_emirate": l.get("state"),
                        "city": l.get("city"), "address_original": l.get("address"), "location_type": t,
                        "source_ids": [sid] if sid else []})
        if not out:
            self.p.append("no locations: add at least the city and the page that shows it")
            out = [{"country": self.n.get("country"), "location_type": "unknown", "source_ids": []}]
        return out

    def field(self, value, src, what):
        if not value:
            return None
        sid = self.sid(src, what)
        official = self.typ(sid) in {"official", "government_register"}
        return {"value": value.strip(), "source_ids": [sid] if sid else [],
                "verification_status": "source_found", "confidence": "high" if official else "low"}

    def contacts(self):
        out = []
        for i, c in enumerate(self.n.get("people") or []):
            if not c.get("name"):
                self.p.append(f"people[{i}] has no name; put unnamed routes in general_contact")
                continue
            sid = self.sid(c.get("source"), f"people[{i}]")
            auth = c.get("authority") or "unknown"
            if auth not in V.AUTHORITY:
                self.p.append(f"people[{i}].authority {auth!r}: use confirmed, likely or unknown")
                auth = "unknown"
            out.append({"name": c["name"], "title_exact": c.get("title"), "role_normalized": c.get("role") or "other",
                        "authority_level": auth, "authority_rationale": c.get("authority_why"),
                        "business_email": self.field(c.get("email"), c.get("email_source") or c.get("source"), f"people[{i}].email"),
                        "business_phone": self.field(c.get("phone"), c.get("phone_source") or c.get("source"), f"people[{i}].phone"),
                        "outreach_permission": "not_reviewed", "last_checked_at": iso(self.now),
                        "source_ids": [sid] if sid else []})
        g = self.n.get("general_contact") or {}
        if g.get("email") or g.get("phone"):
            out.append({"name": None, "title_exact": "General company contact", "role_normalized": "general_contact",
                        "authority_level": "unknown", "authority_rationale": None,
                        "business_email": self.field(g.get("email"), g.get("email_source") or g.get("source"), "general_contact.email"),
                        "business_phone": self.field(g.get("phone"), g.get("phone_source") or g.get("source"), "general_contact.phone"),
                        "outreach_permission": "not_reviewed", "last_checked_at": iso(self.now), "source_ids": []})
        return out

    def service_fit(self):
        out = []
        for i, f in enumerate(self.n.get("fit") or []):
            lvl = f.get("level") or "category_level"
            if lvl not in V.FIT_LEVEL:
                self.p.append(f"fit[{i}].level {lvl!r}: use category_level or company_specific")
                lvl = "category_level"
            sid = self.sid(f.get("source"), f"fit[{i}]")
            out.append({"service": f.get("service"), "fit_level": lvl,
                        "evidence_label": "verified_fact" if lvl == "company_specific" else "reasonable_hypothesis",
                        "observed_fact": f.get("fact"), "potential_implication": f.get("implication"),
                        "confidence": f.get("confidence") if f.get("confidence") in V.CONFIDENCE else "medium",
                        "source_ids": [sid] if sid else []})
        return out

    def signals(self):
        sigs, items = [], []
        for i, s in enumerate(self.n.get("signals") or []):
            t = s.get("type")
            if t not in V.SIGNAL_WEIGHTS:
                self.p.append(f"signals[{i}].type {t!r} is not allowed; use one of: {', '.join(V.SIGNAL_WEIGHTS)}")
                continue
            sid = self.sid(s.get("source"), f"signals[{i}]")
            if not sid:
                self.p.append(f"signals[{i}] needs a source: a signal without one does not count")
                continue
            f = V.decay_factor(s.get("date"), self.now, self.cfg)
            w = V.SIGNAL_WEIGHTS[t]
            sigs.append({"signal": t, "observed_at": s.get("date"), "description": s.get("description"),
                         "source_id": sid, "confidence": s.get("confidence") if s.get("confidence") in V.CONFIDENCE else "medium",
                         "weight": w, "decay_factor": f})
            if round(w * f):
                items.append({"dimension": t, "points": round(w * f), "max": w,
                              "evidence": f"{s.get('description')} ({s.get('date') or 'undated, half weight'}; decay {f})",
                              "source_ids": [sid]})
        return sigs, items

    # -- scores
    def judged(self, dim, mx, block, label):
        v = block.get(dim)
        if v is None:
            return {"dimension": dim, "points": 0, "max": mx, "evidence": "unknown", "source_ids": []}
        if not isinstance(v, list) or len(v) < 2:
            self.p.append(f"{label}.{dim} must be [points, evidence, source]")
            return {"dimension": dim, "points": 0, "max": mx, "evidence": "invalid", "source_ids": []}
        pts, ev = v[0], v[1]
        srcs = v[2] if len(v) > 2 else "site"
        srcs = srcs if isinstance(srcs, list) else [srcs]
        ids = [x for x in (self.sid(s, f"{label}.{dim}") for s in srcs if s) if x]
        if not isinstance(pts, (int, float)) or pts < 0 or pts > mx:
            self.p.append(f"{label}.{dim}: points must be 0..{mx}, got {pts!r}")
            pts = max(0, min(mx, pts if isinstance(pts, (int, float)) else 0))
        if pts and not ids:
            self.p.append(f"{label}.{dim}: {pts} points need a source")
        return {"dimension": dim, "points": pts, "max": mx, "evidence": ev, "source_ids": ids if pts else []}

    def icp(self, fit):
        block = self.n.get("icp") or {}
        out = []
        for dim, mx in V.RUBRICS["icp_fit"].items():
            if dim == "company_profile" and "company_profile" not in block:
                comp = self.n.get("company") or {}
                pts = band_points(comp.get("size"), self.target)
                if pts is not None:
                    src = next((s["source_id"] for s in self.sources if s["source_type"] == "official"), None) \
                        or (self.sources[0]["source_id"] if self.sources else None)
                    ev = (f"size band {comp.get('size')} ({comp.get('employee_range') or 'size evidence'}) "
                          f"vs target {self.target or 'any'}") if comp.get("size") in BANDS else \
                        "company size unknown: scores 0 until staff or branch numbers are found"
                    out.append({"dimension": dim, "points": pts, "max": mx, "evidence": ev,
                                "source_ids": [src] if pts and src else []})
                    continue
                self.p.append("icp.company_profile: give company.size (micro/small/mid/large) and --size, "
                              "or score it yourself as [points, evidence, source]")
            out.append(self.judged(dim, mx, block, "icp"))
        svc = next(x["points"] for x in out if x["dimension"] == "service_relevance")
        if svc > 10 and not any(f["fit_level"] == "company_specific" for f in fit):
            self.p.append("icp.service_relevance above 10 needs a fit entry with level company_specific "
                          "(evidence about this company, not its category)")
        return out

    def data(self, locations, contacts):
        override = self.n.get("data") or {}
        comp = self.n.get("company") or {}
        off = {s["source_id"] for s in self.sources if s["source_type"] in {"official", "government_register"}}
        first_off = next(iter(sorted(off)), None)
        any_src = self.sources[0]["source_id"] if self.sources else None
        named = [c for c in contacts if c["name"]]
        auto = {}
        auto["company_identity"] = (20, "official site or register read", [first_off]) if off else \
            (12, "identity from secondary sources only", [any_src]) if any_src else (0, "unknown", [])
        site_src = [s["source_id"] for s in self.sources if s["source_type"] == "official"]
        auto["website_domain"] = (10, "official site read and matches", site_src[:1]) if comp.get("website") and site_src else \
            (5, "website listed but not read", [any_src]) if comp.get("website") and any_src else (0, "no website", [])
        loc_off = [sid for l in locations for sid in l["source_ids"] if sid in off]
        loc_any = [sid for l in locations for sid in l["source_ids"]]
        auto["location"] = (15, "address on official page", loc_off[:1]) if loc_off else \
            (10, "address from a directory or news", loc_any[:1]) if loc_any else (0, "no sourced location", [])
        rel = [c for c in named if c["role_normalized"] in RELEVANT_ROLES]
        if any(c["authority_level"] == "confirmed" for c in rel):
            c = next(c for c in rel if c["authority_level"] == "confirmed")
            auto["contact_role"] = (25, f"{c['name']}, {c['title_exact']}: authority confirmed", c["source_ids"])
        elif any(c["authority_level"] == "likely" for c in rel):
            c = next(c for c in rel if c["authority_level"] == "likely")
            auto["contact_role"] = (20, f"{c['name']}, {c['title_exact']}: likely decision-maker", c["source_ids"])
        elif rel or named:
            c = (rel or named)[0]
            auto["contact_role"] = (12 if rel else 10, f"{c['name']}, {c['title_exact']}: authority unknown", c["source_ids"])
        elif contacts:
            g = contacts[-1]
            ids = (g.get("business_email") or g.get("business_phone") or {}).get("source_ids", [])
            auto["contact_role"] = (8, "general contact route only", ids)
        else:
            auto["contact_role"] = (0, "no contact route", [])
        emails = [c["business_email"] for c in contacts if c.get("business_email")]
        e_off = [e for e in emails if set(e["source_ids"]) & off]
        auto["email"] = (15, "published on official page", e_off[0]["source_ids"]) if e_off else \
            (4, "found on a secondary source only", emails[0]["source_ids"]) if emails else (0, "no email found", [])
        phones = [c["business_phone"] for c in contacts if c.get("business_phone")]
        p_off = [x for x in phones if set(x["source_ids"]) & off]
        auto["phone"] = (10, "published on official page", p_off[0]["source_ids"]) if p_off else \
            (5, "from a directory or secondary source", phones[0]["source_ids"]) if phones else (0, "no phone found", [])
        fresh = all(V.months_between(V.parse_dt(s["retrieved_at"]), self.now) <= 12 for s in self.sources) if self.sources else False
        auto["freshness"] = (5, "all sources retrieved within 12 months", [any_src]) if fresh else \
            (2, "some sources older than 12 months", [any_src]) if self.sources else (0, "no sources", [])
        out = []
        for dim, mx in V.RUBRICS["data_confidence"].items():
            if dim in override:
                out.append(self.judged(dim, mx, override, "data"))
                continue
            pts, ev, ids = auto[dim]
            ids = [x for x in ids if x]
            if pts and not ids:
                pts, ev = 0, ev + " (no source to cite)"
            out.append({"dimension": dim, "points": pts, "max": mx, "evidence": ev, "source_ids": ids})
        return out

    def build(self):
        self.add_sources()
        comp = self.n.get("company") or {}
        if not comp.get("name"):
            self.p.append("company.name is required")
        if comp.get("size") and comp["size"] not in BANDS:
            self.p.append(f"company.size {comp['size']!r}: use micro, small, mid or large")
        locs = self.locations()
        contacts = self.contacts()
        fit = self.service_fit()
        sigs, bs_items = self.signals()
        icp_items = self.icp(fit)
        dc_items = self.data(locs, contacts)
        icp = sum(x["points"] for x in icp_items)
        dc = sum(x["points"] for x in dc_items)
        bs = min(100, sum(x["points"] for x in bs_items))
        svc = next(x["points"] for x in icp_items if x["dimension"] == "service_relevance")
        disq = self.n.get("disqualify")
        status_guess = "disqualified" if disq else "company_researched"
        tier = V.expected_tier({"status": status_guess}, icp, dc, bs, svc, self.cfg)
        status = {"A": "qualified", "B": "qualified", "research_queue": "research_queue",
                  "disqualify": "disqualified"}[tier]
        if self.n.get("needs_review") and status == "qualified":
            status = "needs_human_review"
        unknowns = list(self.n.get("unknowns") or [])
        if status == "qualified" and not any(c["name"] for c in contacts):
            # a good company with only a general inbox is not ready: find the person first
            status = "research_queue"
            if not any("decision-maker" in u.lower() for u in unknowns):
                unknowns.append("Named decision-maker (only a general contact found)")
            self.p_note = "no named decision-maker yet: status research_queue until one is found"
        city = (locs[0].get("city") or "").lower()
        key = self.site_dom or f"{re.sub(r'[^a-z0-9]+', ' ', (comp.get('name') or '').lower()).strip()}|{city}"
        notes = self.n.get("notes")
        if disq:
            notes = f"Disqualified: {disq}" + (f" | {notes}" if notes else "")
        return {
            "lead_id": f"TMP-{self.idx}",
            "dedupe_key": key,
            "company": {"name": comp.get("name"), "website": comp.get("website"), "industry": comp.get("industry"),
                        "business_category": comp.get("category"), "description": comp.get("description"),
                        "employee_range": comp.get("employee_range") or comp.get("size"),
                        "parent_company": comp.get("parent_company")},
            "locations": locs,
            "contacts": contacts,
            "service_fit": fit,
            "buying_signals": sigs,
            "scores": {"icp_fit": {"total": icp, "breakdown": icp_items},
                       "data_confidence": {"total": dc, "breakdown": dc_items},
                       "buying_signal_strength": {"total": bs, "breakdown": bs_items},
                       "unknowns": unknowns,
                       "score_explanation": self.n.get("why")},
            "priority_tier": tier,
            "status": status,
            "recommended_next_action": self.n.get("next_action"),
            "compliance": {"suppression_checked": False, "outreach_approval": "not_reviewed",
                           "jurisdiction": self.n.get("country"),
                           "notes": "Check local privacy and marketing rules before any outreach."},
            "sources": self.sources,
            "last_researched_at": iso(self.now),
            "notes": notes,
            "unknowns": unknowns,
        }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("notes", nargs="?", help="JSON file: one notes object or a list of them")
    ap.add_argument("--out", help="where to write the lead records (JSON list)")
    ap.add_argument("--size", choices=BANDS + ["any"], help="target size band; default target_size in SKILL.md")
    ap.add_argument("--today", help="YYYY-MM-DD, for signal decay (default: today)")
    ap.add_argument("--example", action="store_true", help="print a complete notes example and exit")
    args = ap.parse_args()
    if args.example:
        print(json.dumps(EXAMPLE, indent=2))
        return 0
    if not args.notes or not args.out:
        ap.error("give NOTES and --out (or --example to see the notes format)")
    try:
        data = json.loads(Path(args.notes).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        die(f"cannot read {args.notes}: {e}")
    notes = data if isinstance(data, list) else [data]
    now = datetime.strptime(args.today, "%Y-%m-%d").replace(tzinfo=timezone.utc) if args.today else datetime.now(timezone.utc)
    cfg = V.load_config(str(SKILL_MD) if SKILL_MD.exists() else None)
    target = args.size
    if not target and SKILL_MD.exists():
        m = re.search(r"^target_size:\s*(\w+)", SKILL_MD.read_text(encoding="utf-8"), re.M)
        target = m.group(1) if m else None
    records, bad = [], 0
    for i, n in enumerate(notes, 1):
        probs = []
        b = Builder(n, i, target, now, cfg, probs)
        rec = b.build()
        rep = V.Report()
        V.validate_lead(rep, json.loads(json.dumps(rec)), cfg, now)
        sc = rec["scores"]
        print(f"{rec['priority_tier']:<15} {rec['status']:<19} fit {sc['icp_fit']['total']:>3}  data "
              f"{sc['data_confidence']['total']:>3}  timing {sc['buying_signal_strength']['total']:>3}  {rec['company']['name']}")
        issues = probs + [e.split(": ", 1)[-1] for e in rep.errors
                          if not ("service_relevance > 10" in e and any("service_relevance above 10" in q for q in probs))]
        for msg in issues:
            print(f"    FIX: {msg}")
        if b.p_note:
            print(f"    note: {b.p_note}")
        for w in rep.warnings:
            print(f"    note: {w.split(': ', 1)[-1]}")
        bad += bool(issues)
        records.append(rec)
    Path(args.out).write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nWrote {len(records)} record(s) to {args.out}" + (f"; {bad} need fixes (see FIX lines)" if bad else "; all valid"))
    if not bad:
        print("Next: check_email_domain.py --update, then lead_repo.py merge --job <job>")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
