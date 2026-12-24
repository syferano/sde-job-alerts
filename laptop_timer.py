"""A 5-minute timer on this Windows laptop that asks GitHub to run the watcher.

GitHub's own schedule starts a run only every few hours. While the laptop is on, this timer
asks GitHub for a run every 5 minutes (a workflow dispatch, through the GitHub CLI `gh`
signed in on this laptop). The check itself still runs on GitHub, with the Telegram secrets
stored there and the one saved state, so the laptop holds no token and the two can never
send the same alert twice. When the laptop is off or asleep, GitHub's own schedule carries on.

    python laptop_timer.py install     copy this file to %LOCALAPPDATA%\\sde-job-alerts and add
                                       the Task Scheduler task (every 5 minutes, no window)
    python laptop_timer.py uninstall   remove the task
    python laptop_timer.py status      the task's last and next run, and the end of the log
    python laptop_timer.py run         one tick: what the task runs

Log: %LOCALAPPDATA%\\sde-job-alerts\\timer.log (last 300 lines kept). Set up 24 Dec 2026.
"""
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

REPO = "syferano/sde-job-alerts"
WORKFLOW = "watch.yml"
TASK = "SDE job alerts (every 5 min)"
HOME = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "sde-job-alerts"
LOG = HOME / "timer.log"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)   # child consoles (gh, powershell) stay hidden


def gh(*args):
    exe = shutil.which("gh") or r"C:\Program Files\GitHub CLI\gh.exe"
    return subprocess.run([exe, *args], capture_output=True, text=True, timeout=60, creationflags=NO_WINDOW)


def powershell(script):
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                          capture_output=True, text=True, timeout=60, creationflags=NO_WINDOW)


def log(msg):
    HOME.mkdir(parents=True, exist_ok=True)
    lines = LOG.read_text(encoding="utf-8").splitlines()[-299:] if LOG.exists() else []
    lines.append(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}")
    LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run():
    """One tick: ask GitHub for a run, unless one is already queued or running."""
    try:
        runs = gh("run", "list", "-R", REPO, "--workflow", WORKFLOW, "--limit", "5", "--json", "status", "-q", ".[].status")
        if runs.returncode != 0:
            log("couldn't reach GitHub: " + (runs.stderr or runs.stdout).strip()[:200])
            return 1
        busy = [s for s in runs.stdout.split() if s != "completed"]
        if busy:
            log(f"a run is already {busy[0]}; skipped")
            return 0
        r = gh("workflow", "run", WORKFLOW, "-R", REPO, "--ref", "main")
        log("asked GitHub for a run" if r.returncode == 0 else "request failed: " + (r.stderr or r.stdout).strip()[:200])
        return r.returncode
    except Exception as e:  # noqa: BLE001 - a tick must never pop up an error; it goes to the log
        log(f"error: {type(e).__name__}: {e}")
        return 1


def install():
    if gh("auth", "status").returncode != 0:
        sys.exit("The GitHub CLI isn't signed in. Run `gh auth login` first.")
    pyw = Path(sys.executable).with_name("pythonw.exe")
    if not pyw.exists():
        sys.exit(f"pythonw.exe not found next to {sys.executable}.")
    HOME.mkdir(parents=True, exist_ok=True)
    target = HOME / "laptop_timer.py"
    shutil.copyfile(__file__, target)
    r = powershell(f"""
$a = New-ScheduledTaskAction -Execute '{pyw}' -Argument '"{target}" run'
$t = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5)
$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
     -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 2)
Register-ScheduledTask -TaskName '{TASK}' -Action $a -Trigger $t -Settings $s -Force `
    -Description 'Asks GitHub to run the SDE job-alerts watcher (github.com/{REPO}) every 5 minutes while this laptop is on. Remove: python laptop_timer.py uninstall' | Out-Null
""")
    if r.returncode != 0:
        sys.exit("Couldn't add the task:\n" + r.stderr.strip())
    log("timer installed")
    print(f'Added the task "{TASK}": every 5 minutes, first tick in about a minute. Log: {LOG}')


def uninstall():
    r = powershell(f"Unregister-ScheduledTask -TaskName '{TASK}' -Confirm:$false")
    print("Removed the task." if r.returncode == 0 else "No such task, or it couldn't be removed:\n" + r.stderr.strip())


def status():
    r = powershell(f"$i = Get-ScheduledTask -TaskName '{TASK}' | Get-ScheduledTaskInfo; "
                   "'last run: ' + $i.LastRunTime + ' (result ' + $i.LastTaskResult + ')'; 'next run: ' + $i.NextRunTime")
    print(r.stdout.strip() or "The task isn't installed.")
    if LOG.exists():
        print("\n".join(LOG.read_text(encoding="utf-8").splitlines()[-10:]))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    actions = {"install": install, "uninstall": uninstall, "status": status, "run": run}
    if cmd not in actions:
        sys.exit(__doc__)
    sys.exit(actions[cmd]() or 0)
