#!/usr/bin/env python3
"""Find business emails and phone numbers a company publishes on its own website.

Free, standard library only. Reads the home page plus the site's contact/about
pages (linked from the home page, or common paths such as /contact-us), and
looks in the page code as well as the visible text: mailto: and tel: links,
footers, contact settings embedded as JSON, and Cloudflare-protected emails,
which a plain text read misses.

It never guesses addresses, never contacts a mail server, honours robots.txt,
and fetches at most --max-pages pages per site with a pause between requests.
Everything it prints is a candidate: confirm it belongs to the company before use.

Usage:
  find_contacts.py https://company.com [more sites] [--country-code 971] [--json]

Each result shows the value, the page it was found on, how it was found, and
whether an email's domain matches the website (a different domain may belong to
the web designer, a parent company or a platform, so check it).
"""
import argparse
import html
import ipaddress
import json
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

for _s in (sys.stdout, sys.stderr):  # Windows consoles default to a code page that cannot print Arabic or emoji
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

UA = "Mozilla/5.0 (compatible; lead-research-contact-check/1.0)"
CONTACT_WORDS = re.compile(r"\b(contact|contacts|contact-?us|about|about-?us|who-we-are|reach-us|get-in-touch|locations?|branches|showrooms?|offices|imprint|impressum|enquir\w*|inquir\w*)\b", re.I)


def link_rank(u):
    u = u.lower()
    return 0 if "contact" in u or "enquir" in u or "inquir" in u or "touch" in u else 1 if "about" in u else 2
COMMON_PATHS = ["contact", "contact-us", "contactus", "contact.php", "contact.html", "contact-us.html",
                "about", "about-us", "en/contact", "en/contact-us"]
EMAIL = re.compile(r"(?<![\w.%+-])([A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24})(?![\w-])")
BAD_EMAIL = re.compile(r"\.(png|jpe?g|gif|svg|webp|css|js)$|@(\dx|example\.|sentry|wixpress|domain\.|email\.com$|yourdomain)|^(name|user|your|email)@", re.I)
TEL_LINK = re.compile(r"""(?:tel|callto|whatsapp|wa\.me/)[:/]*\s*([+()\d][\d\s().-]{6,20}\d)""", re.I)
PHONE_TEXT = re.compile(r"(?<![\w/.-])(\+\s?\d[\d\s().-]{7,17}\d|00\d[\d\s().-]{7,17}\d|0\d{1,3}[\s-]\d[\d\s-]{5,10}\d)(?![\w/.-])")
LABELLED = re.compile(r"(phone|tel|telephone|mobile|mob|call|whatsapp|fax|t|m|f)\s*[:.]\s*$", re.I)


def check_public(url):
    """Refuse addresses inside this computer or its network: a listed or redirecting site must not reach them."""
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError(f"not a web address: {url[:80]}")
    try:
        found = {i[4][0].split("%")[0] for i in socket.getaddrinfo(p.hostname, None)}
    except (OSError, UnicodeError):
        return  # does not resolve here: the request itself reports the error (or a proxy resolves it)
    for a in map(ipaddress.ip_address, found):
        a = getattr(a, "ipv4_mapped", None) or a
        if a.version == 4 and a in ipaddress.ip_network("198.18.0.0/15"):
            continue  # placeholder range that VPN and proxy apps use for public sites
        if a.is_private or a.is_loopback or a.is_link_local or a.is_reserved or a.is_multicast or a.is_unspecified:
            raise ValueError(f"{p.hostname} points inside this computer or network")


class PublicRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(PublicRedirects)


def fetch(url, timeout=15):
    check_public(url)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*;q=0.8"})
    with OPENER.open(req, timeout=timeout) as r:
        ctype = r.headers.get("Content-Type") or "html"
        if "html" not in ctype and "text/plain" not in ctype:
            return r.geturl(), ""
        raw = r.read(2_000_000)
        enc = r.headers.get_content_charset() or "utf-8"
        return r.geturl(), raw.decode(enc, errors="replace")


def site_root(url):
    if not re.match(r"https?://", url):
        url = "https://" + url
    p = urllib.parse.urlparse(url)
    return f"{p.scheme}://{p.netloc}", re.sub(r"^www\.", "", p.netloc.lower())


def robots_for(root):
    """Parsed robots.txt, or None (no restrictions) when it is missing or refused, as major crawlers treat 4xx."""
    try:
        _, text = fetch(root + "/robots.txt")
    except Exception:
        return None
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(text.splitlines())
    return rp


