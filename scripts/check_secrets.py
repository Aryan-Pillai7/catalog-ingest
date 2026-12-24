# Fails if a password or key was ever committed. Looks through the whole Git history, since deleting a key later
# does not remove it. Prints where it is, never the value.

import re
import subprocess
import sys

PATTERNS = {
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY",
    "GitHub token": r"\b(gh[pousr]_\w{30,}|github_pat_\w{30,})",
    "cloud or AI key": r"\b(AKIA[0-9A-Z]{16}|AIza[\w-]{30,}|sk-[\w-]{20,}|xox[abprs]-[\w-]{10,})",
    "webhook": r"hooks\.slack\.com/services/\w+/\w+",
    "password in an address": r"\w+://[^\s/:@\"']+:[^\s/@\"'{$]+@",
    "assigned secret": r"(?i)(api_?key|passw(or)?d|secret|token)\w*[\"']?\s*[=:]\s*[\"']?(?=\w*\d)[\w+/-]{16,}",
}
PRIVATE = re.compile(r"(^|/)(\.env(?!\.example$).*|private/.*|.*\.(pem|key))$")


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, check=True).stdout.decode("utf-8", "replace")


def main():
    found = {f"{path}: private file" for path in git("log", "--all", "--format=", "--name-only").split("\n")
             if PRIVATE.search(path)}  # fmt: skip
    commit = path = ""
    for line in git("log", "--all", "-p", "--format=commit %h").split("\n"):
        if line.startswith("commit "):
            commit = line[7:]
        elif line.startswith("+++ "):
            path = line[6:]
        elif line.startswith("+"):
            found |= {f"{path} in {commit}: {name}" for name, regex in PATTERNS.items() if re.search(regex, line)}
    print("\n".join(sorted(found)) or "No secrets in the Git history")
    return bool(found)


if __name__ == "__main__":
    sys.exit(main())
