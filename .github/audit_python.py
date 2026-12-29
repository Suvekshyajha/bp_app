"""Ask pip-audit about the packages of each service named. Fails for a known flaw that has a fixed version; one without
is only listed. Also fails when pip-audit gives no answer, so a broken check never looks like a clean one."""

import json
import subprocess
import sys

failed = False

for service in sys.argv[1:]:
    ran = subprocess.run(
        [sys.executable, "-m", "pip_audit", "-r", f"backend/{service}/requirements.txt", "--format", "json"],
        capture_output=True, text=True,
    )

    try:
        packages = json.loads(ran.stdout)["dependencies"]
    except (ValueError, KeyError):
        print(f"{service}: pip-audit gave no answer\n{ran.stderr}")
        failed = True
        continue

    flaws = [(package, flaw) for package in packages for flaw in package.get("vulns", [])]
    print(f"{service}: {len(packages)} packages, {len(flaws)} known flaws")

    for package, flaw in flaws:
        fixed = ", ".join(flaw["fix_versions"])
        print(f"  {package['name']} {package['version']} {flaw['id']}: {'fixed in ' + fixed if fixed else 'no fixed version yet'}")
        failed = failed or bool(fixed)

sys.exit(failed)
