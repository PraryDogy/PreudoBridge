import subprocess
import sys

result = subprocess.run(
    ["ruff", "check", "--select", "F401", "--fix", "."],
    capture_output=True,
    text=True,
)

print(result.stdout)
if result.stderr:
    print(result.stderr, file=sys.stderr)

sys.exit(result.returncode)