def norm_phone(p):
    digits = re.sub(r"\D", "", p)
    if digits.startswith("00"):
        digits = digits[2:]
    return digits


def cf_decode(hexstr):
    """Decode Cloudflare email protection, as the visitor's browser does."""
    try:
        key = int(hexstr[:2], 16)
        return "".join(chr(int(hexstr[i:i + 2], 16) ^ key) for i in range(2, len(hexstr), 2))
    except ValueError:
        return ""


def extract(page_url, text, host, cc):
    out = []
    for m in re.finditer(r"""data-cfemail=["']([0-9a-fA-F]+)["']|email-protection#([0-9a-fA-F]+)""", text):
        dec = cf_decode(m.group(1) or m.group(2))
        if "@" in dec:
            out.append(("email", dec, "protected email"))
    unescaped = html.unescape(text).replace("\\/", "/").replace("\\u0040", "@").replace("[at]", "@").replace("(at)", "@")
    for m in re.finditer(r"mailto:([^\"'?>\s]+)", unescaped, re.I):
        out.append(("email", urllib.parse.unquote(m.group(1)), "mailto link"))
    for m in EMAIL.finditer(unescaped):
        if re.search(r"(UID|Message-ID|cid)\s*[:=]\s*\"?$", unescaped[max(0, m.start() - 12):m.start()], re.I):
            continue  # calendar/event ids, not mailboxes
        out.append(("email", m.group(1), "page code" if "<" in unescaped[max(0, m.start() - 200):m.start()] else "page text"))
    for m in TEL_LINK.finditer(unescaped):
        out.append(("phone", m.group(1), "tel/whatsapp link"))
    visible = re.sub(r"<script.*?</script>|<style.*?</style>", " ", unescaped, flags=re.S | re.I)
    visible = re.sub(r"<[^>]+>", " ", visible)
    visible = re.sub(r"\s+", " ", visible)
    for m in PHONE_TEXT.finditer(visible):
        before = visible[max(0, m.start() - 14):m.start()]
        val = m.group(1)
        digits = norm_phone(val)
        labelled = bool(LABELLED.search(before.strip() + " :")) or bool(LABELLED.search(before))
        if not (8 <= len(digits) <= 15):
            continue
        if not labelled and not (cc and digits.startswith(cc)) and not val.strip().startswith("+"):
            continue  # unlabelled local-looking digit runs are usually IDs, not phones
        kind = "fax" if re.search(r"fax|\bf\s*[:.]", before, re.I) else "phone"
        out.append((kind, val, "page text"))
    res = []
    for kind, val, how in out:
        val = val.strip().strip(".,;\\\"'")
        if kind == "email":
            val = val.lower()
            if "@" not in val or val.startswith("@") or val.endswith("@") or BAD_EMAIL.search(val):
                continue
            dom = val.split("@", 1)[1]
            match = dom == host or dom.endswith("." + host) or host.endswith("." + dom) or \
                dom.split(".")[0].replace("-", "") in host.replace("-", "").replace(".", "")
            res.append({"type": "email", "value": val, "page": page_url, "found_in": how,
                        "domain_matches_site": match})
        else:
            val = re.sub(r"\s+", " ", val)
            if val.count(")") > val.count("("):
                val = val.replace(")", "")
            res.append({"type": kind, "value": val, "digits": norm_phone(val),
                        "page": page_url, "found_in": how})
    return res


def contact_links(base, text, host):
    links = []
    for m in re.finditer(r"""<a\b[^>]*href=["']([^"'#]+)["'][^>]*>(.*?)</a>""", text, re.I | re.S):
        href, label = m.group(1), re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(2))).strip()
        last = urllib.parse.urlparse(href).path.rstrip("/").rsplit("/", 1)[-1]
        # menu-style links only: the last path part or a short label (<= 4 words) names the page,
        # so "construction accounting services ... about us" articles are not taken for contact pages
        if CONTACT_WORDS.search(last.replace("_", "-")) or (len(label.split()) <= 4 and CONTACT_WORDS.search(label)):
            u = urllib.parse.urljoin(base, href)
            p = urllib.parse.urlparse(u)
            if p.scheme in ("http", "https") and re.sub(r"^www\.", "", p.netloc.lower()) == host:
                links.append(u.split("#")[0])
    return sorted(dict.fromkeys(links), key=link_rank)


