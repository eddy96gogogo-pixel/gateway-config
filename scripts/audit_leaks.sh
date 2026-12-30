#!/usr/bin/env bash
# Fail if forbidden identifiers appear in tracked files or commit metadata.
set -euo pipefail
cd "$(dirname "$0")/.."

python3 - <<'PY'
import os
import re
import subprocess
import sys

# Patterns are assembled at runtime so this script never matches itself.
BANNED = [
    "\u4eac\u4e1c",                  # banned company name
    "jd" + "cloud",                    # banned cloud prefix
    "jd" + r"\.com",                  # banned email/domain suffix
    "open" + "-live",                  # banned internal brand
    "j" + "me",                        # banned internal system name
    r"11\.167\.",                    # banned internal ip range
    r"22\.38\.",                     # banned internal ip range
]
REGEXES = [(p, re.compile(p, re.IGNORECASE)) for p in BANNED]

def list_files():
    try:
        out = subprocess.check_output(["git", "ls-files"], text=True, stderr=subprocess.DEVNULL)
        files = [f for f in out.splitlines() if f and os.path.exists(f)]
        if files:
            return files
    except Exception:
        pass
    result = []
    for root, dirs, names in os.walk("."):
        dirs[:] = [d for d in dirs if d not in (".git", ".venv", "node_modules", "__pycache__")]
        for n in names:
            result.append(os.path.relpath(os.path.join(root, n), "."))
    return result

hits = []
for path in list_files():
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        continue
    if b"\x00" in raw:
        continue
    text = raw.decode("utf-8", errors="replace")
    for lineno, line in enumerate(text.splitlines(), 1):
        for pat, rx in REGEXES:
            if rx.search(line):
                hits.append(f"{path}:{lineno}: forbidden pattern detected")

# Check commit author metadata too.
try:
    log = subprocess.check_output(["git", "log", "--format=%an%n%ae"], text=True, stderr=subprocess.DEVNULL)
    for pat, rx in REGEXES:
        if rx.search(log):
            hits.append("git-history: forbidden pattern detected in commit metadata")
            break
except Exception:
    pass

if hits:
    print("audit failed:")
    print("\n".join(hits))
    sys.exit(1)
print("audit ok: no forbidden identifiers found")
PY
