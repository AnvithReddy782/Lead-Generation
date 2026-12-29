"""Tests for the lead-intelligence scripts. Standard library only, no network:

    python -m unittest discover -s tests
"""
import contextlib
import copy
import csv
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "lead-intelligence"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SKILL / "scripts"))
import build_record as B  # noqa: E402
import find_contacts as F  # noqa: E402
import lead_repo as R  # noqa: E402
import validate_leads as V  # noqa: E402

KEY = "example-trading.ae"


def run(module, *argv):
    """Run a script's main() and return (exit code, output)."""
    out = io.StringIO()
    with mock.patch.object(sys, "argv", [module.__name__, *map(str, argv)]), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            code = module.main() or 0
        except SystemExit as e:
            code = e.code or 0
    return code, out.getvalue()


class RepoCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.data = self.tmp / "data"
        self.ok("init")

    def repo(self, *a):
        return run(R, "--data", self.data, *a)

    def ok(self, *a):
        code, out = self.repo(*a)
        self.assertEqual(code, 0, out)
        return out

    def notes(self, **company):
        n = copy.deepcopy(B.EXAMPLE[0])
        n["company"].update(company)
        return n

    def merge(self, notes, *a):
        src, out = self.tmp / "n.json", self.tmp / "l.json"
        src.write_text(json.dumps([notes]), encoding="utf-8")
        code, text = run(B, src, "--out", out, "--size", "small", "--today", "2026-12-29")
        self.assertEqual(code, 0, text)
        return self.ok("merge", out, *a)

    def master(self):
        return json.loads((self.data / "leads-master.json").read_text(encoding="utf-8"))["leads"]

    def edit(self, fn):
        p = self.data / "leads-master.json"
        m = json.loads(p.read_text(encoding="utf-8"))
        fn(m["leads"])
        p.write_text(json.dumps(m), encoding="utf-8")

    def check(self, *a):
        return self.ok("check", *a).split()[0]


class MergeKeepsSavedData(RepoCase):
    def test_notes_survive_and_new_notes_are_added_once(self):
        self.merge(self.notes())
        self.ok("status", "LEAD-00001", "needs_human_review", "--note", "Wants a demo in January")
        self.merge(self.notes())
        self.assertIn("Wants a demo in January", self.master()[KEY]["notes"])
        n = dict(self.notes(), notes="Opened a third branch")
        self.merge(n)
        self.merge(n)
        text = self.master()[KEY]["notes"]
        self.assertIn("Wants a demo in January", text)
        self.assertEqual(text.count("Opened a third branch"), 1)

    def test_email_and_its_check_survive(self):
        n = self.notes()
        n["people"][0]["email"] = "jane@example-trading.ae"
        self.merge(n)

        def checked(leads):
            leads[KEY]["contacts"][0]["business_email"].update(
                verification_status="domain_checked", checked_at="2026-12-20T00:00:00Z", check_method="mx")
        self.edit(checked)
        self.merge(n)  # same email found again, not re-checked
        self.assertEqual(self.master()[KEY]["contacts"][0]["business_email"]["verification_status"], "domain_checked")
        self.merge(self.notes())  # email not found this time
        self.assertEqual(self.master()[KEY]["contacts"][0]["business_email"]["value"], "jane@example-trading.ae")

    def test_company_details_are_not_blanked(self):
        self.merge(self.notes(parent_company="Example Group"))
        self.merge(self.notes(parent_company=None, description="New text"))
        comp = self.master()[KEY]["company"]
        self.assertEqual((comp["parent_company"], comp["description"]), ("Example Group", "New text"))

    def test_approval_survives_and_lead_stays_exportable(self):
        self.merge(self.notes())

        def approve(leads):
            leads[KEY]["contacts"][0]["outreach_permission"] = "permitted"
            leads[KEY]["compliance"].update(outreach_approval="approved", suppression_checked=True)
        self.edit(approve)
        self.ok("status", "LEAD-00001", "approved_for_outreach")
        self.merge(self.notes())
        lead = self.master()[KEY]
        self.assertEqual(lead["status"], "approved_for_outreach")
        self.assertTrue(lead["compliance"]["suppression_checked"])
        self.assertIn("Exported 1 lead", self.ok("export", "--out", self.tmp / "o.csv", "--outreach-ready"))
        rep = V.Report()
        V.validate_lead(rep, lead, V.load_config(None), V.parse_dt("2026-12-29"))
        self.assertEqual(rep.errors, [])

    def test_rejection_and_opt_out_survive(self):
        self.merge(self.notes())

        def block(leads):
            leads[KEY]["contacts"][0]["outreach_permission"] = "opted_out"
            leads[KEY]["compliance"]["outreach_approval"] = "rejected"
        self.edit(block)
        self.merge(self.notes())
        lead = self.master()[KEY]
        self.assertEqual(lead["contacts"][0]["outreach_permission"], "opted_out")
        self.assertEqual(lead["compliance"]["outreach_approval"], "rejected")

    def test_new_name_on_an_opted_out_email_stays_blocked(self):
        old = [{"name": None, "role_normalized": "general_contact", "outreach_permission": "opted_out",
                "business_email": {"value": "info@x.ae"}}]
        new = [{"name": "Sara", "role_normalized": "owner", "outreach_permission": "not_reviewed",
                "business_email": {"value": "info@x.ae"}}]
        merged = R.merge_contacts(old, new, {}, [])
        self.assertEqual([c["outreach_permission"] for c in merged], ["opted_out", "opted_out"])


