"""Schedule maths, setup text and notifications for standing briefs. Standard library only.

Used by lead_repo.py (`brief ...` commands). Times are the computer's local time.
"""
import platform
import shutil
import subprocess
from datetime import datetime, timedelta

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
EVERY = ["daily", "weekdays", "weekly", "monthly"]
GRACE = timedelta(minutes=30)  # a scheduler that fires a little early still counts


def make_schedule(every, day=None, time="09:00", dom=None):
    """Validate and return a schedule dict, or raise ValueError with a plain message."""
    if every not in EVERY:
        raise ValueError(f"--every must be one of: {', '.join(EVERY)}")
    try:
        hh, mm = (int(x) for x in time.split(":"))
        assert 0 <= hh < 24 and 0 <= mm < 60
    except (ValueError, AssertionError):
        raise ValueError("--time must be HH:MM in 24-hour time, e.g. 09:00 or 17:30")
    s = {"every": every, "time": f"{hh:02d}:{mm:02d}"}
    if every == "weekly":
        d = (day or "mon").lower()[:3]
        if d not in DAYS:
            raise ValueError("--day must be a weekday name, e.g. mon or monday")
        s["day"] = d
    if every == "monthly":
        n = int(dom or 1)
        if not 1 <= n <= 28:
            raise ValueError("--day-of-month must be 1 to 28 (so every month has it)")
        s["day_of_month"] = n
    s["text"] = describe(s)
    s["cron"] = cron(s)
    return s


def describe(s):
    t = s["time"]
    if s["every"] == "daily":
        return f"every day at {t}"
    if s["every"] == "weekdays":
        return f"Monday to Friday at {t}"
    if s["every"] == "weekly":
        return f"every {DAY_NAMES[DAYS.index(s['day'])]} at {t}"
    n = s["day_of_month"]
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"on the {n}{suffix} of every month at {t}"


def cron(s):
    hh, mm = s["time"].split(":")
    m, h = int(mm), int(hh)
    if s["every"] == "daily":
        return f"{m} {h} * * *"
    if s["every"] == "weekdays":
        return f"{m} {h} * * 1-5"
    if s["every"] == "weekly":
        return f"{m} {h} * * {(DAYS.index(s['day']) + 1) % 7}"
    return f"{m} {h} {s['day_of_month']} * *"


def _matches(s, d):
    if s["every"] == "weekdays":
        return d.weekday() < 5
    if s["every"] == "weekly":
        return d.weekday() == DAYS.index(s["day"])
    if s["every"] == "monthly":
        return d.day == s["day_of_month"]
    return True


def _at(s, d):
    hh, mm = (int(x) for x in s["time"].split(":"))
    return datetime(d.year, d.month, d.day, hh, mm)


def last_slot(s, now):
    """Most recent scheduled time at or before now (+grace)."""
    probe = now + GRACE
    for back in range(0, 40):
        d = (probe - timedelta(days=back)).date()
        if _matches(s, d) and _at(s, d) <= probe:
            return _at(s, d)
    return None


def next_slot(s, now):
    for ahead in range(0, 40):
        d = (now + timedelta(days=ahead)).date()
        if _matches(s, d) and _at(s, d) > now + GRACE:
            return _at(s, d)
    return None


def fmt(dt):
    return dt.strftime("%a %d %b %Y %H:%M") if dt else "never"


# ------------------------------------------------------------------ setup instructions
def run_prompt(name):
    return (f"Use the lead-intelligence skill to run the scheduled search for standing brief {name}. "
            f"Nobody is watching this run: follow workflows/scheduled-runs.md, ask no questions, "
            f"contact no one, spend nothing.")


def windows_days(s):
    return {"daily": "/SC DAILY", "weekdays": "/SC WEEKLY /D MON,TUE,WED,THU,FRI",
            "weekly": f"/SC WEEKLY /D {s.get('day', 'mon').upper()}",
            "monthly": f"/SC MONTHLY /D {s.get('day_of_month', 1)}"}[s["every"]]


