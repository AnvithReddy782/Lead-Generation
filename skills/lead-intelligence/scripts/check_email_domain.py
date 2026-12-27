#!/usr/bin/env python3
"""Free email check: format + does the email's domain accept mail (MX record).

Usage:
    python scripts/check_email_domain.py LEADS.json [--update]
    python scripts/check_email_domain.py --email someone@example.com

What it proves: the address is well-formed and its domain publishes a mail
server. What it does NOT prove: that the mailbox exists or will accept mail.
No paid service, no account, no mailbox probing. Uses the system's
`nslookup` (Windows/macOS/Linux) or `dig`.

With --update, emails whose verification_status is `not_checked` or
`syntax_checked` become `domain_checked` (MX found) or keep their status with
a note (format bad / no MX). Other statuses are left alone and only get a note.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

for _s in (sys.stdout, sys.stderr):  # Windows consoles default to a code page that cannot print Arabic or emoji
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@([A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+)$")
UPGRADABLE = {"not_checked", "syntax_checked"}
_cache = {}


def mx_records(domain):
    """Return (list_of_mx_hosts, error). An empty list with no error means no MX."""
    if domain in _cache:
        return _cache[domain]
    result = ([], "no DNS tool found (need nslookup or dig)")
    if shutil.which("dig"):
        try:
            out = subprocess.run(["dig", "+short", "MX", domain], capture_output=True, text=True, timeout=15).stdout
            hosts = [line.split()[-1].rstrip(".") for line in out.splitlines() if line.strip()]
            result = (hosts, None)
        except Exception as exc:  # noqa: BLE001
            result = ([], f"dig failed: {exc}")
    elif shutil.which("nslookup"):
        try:
            proc = subprocess.run(["nslookup", "-type=mx", domain], capture_output=True, text=True, timeout=15)
            out = proc.stdout + proc.stderr
            hosts = re.findall(r"mail exchanger\s*=\s*(?:\d+\s+)?(\S+)", out, re.I)
            hosts = [h.rstrip(".") for h in hosts]
            if not hosts and re.search(r"timed out|server failed|can't find .*: Server failed", out, re.I):
                result = ([], "DNS lookup failed or timed out")
            else:
                result = (hosts, None)
        except Exception as exc:  # noqa: BLE001
            result = ([], f"nslookup failed: {exc}")
    # A single "null MX" (RFC 7505) means the domain explicitly accepts no mail.
    hosts, err = result
    if hosts and all(h.strip("()").lower() in {"", ".", "root"} for h in hosts):
        result = ([], None)
    _cache[domain] = result
    return result


def check(email):
    email = (email or "").strip()
    m = EMAIL_RE.match(email)
    if not m:
        return {"email": email, "format_ok": False, "mx": [], "result": "bad_format"}
    hosts, err = mx_records(m.group(1).lower())
    if err:
        return {"email": email, "format_ok": True, "mx": [], "result": "lookup_error", "error": err}
    return {"email": email, "format_ok": True, "mx": hosts, "result": "mx_found" if hosts else "no_mx"}


def apply(field, res, now):
    status = field.get("verification_status", "not_checked")
    note = {
        "mx_found": f"MX found ({', '.join(res['mx'][:2])}) on {now[:10]}; mailbox not tested.",
        "no_mx": f"No MX record for domain on {now[:10]}; email likely cannot receive mail.",
        "bad_format": f"Email format invalid (checked {now[:10]}).",
        "lookup_error": f"MX lookup failed on {now[:10]}: {res.get('error')}",
    }[res["result"]]
    if res["result"] == "mx_found" and status in UPGRADABLE:
        field["verification_status"] = "domain_checked"
        field["check_method"] = "free MX lookup (scripts/check_email_domain.py)"
        field["checked_at"] = now
    elif res["result"] in {"no_mx", "bad_format"} and status in UPGRADABLE:
        field["confidence"] = "low"
    field["notes"] = (field.get("notes") + " " if field.get("notes") else "") + note
    return field


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("leads", nargs="?")
    ap.add_argument("--email")
    ap.add_argument("--update", action="store_true", help="write results back into the leads file")
    args = ap.parse_args()

    if args.email:
        print(json.dumps(check(args.email), indent=2))
        return
    if not args.leads:
        ap.error("give a leads file or --email")

    path = Path(args.leads)
    data = json.loads(path.read_text(encoding="utf-8"))
    leads = data.get("leads", [data]) if isinstance(data, dict) else data
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    counts = {}
    for lead in leads:
        for i, c in enumerate(lead.get("contacts") or []):
            field = c.get("business_email")
            if not isinstance(field, dict) or not field.get("value"):
                continue
            res = check(field["value"])
            counts[res["result"]] = counts.get(res["result"], 0) + 1
            print(f"{lead.get('lead_id')} contacts[{i}] {res['email']}: {res['result']}"
                  + (f" ({', '.join(res['mx'][:2])})" if res["mx"] else "")
                  + (f" - {res['error']}" if res.get("error") else ""))
            if args.update:
                apply(field, res, now)
    if args.update:
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Updated {path}")
    print("Summary:", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "no emails found")


if __name__ == "__main__":
    main()