class OptOuts(RepoCase):
    def test_phone_formats(self):
        for form in ("04 000 0000", "00971 4 000 0000", "+971 4 000 0000", "+971 (0)4 000 0000", "971-4-000-0000"):
            with self.subTest(form):
                self.ok("suppress", "--phone", form, "--reason", "opt-out")
                self.assertEqual(self.check("--name", "X", "--city", "Dubai", "--phone", "+971 4 000 0000"), "suppressed")
                self.assertEqual(self.check("--name", "X", "--city", "Dubai", "--phone", "04-0000000"), "suppressed")
                self.assertEqual(self.check("--name", "X", "--city", "Dubai", "--phone", "+971 4 000 0001"), "new")
                self.ok("unsuppress", "--phone", "+971 4 000 0000", "--reason", "test")

    def test_phone_opt_out_marks_saved_contact_and_blocks_merge(self):
        self.merge(self.notes())
        self.ok("suppress", "--phone", "04 000 0000", "--reason", "opt-out")
        self.assertIn("do_not_contact", [c["outreach_permission"] for c in self.master()[KEY]["contacts"]])
        self.assertIn("SKIPPED", self.merge(self.notes()))

    def test_domain_covers_emails_and_subdomains(self):
        self.ok("suppress", "--domain", "blocked.ae", "--reason", "opt-out")
        for a in (("--email", "a@blocked.ae"), ("--email", "a@mail.blocked.ae"), ("--website", "shop.blocked.ae")):
            self.assertEqual(self.check("--name", "Y", "--city", "Dubai", *a), "suppressed", a)
        self.assertEqual(self.check("--name", "Y", "--city", "Dubai", "--email", "a@notblocked.ae"), "new")

    def test_domain_opt_out_covers_a_saved_lead_without_that_website(self):
        n = self.notes(website=None)
        n["general_contact"]["email"] = "info@blocked.ae"
        self.merge(n)
        self.ok("suppress", "--domain", "blocked.ae", "--reason", "opt-out")
        self.assertIn("Exported 0 lead", self.ok("export", "--out", self.tmp / "o.csv"))

    def test_shared_mail_service_cannot_be_blocked_as_a_domain(self):
        self.assertNotEqual(self.repo("suppress", "--domain", "gmail.com", "--reason", "x")[0], 0)

    def test_suppressed_company_is_found_by_name(self):
        self.merge(self.notes())
        self.ok("suppress", "--domain", KEY, "--reason", "opt-out")
        self.assertEqual(self.check("--name", "Example Trading", "--city", "Dubai"), "suppressed")


