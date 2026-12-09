"""Audit the installed Python environment and verify the official Linux CPU wheel."""
import argparse
from importlib.metadata import distributions
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen

WHEEL_SHA256 = "0955c7e3446326293f48af18fad67872fa31dee5a36a87690eb9e5be8b465be3"
WHEEL_URL = (
    "https://download-r2.pytorch.org/whl/cpu/"
    "torch-2.15.0%2Bcpu-cp312-cp312-manylinux_2_28_x86_64.whl"
)
SAFE_VALUE = re.compile(r"[A-Za-z0-9.!+_-]+")


def canonical(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def audit(inventory, audit_python, work):
    requirements = work / "requirements.txt"
    requirements.write_text("".join(f"{name}=={version}\n" for name, version in sorted(inventory.items())),
                            encoding="ascii")
    result = subprocess.run([audit_python, "-m", "pip_audit", "--disable-pip", "--no-deps",
                             "--format", "json", "--progress-spinner", "off", "-r", str(requirements)],
                            capture_output=True, text=True, timeout=180)
    entries = json.loads(result.stdout)["dependencies"]
    if {canonical(item["name"]) for item in entries} != set(inventory):
        raise ValueError("Incomplete audit inventory")
    packages = []
    for item in entries:
        packages.append({
            "name": canonical(item["name"]),
            "version": item.get("version"),
            "status": "unverified" if "skip_reason" in item else
                      "affected" if item.get("vulns") else "no_known_findings",
            "advisories": [
                {field: vuln.get(field, []) for field in ("id", "aliases", "fix_versions")}
                for vuln in item.get("vulns", [])
            ],
        })
    if result.returncode not in (0, 1):
        raise ValueError("Audit tool failed")
    return packages


def osv(version):
    request = Request("https://api.osv.dev/v1/query", headers={"Content-Type": "application/json"},
                      data=json.dumps({"package": {"ecosystem": "PyPI", "name": "torch"},
                                       "version": version}).encode(), method="POST")
    with urlopen(request, timeout=25) as response:
        result = json.load(response)
    return sorted(item["id"] for item in result.get("vulns", []))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audit-python", required=True)
    parser.add_argument("--torch-report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    inventory = {}
    for dist in distributions():
        name, version = canonical(dist.metadata["Name"]), dist.version
        if not SAFE_VALUE.fullmatch(name) or not SAFE_VALUE.fullmatch(version):
            raise ValueError("Unexpected package metadata")
        if name in inventory and inventory[name] != version:
            raise ValueError("Conflicting installed distribution versions")
        inventory[name] = version
    report = json.loads(args.torch_report.read_text(encoding="utf-8"))
    wheel = next(item for item in report["install"] if canonical(item["metadata"]["name"]) == "torch")
    download = wheel["download_info"]
    if (inventory["torch"] != "2.15.0+cpu" or download["url"] != WHEEL_URL
            or download["archive_info"]["hashes"]["sha256"] != WHEEL_SHA256):
        raise ValueError("Installed CPU wheel does not match the reviewed official artifact")
    torch_osv = {version: osv(version) for version in ("2.15.0+cpu", "2.15.0")}
    # Map the verified official local build to the public release for PyPI advisories.
    inventory["torch"] = "2.15.0"
    with TemporaryDirectory() as work:
        packages = audit(inventory, args.audit_python, Path(work))
    affected = [package for package in packages if package["status"] == "affected"]
    unknown = [package["name"] for package in packages if package["status"] == "unverified"]
    receipt = {
        "environment": "reproduced_linux_baseline" if args.baseline else "patched_linux_candidate",
        "packages": packages,
        "torch": {"installed_version": "2.15.0+cpu", "official_wheel_sha256": WHEEL_SHA256,
                  "pypi_advisory_version": "2.15.0", "osv": torch_osv,
                  "scope": "Python package advisories and wheel identity. Bundled native libraries are outside this audit."},
        "affected": [package["name"] for package in affected],
        "unverified": unknown,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(f"Audited {len(packages)} packages. Affected: {receipt['affected']}. Unverified: {unknown}.")
    print(f"::notice::Audit {receipt['environment']}: {len(packages)} packages, "
          f"{sum(len(package['advisories']) for package in affected)} findings, {len(unknown)} unverified.")
    for package in affected:
        identifiers = sorted({item["id"] for item in package["advisories"]})
        if all(SAFE_VALUE.fullmatch(identifier) for identifier in identifiers):
            print(f"::notice::{package['name']} {package['version']}: {', '.join(identifiers)}")
    if args.baseline:
        # The reproduced known-bad environment is a positive control for the scanner.
        return int(unknown != [] or not {"filelock", "pip"}.issubset(receipt["affected"])
                   or inventory["filelock"] != "4.2.4" or inventory["pip"] != "25.0.1")
    return int(bool(affected or unknown or any(torch_osv.values()))
               or inventory["filelock"] != "4.3.0" or inventory["pip"] != "26.3")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, StopIteration, subprocess.SubprocessError) as error:
        sys.exit(f"Audit incomplete ({type(error).__name__}).")
