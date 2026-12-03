#!/usr/bin/env python3
"""Isolated container gate. Approvals are signed by an operator outside this process."""
import argparse
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "container_demo" / "compose.yaml"
STATE = ROOT / ".container_gate"


def check_record(record, public_key):
    change_id = record["change_id"]
    version = record["target_version"]
    if not re.fullmatch(r"CHG-[0-9]{8}-[0-9]{3}", change_id):
        raise ValueError("Invalid change ID")
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Invalid version")
    directory = ROOT / "evidence" / change_id
    plan = (directory / "plan.md").read_bytes()
    digest = hashlib.sha256(plan).hexdigest()
    review = (directory / "review.md").read_text()
    if record["plan_hash"] != digest or f"## Plan Hash\n{digest}" not in review or "## Verdict\nAPPROVED" not in review:
        raise ValueError("Plan or review binding invalid")
    payload = f"{change_id}:{digest}:{version}".encode()
    signature = bytes.fromhex(record["signature_hex"])
    # Use temporary files because openssl pkeyutl requires two input streams.
    import tempfile
    with tempfile.TemporaryDirectory() as temp_dir:
        payload_file = Path(temp_dir) / "payload"
        sig_file = Path(temp_dir) / "signature"
        payload_file.write_bytes(payload)
        sig_file.write_bytes(signature)
        result = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", str(public_key), "-rawin", "-in", str(payload_file), "-sigfile", str(sig_file)], capture_output=True)
    if result.returncode:
        raise ValueError("Invalid Ed25519 approval signature")
    return change_id, version


def compose(version, *args):
    env = os.environ.copy()
    env["APP_VERSION"] = version
    env["COMPOSE_PROJECT_NAME"] = "change_desk_jtp_eval"
    subprocess.run(["docker", "compose", "-f", str(COMPOSE), *args], env=env, check=True, stdout=subprocess.DEVNULL)


def healthy(version):
    port = int(os.environ.get("APP_PORT", "58080"))
    for _ in range(20):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as response:
                body = json.load(response)
                if response.status == 200 and body == {"version": version, "healthy": True}:
                    return True
        except (OSError, urllib.error.URLError, ValueError):
            pass
        time.sleep(0.5)
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("approval", type=Path)
    parser.add_argument("--public-key", type=Path, required=True)
    args = parser.parse_args()
    record = json.loads(args.approval.read_text())
    change_id, target = check_record(record, args.public_key)
    STATE.mkdir(mode=0o700, exist_ok=True)
    with (STATE / "lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ledger = STATE / "ledger.json"
        applied = json.loads(ledger.read_text()) if ledger.exists() else {}
        if change_id in applied:
            raise ValueError("Replay rejected")
        current_file = STATE / "version"
        previous = current_file.read_text().strip() if current_file.exists() else "v1.0.0"
        if current_file.exists() and not healthy(previous):
            raise RuntimeError("Previous deployment is unhealthy")
        compose(target, "up", "-d", "--build", "--force-recreate")
        if not healthy(target):
            compose(previous, "up", "-d", "--build", "--force-recreate")
            if not healthy(previous):
                raise RuntimeError("Target unhealthy; rollback health verification FAILED")
            raise RuntimeError("Target unhealthy; previous version restored and verified")
        current_file.write_text(target + "\n")
        applied[change_id] = {"plan_hash": record["plan_hash"], "version": target}
        temp = ledger.with_suffix(".tmp")
        temp.write_text(json.dumps(applied, indent=2))
        os.replace(temp, ledger)
        print(f"Applied {change_id}: {target}; HTTP health verified")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"REFUSED: {error}", file=sys.stderr)
        sys.exit(1)