class Identity(RepoCase):
    def test_arabic_names(self):
        a, b = "شركة النور ذ.م.م", "شركة الأمل"
        self.assertEqual(self.check("--name", a, "--city", "دبي"), "new")
        self.merge(self.notes(name=a, website=None))
        self.merge(self.notes(name=b, website=None))
        self.assertEqual(len(self.master()), 2)
        self.assertEqual(self.check("--name", "شركة النور", "--city", "Dubai"), "known_fresh")
        self.assertEqual(V.norm_name("شركة الأمل"), V.norm_name("شركة الامل"))
        self.assertEqual(V.norm_name("हिन्दी"), "हिन्दी")

    def test_no_duplicate_when_website_is_found_later(self):
        self.merge(self.notes(website=None))
        self.assertIn("key changed", self.merge(self.notes()))
        self.assertEqual(list(self.master()), [KEY])
        self.assertEqual(self.master()[KEY]["lead_id"], "LEAD-00001")

    def test_no_duplicate_when_website_is_missing_later(self):
        self.merge(self.notes())
        self.merge(self.notes(website=None))
        self.assertEqual(list(self.master()), [KEY])
        self.assertEqual(self.master()[KEY]["company"]["website"], "https://example-trading.ae")

    def test_different_companies_stay_apart(self):
        self.merge(self.notes())
        self.merge(self.notes(website="https://other.ae"))  # same name, other website
        n = self.notes(website=None)
        n["locations"][0]["city"] = "Sharjah"
        self.merge(n)  # same name, other city
        self.assertEqual(len(self.master()), 3)
        out = self.merge(self.notes(website=None))  # could be either Dubai lead: do not guess
        self.assertIn("check for a duplicate", out)
        self.assertEqual(len(self.master()), 4)


class Exports(RepoCase):
    def test_formulas_are_neutralised_and_phones_kept(self):
        self.ok("job", "start", "j", "--brief", "b")
        self.merge(self.notes(name='=HYPERLINK("http://x","y")'), "--job", "j")
        self.ok("export", "--out", self.tmp / "o.csv")
        for path in (self.tmp / "o.csv", self.data / "reports" / "j.csv"):
            with path.open(encoding="utf-8-sig", newline="") as fh:
                rows = list(csv.DictReader(fh))
            self.assertTrue(rows[0]["company"].startswith("'="), path)
            self.assertIn("+971 4 000 0000", [r["phone"] for r in rows])
        self.assertEqual([R.csv_safe(x) for x in ("+1+cmd|' /C calc'!A0", "@SUM(1)", " =1", "-x", "ok", 5)],
                         ["'+1+cmd|' /C calc'!A0", "'@SUM(1)", "' =1", "'-x", "ok", 5])


class DashboardChanges(RepoCase):
    def apply(self, *changes):
        f = self.tmp / "c.json"
        f.write_text(json.dumps({"format": "lead-dashboard-changes", "changes": [
            dict(c, id=str(i), lead_id="LEAD-00001") for i, c in enumerate(changes)]}), encoding="utf-8")
        return self.repo("apply", f)

    def test_impossible_dates_are_refused(self):
        self.merge(self.notes())
        code, out = self.apply({"type": "follow_up", "due": "2027-01-10", "at": "2026-12-28"},
                               {"type": "follow_up", "due": "2027-13-45", "at": "2026-12-29"},
                               {"type": "follow_up", "due": "2027-02-30", "at": "2026-12-29"})
        self.assertEqual(code, 1)
        self.assertIn("applied=1, already_applied=0, rejected=2", out)
        self.assertEqual(self.master()[KEY]["follow_up"]["due"], "2027-01-10")

    def test_applied_notes_survive_new_research_and_apply_is_repeatable(self):
        self.merge(self.notes())
        note = {"type": "note", "note": "Call after Eid", "at": "2026-12-28"}
        self.apply(note)
        self.assertIn("already_applied=1", self.apply(note)[1])
        self.merge(self.notes())
        self.assertIn("Call after Eid", self.master()[KEY]["notes"])