def scan(site, max_pages, cc, delay):
    root, host = site_root(site)
    rp = robots_for(root)
    allowed = (lambda u: rp is None or rp.can_fetch(UA, u))
    queue = [site if re.match(r"https?://", site) else root]
    seen, found, pages, blocked = set(), [], [], []
    first = True
    while queue and len(pages) < max_pages:
        url = queue.pop(0)
        if url.rstrip("/") in seen:
            continue
        seen.add(url.rstrip("/"))
        if not allowed(url):
            blocked.append(url)
            continue
        try:
            if not first:
                time.sleep(delay)
            final, text = fetch(url)
        except urllib.error.HTTPError as e:
            if first:
                pages.append({"url": url, "status": e.code})
            first = False
            continue
        except Exception as e:  # network, TLS, timeout
            pages.append({"url": url, "status": f"error: {type(e).__name__}"})
            first = False
            continue
        thin = len(re.sub(r"\s+", " ", re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", text, flags=re.S | re.I))) < 400
        pages.append({"url": final, "status": 200, "thin": thin})
        found += extract(final, text, host, cc)
        if first:
            links = contact_links(final, text, host)[:6]
            contact_first = [u for u in links if link_rank(u) == 0]
            queue += contact_first + [f"{root}/{p}" for p in COMMON_PATHS if "contact" in p] + \
                [u for u in links if link_rank(u) > 0] + [f"{root}/{p}" for p in COMMON_PATHS if "contact" not in p]
        first = False
    emails = {f["value"] for f in found if f["type"] == "email"}
    found = [f for f in found if not (f["type"] == "email" and any(
        f["value"] != e and f["value"].startswith(e) and f["value"][len(e):].isalpha() for e in emails))]
    for f in found:
        if f["type"] != "email" and cc and not f["digits"].startswith(cc) and \
                (f["value"].lstrip().startswith(("+", "00")) or len(f["digits"]) > 10):
            f["note"] = f"not a +{cc} number"
    best = {}
    for f in found:  # keep one row per value, preferring links over text
        key = (f["type"], f.get("digits") or f["value"])
        if key not in best or f["found_in"].endswith("link") or f["found_in"] == "protected email":
            best[key] = f
    return {"site": root, "pages_read": pages, "blocked_by_robots": blocked,
            "contacts": sorted(best.values(), key=lambda f: (f["type"], f["value"]))}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sites", nargs="+")
    ap.add_argument("--country-code", default="", help="e.g. 971 for UAE, 91 for India: helps tell phone numbers from other digits")
    ap.add_argument("--max-pages", type=int, default=6)
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between requests to one site")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--all", action="store_true", help="also list phone numbers from other countries (group offices)")
    args = ap.parse_args()
    results = []
    for s in args.sites:  # one bad site must not lose the others
        try:
            results.append(scan(s, args.max_pages, args.country_code, args.delay))
        except Exception as e:
            results.append({"site": s, "pages_read": [{"url": s, "status": f"script error: {type(e).__name__}: {e}"}],
                            "blocked_by_robots": [], "contacts": []})
    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return
    for r in results:
        ok = [p for p in r["pages_read"] if p["status"] == 200]
        print(f"\n{r['site']}  ({len(ok)} page(s) read" + (f", {len(r['blocked_by_robots'])} blocked by robots.txt" if r["blocked_by_robots"] else "") + ")")
        if not ok:
            print("  the site refused or did not answer this script:", ", ".join(str(p["status"]) for p in r["pages_read"]) or "no response")
            print("  -> open its contact page with the agent's browser tool, or by hand; do not disguise the script to get in")
        elif all(p.get("thin") for p in ok) and not r["contacts"]:
            print("  the pages are almost empty without JavaScript (or show a bot check)")
            print("  -> open its contact page with the agent's browser tool, or by hand")
        elif not r["contacts"]:
            print("  no email or phone published on the pages read (contact form only, or not public)")
        foreign = [c for c in r["contacts"] if c.get("note") and not args.all]
        for c in r["contacts"]:
            if c in foreign:
                continue
            flag = "  <- different domain: check whose it is" if c["type"] == "email" and not c["domain_matches_site"] \
                else (f"  <- {c['note']}: check whose it is" if c.get("note") else "")
            print(f"  {c['type']:<6} {c['value']:<38} {c['found_in']:<18} {c['page']}{flag}")
        if foreign:
            print(f"  ({len(foreign)} phone number(s) from other countries hidden, e.g. group offices; --all shows them)")


if __name__ == "__main__":
    sys.exit(main())