def setup_text(name, s, tool=None):
    p = run_prompt(name)
    when = s["text"]
    blocks = {
        "claude-desktop": [
            "Claude desktop app: ask Claude to create a scheduled task with this prompt and schedule.",
            f"  Prompt:   {p}",
            f"  Schedule: {when} (cron {s['cron']})",
            "  Runs on this computer while the app is open, so it can reach the lead data folder."],
        "claude-code": [
            "Claude Code (terminal): /loop repeats only while that session stays open.",
            "  For a lasting schedule use the computer's scheduler (see windows / cron / launchd) with headless mode:",
            f'  claude -p "{p}"',
            "  Pre-approve what the run needs (running python, reading and writing files, web search and fetch)",
            "  with --allowedTools or your permission settings, or the run stops at the first permission prompt.",
            "  Cloud /schedule runs in the cloud and cannot see a lead folder on this computer."],
        "codex": [
            "Codex app: Automations. In a Codex thread, ask it to create an automation with this prompt and schedule,",
            "  for the project folder that can reach the lead data folder.",
            f"  Prompt:   {p}",
            f"  Schedule: {when}",
            "  Local automations run while the Codex app is open and the project is on disk.",
            "  Its sandbox must allow writing the data folder and web access; results land in the Codex inbox.",
            f'  Codex CLI alternative with the computer\'s scheduler: codex exec "{p}"',
            "  (codex exec is read-only by default; give it write access to the data folder and network as its docs describe)."],
        "antigravity": [
            "Google Antigravity: type /automation (or Automations tab > Create with Prompt) and give it:",
            f"  Prompt:   {p}",
            f"  Schedule: {when} (cron {s['cron']})",
            "  Use a local automation (Antigravity app on this computer). New automations start Paused: switch it on.",
            "  Cloud automations cannot see a lead folder on this computer."],
        "cursor": [
            "Cursor Automations run as cloud agents, so they cannot see a lead folder on this computer.",
            "  Use them only if data_dir points into a private git repository the automation checks out and commits to.",
            f"  Otherwise use the computer's scheduler. Cron for its trigger: {s['cron']}"],
        "windows": [
            "Windows Task Scheduler (runs with the agent apps closed; the computer must be on and signed in):",
            f'  schtasks /Create /TN "lead-intelligence {name}" {windows_days(s)} /ST {s["time"]} /TR "<agent command>"',
            f'  <agent command> is your agent\'s headless form, e.g.  claude -p "{p}"  or  codex exec "{p}"',
            "  Put the command in a small .cmd file if the quoting gets long, and point /TR at that file.",
            f'  Remove it later with: schtasks /Delete /TN "lead-intelligence {name}" /F'],
        "cron": [
            "cron (Linux, or macOS if you prefer it to launchd). Add this line with `crontab -e`:",
            f'  {s["cron"]} <agent command>   # e.g. claude -p "..." or codex exec "..."'],
        "launchd": [
            "macOS launchd: create ~/Library/LaunchAgents/com.lead-intelligence." + name + ".plist with",
            "  ProgramArguments = your agent's headless command and StartCalendarInterval for "
            f"{when}, then `launchctl load` it."],
        "other": [
            "Any other agent: use its scheduled-task or automation feature if it has one, with:",
            f"  Prompt:   {p}",
            f"  Schedule: {when} (cron {s['cron']})",
            "  It must run on this computer (or wherever data_dir lives). With no scheduler, use the",
            "  computer's own (windows / cron / launchd) to start the agent's headless mode with the prompt."],
    }
    keys = [tool] if tool else list(blocks)
    out = [f"Standing brief {name}: {when}.", f"Scheduled prompt (paste as-is): {p}", ""]
    for k in keys:
        out += blocks[k] + [""]
    out.append("Missed a run because the computer was off? The next run catches up once; the script never runs a slot twice.")
    return "\n".join(out)


# ------------------------------------------------------------------ notification
def notify(title, message):
    """Best-effort desktop notification. Returns (sent, how)."""
    title, message = title[:60], message[:220]
    system = platform.system()
    try:
        if system == "Windows":
            ps = shutil.which("powershell") or shutil.which("pwsh")
            if not ps:
                return False, "PowerShell not found"
            safe = lambda x: x.replace("'", "''")
            script = ("Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; "
                      "$n = New-Object System.Windows.Forms.NotifyIcon; $n.Icon = [System.Drawing.SystemIcons]::Information; "
                      f"$n.BalloonTipTitle = '{safe(title)}'; $n.BalloonTipText = '{safe(message)}'; $n.Visible = $true; "
                      "$n.ShowBalloonTip(10000); Start-Sleep -Seconds 6; $n.Dispose()")
            subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", script], timeout=30,
                           capture_output=True, check=True)
            return True, "Windows notification"
        if system == "Darwin":
            esc = lambda x: x.replace("\\", "\\\\").replace('"', '\\"')
            subprocess.run(["osascript", "-e", f'display notification "{esc(message)}" with title "{esc(title)}"'],
                           timeout=15, capture_output=True, check=True)
            return True, "macOS notification"
        if shutil.which("notify-send"):
            subprocess.run(["notify-send", title, message], timeout=15, capture_output=True, check=True)
            return True, "notify-send"
        return False, "no desktop notifier on this system"
    except Exception as e:  # never fail a run over a notification
        return False, f"notification failed: {type(e).__name__}"