class DashboardApproval(RepoCase):
    apply = DashboardChanges.apply

    def approval(self, **change):
        c = next(c for c in self.master()[KEY]["contacts"] if (c.get("business_phone") or {}).get("value"))
        a = {"allowed": True, "no_opt_out": True, "by": "Alex", "contacts": [{
            "name": c.get("name"), "email": (c.get("business_email") or {}).get("value"),
            "phone": c["business_phone"]["value"]}]}
        return {"type": "status", "to": "approved_for_outreach", "at": "2026-12-29T01", "approval": dict(a, **change)}

    def refused(self, change, why):
        before = self.master()[KEY]
        code, out = self.apply(change)
        self.assertEqual(code, 1)
        self.assertIn(why, out)
        after = self.master()[KEY]
        self.assertEqual((before["status"], before["compliance"], before["contacts"]),
                         (after["status"], after["compliance"], after["contacts"]))

    def test_approve_then_contacted_then_responded(self):
        self.merge(self.notes())
        code, out = self.apply(self.approval(), {"type": "status", "to": "contacted", "at": "2026-12-29T02"},
                               {"type": "status", "to": "responded", "at": "2026-12-29T03"})
        self.assertEqual(code, 0, out)
        lead = self.master()[KEY]
        self.assertEqual(lead["status"], "responded")
        self.assertEqual(lead["compliance"]["approved_by"], "Alex")
        self.assertEqual([c["outreach_permission"] for c in lead["contacts"]].count("permitted"), 1)
        self.merge(self.notes())  # new research keeps the approval
        self.assertEqual(self.master()[KEY]["compliance"]["outreach_approval"], "approved")

    def test_incomplete_checklists_are_refused(self):
        self.merge(self.notes())
        for change, why in ((self.approval(allowed=False), "both checks"), (self.approval(no_opt_out="yes"), "both checks"),
                            (self.approval(contacts=[]), "at least one contact"),
                            (self.approval(contacts=[{"name": "Someone Else", "email": "x@y.ae"}]), "has changed"),
                            (dict(self.approval(), approval=None), "needs compliance")):
            with self.subTest(why=why):
                self.refused(change, why)
        self.refused({"type": "status", "to": "contacted", "at": "2026-12-29"}, "not allowed")

    def test_opt_outs_beat_an_approval(self):
        self.merge(self.notes())
        approve = self.approval()
        self.edit(lambda leads: [c.update(outreach_permission="opted_out") for c in leads[KEY]["contacts"]])
        self.refused(approve, "opted out")
        self.edit(lambda leads: [c.update(outreach_permission="not_reviewed") for c in leads[KEY]["contacts"]])
        self.ok("suppress", "--phone", "04 000 0000", "--reason", "opt-out")
        self.refused(approve, "do-not-contact list")

    def test_an_earlier_rejection_stands(self):
        self.merge(self.notes())
        self.edit(lambda leads: leads[KEY]["compliance"].update(outreach_approval="rejected"))
        self.refused(self.approval(), "rejected earlier")


