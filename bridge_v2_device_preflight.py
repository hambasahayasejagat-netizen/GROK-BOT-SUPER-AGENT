#!/usr/bin/env python3
"""Read-only Termux Bridge preflight; posts a redacted report to Issue #1."""
import hashlib, json, os, subprocess, urllib.request
from pathlib import Path
try:
    from dotenv import dotenv_values
except Exception:
    dotenv_values = None
ROOT = Path(__file__).resolve().parent
REPO = "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT"
API = "https://api.github.com"
FILES = ("bridge_agent.py", "bridge_agent_v2.py", "bridge_task_ledger.json",
         "bridge_last_comment.txt", "bridge_update.py", "bridge_approval.py",
         "bridge_runtime_diagnostic.py", ".termux/boot/start-grok-bridge")
def info(rel):
    # Termux:Boot lives under the Android app's HOME, not the repository.
    p = (Path.home() / ".termux" / "boot" / "start-grok-bridge"
         if rel == ".termux/boot/start-grok-bridge" else ROOT / rel)
    try:
        if p.is_symlink(): return {"state": "SYMLINK"}
        if not p.exists(): return {"state": "MISSING"}
        if not p.is_file(): return {"state": "NOT_FILE"}
        st = p.stat()
        if st.st_size > 2000000: return {"state": "TOO_LARGE", "bytes": st.st_size}
        data = p.read_bytes()
        out = {"state": "PRESENT", "bytes": st.st_size,
               "sha256": hashlib.sha256(data).hexdigest(), "mode": oct(st.st_mode & 511)}
        if rel == "bridge_last_comment.txt":
            try:
                raw = data.decode("ascii")
                out["cursor"] = int(raw) if raw.isdigit() and (raw == "0" or not raw.startswith("0")) else "INVALID"
            except Exception: out["cursor"] = "INVALID"
        elif rel == "bridge_task_ledger.json":
            try:
                obj = json.loads(data); records = obj.get("records", {}) if isinstance(obj, dict) else None
                if not isinstance(records, dict): out["ledger"] = "INVALID_SCHEMA"
                else:
                    counts = {}
                    for rec in records.values():
                        status = rec.get("status", "UNKNOWN") if isinstance(rec, dict) else "INVALID"
                        counts[status] = counts.get(status, 0) + 1
                    out["ledger"] = {"records": len(records), "statuses": counts}
            except Exception: out["ledger"] = "INVALID_JSON"
        elif rel.endswith("start-grok-bridge"):
            t = data.decode("utf-8", "replace")
            out["boot_target"] = "V2" if "bridge_agent_v2.py" in t else "LEGACY" if "bridge_agent.py" in t else "UNKNOWN"
        return out
    except Exception as exc: return {"state": "ERROR", "error": type(exc).__name__}
def processes():
    found = []
    try: entries = list(Path("/proc").iterdir())
    except Exception as exc: return {"state": "UNAVAILABLE", "error": type(exc).__name__}
    for e in entries:
        if not e.name.isdigit(): continue
        try:
            args = (e / "cmdline").read_bytes().split(bytes([0]))
            if (e / "cwd").resolve() != ROOT.resolve(): continue
            names = [Path(x.decode("utf-8", "replace")).name for x in args if x]
            for script in ("bridge_agent.py", "bridge_agent_v2.py", "app.py"):
                if script in names: found.append({"script": script, "pid": int(e.name)}); break
        except (OSError, PermissionError): pass
    return found
def main():
    token = os.getenv("GITHUB_TOKEN")
    if not token and dotenv_values: token = dotenv_values(ROOT / ".env").get("GITHUB_TOKEN")
    if not isinstance(token, str) or not token.strip():
        print("PREFLIGHT: TOKEN_UNAVAILABLE; no report sent"); return 2
    report = {"title": "Bridge V2 read-only device preflight", "files": {f: info(f) for f in FILES},
              "processes": processes()}
    try:
        p = subprocess.run(["git", "-C", str(ROOT), "status", "--short", "--branch"],
            capture_output=True, text=True, timeout=12, stdin=subprocess.DEVNULL,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
        report["git_status"] = {"exit": p.returncode,
            "lines": [x[:220] for x in p.stdout.splitlines()[:60]
                      if ".env" not in x and "memory.json" not in x and "tasks.json" not in x]}
    except Exception as exc: report["git_status"] = {"error": type(exc).__name__}
    try:
        with urllib.request.urlopen("http://127.0.0.1:5000/health", timeout=3) as r:
            report["flask_health"] = {"status": r.status, "body": r.read(500).decode("utf-8", "replace")}
    except Exception as exc: report["flask_health"] = {"state": "UNAVAILABLE", "error": type(exc).__name__}
    fence = chr(96) * 3
    body = "## " + report["title"] + "\n\n" + fence + "json\n" + json.dumps(report, ensure_ascii=False, indent=2)[:45000] + "\n" + fence
    req = urllib.request.Request(API + "/repos/" + REPO + "/issues/1/comments",
        data=json.dumps({"body": body}).encode(),
        headers={"Authorization": "Bearer " + token.strip(), "Accept": "application/vnd.github+json",
          "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "GROK-Bridge-ReadOnly-Preflight",
          "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r: result = json.loads(r.read(100000).decode())
        print("PREFLIGHT_REPORT: SENT"); print("ISSUE_COMMENT_ID:", result.get("id", "unknown"))
        print("DEVICE_CHANGES: NONE"); return 0
    except Exception as exc:
        print("PREFLIGHT_REPORT: FAILED (" + type(exc).__name__ + ")"); return 1
if __name__ == "__main__": raise SystemExit(main())