class Dashboard(RepoCase):
    def report(self, seller):
        skill = self.tmp / "skill"
        (skill / "templates").mkdir(parents=True, exist_ok=True)
        shutil.copy(SKILL / "templates" / "dashboard.html", skill / "templates")
        shutil.copytree(SKILL / "assets", skill / "assets", dirs_exist_ok=True)
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        for k, v in seller.items():
            text, n = re.subn(rf"(?m)^(\s+{k}:)[^#\n]*", lambda m: f"{m.group(1)} {v}  ", text)
            self.assertEqual(n, 1)
        (skill / "SKILL.md").write_text(text, encoding="utf-8")
        with mock.patch.object(R, "SKILL_MD", skill / "SKILL.md"):
            out = self.ok("report")
        html = (self.data / "reports" / "dashboard.html").read_text(encoding="utf-8")
        blob = re.search(r'<script[^>]*id="lead-data"[^>]*>(.*?)</script>', html, re.S).group(1)
        return html, json.loads(blob)["seller"], out

    def test_neutral_and_offline_by_default(self):
        html, seller, _ = self.report({"company_name": "null", "logo": "null"})
        self.assertIsNone(seller["logo"])
        self.assertIsNone(re.search(r"sztech|zestwings", html, re.I))
        self.assertIsNone(re.search(r"""(?:src|href)=["']?(?:https?:)?//|@import|url\(\s*["']?(?:https?:)?//""", html))

    def test_name_and_logo_come_from_settings(self):
        _, seller, _ = self.report({"company_name": "Acme", "logo": "assets/sztech-logo.svg"})
        self.assertEqual(seller["company_name"], "Acme")
        self.assertTrue(seller["logo"].startswith("data:image/svg+xml;base64,"))

    def test_poppins_is_built_in(self):
        html, _, _ = self.report({})
        self.assertEqual(html.count("src:url(data:font/woff2;base64,"), 8)

    def test_security_policy_blocks_network_and_foreign_scripts(self):
        self.merge(self.notes(name="<!--<script>alert(1)</script>"))
        html, _, _ = self.report({})
        policy = re.search(r'Content-Security-Policy" content="([^"]+)"', html).group(1)
        self.assertIn("default-src 'none'", policy)
        self.assertRegex(policy, r"script-src 'sha256-[^' ]+';")
        self.assertNotIn("connect-src", policy)
        self.assertNotIn("<!--<script>", html)
        self.assertNotIn(str(Path.home()), html)

    def test_page_script_matches_the_page(self):
        page = (SKILL / "templates" / "dashboard.html").read_text(encoding="utf-8")
        # the security policy blocks inline handlers, so a button wired that way would do nothing
        self.assertEqual(re.findall(r"<[^>]*\son[a-z]+=[\"']", page), [])
        made = set(re.findall(r'id="([\w-]+)"', page))
        panels = {f"p-{k}" for k in re.findall(r"\['(\w+)', '", page.split("const TABS")[1].split("];")[0])}
        self.assertEqual(set(re.findall(r"\$\('([\w-]+)'\)", page)) - made - panels, set())

    def test_readme_pictures_exist(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        images = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", readme)
        self.assertTrue(images)
        for image in images:
            self.assertTrue((ROOT / image).is_file(), image)

    def test_opted_out_lead_is_marked_do_not_contact(self):
        self.merge(self.notes())
        self.edit(lambda leads: [c.update(outreach_permission="opted_out") for c in leads[KEY]["contacts"]])
        html, _, _ = self.report({})
        blob = re.search(r'<script[^>]*id="lead-data"[^>]*>(.*?)</script>', html, re.S).group(1)
        self.assertTrue(json.loads(blob)["leads"][0]["do_not_contact"])

    def test_session_report_holds_only_its_own_leads(self):
        for job, site in (("one", "https://one.ae"), ("two", "https://two.ae")):
            self.ok("job", "start", job, "--brief", "b")
            self.merge(self.notes(name=job, website=site), "--job", job)
        for name, want in (("one", 1), ("two", 1), ("dashboard", 2)):
            html = (self.data / "reports" / f"{name}.html").read_text(encoding="utf-8")
            data = json.loads(re.search(r'id="lead-data">(.*?)</script>', html, re.S).group(1))
            self.assertEqual(len(data["leads"]), want, name)
            self.assertEqual(len(data["jobs"]), want, name)
            self.assertEqual("two.ae" in html, name != "one")

    def test_missing_logo_only_warns(self):
        _, seller, out = self.report({"logo": "assets/nope.png"})
        self.assertIsNone(seller["logo"])
        self.assertIn("WARNING", out)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_page_script_parses(self):
        html = (SKILL / "templates" / "dashboard.html").read_text(encoding="utf-8")
        scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
        self.assertTrue(scripts)
        f = self.tmp / "page.js"
        f.write_text("\n".join(scripts), encoding="utf-8")
        p = subprocess.run([shutil.which("node"), "--check", str(f)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(p.returncode, 0, p.stdout.decode("utf-8", "replace"))


class Files(unittest.TestCase):
    def test_example_lead_is_valid(self):
        code, out = run(V, SKILL / "templates" / "example-lead.json", "--today", "2026-12-29")
        self.assertEqual(code, 0, out)

    def test_files_named_in_the_docs_exist(self):
        for md in SKILL.rglob("*.md"):
            for ref in re.findall(r"(?:references|workflows|templates|scripts|assets)/[\w-]+\.\w+", md.read_text(encoding="utf-8")):
                self.assertTrue((SKILL / ref).exists(), f"{md.name} names {ref}")

    def test_contact_finder_stays_out_of_the_local_network(self):
        for url in ("http://127.0.0.1/", "http://localhost:8000/", "http://192.168.1.1/", "http://169.254.169.254/",
                    "http://[::1]/", "file:///etc/passwd"):
            with self.subTest(url), self.assertRaises(ValueError):
                F.fetch(url)
        with self.assertRaises(ValueError):  # a public site that redirects inward
            F.PublicRedirects().redirect_request(None, None, 302, "", {}, "http://10.0.0.1/admin")
        F.check_public("https://93.184.215.14/")

    def test_contact_extraction(self):
        page = '<a href="mailto:info@acme.ae">Mail</a> <a href="tel:+97140000000">Call</a>'
        got = {(c["type"], c["value"]) for c in F.extract("https://acme.ae", page, "acme.ae", "971")}
        self.assertEqual(got, {("email", "info@acme.ae"), ("phone", "+97140000000")})
        self.assertEqual(F.site_root("www.acme.ae")[1], "acme.ae")


if __name__ == "__main__":
    unittest.main()
