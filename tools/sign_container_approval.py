#!/usr/bin/env python3
"""Interactive operator-side Ed25519 signing; keep private key outside the repository."""
import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("change_id")
    parser.add_argument("version")
    parser.add_argument("--private-key", type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"CHG-[0-9]{8}-[0-9]{3}", args.change_id) or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", args.version):
        parser.error("Invalid change ID or version")
    evidence = ROOT / "evidence" / args.change_id
    digest = hashlib.sha256((evidence / "plan.md").read_bytes()).hexdigest()
    review = (evidence / "review.md").read_text()
    if f"## Plan Hash\n{digest}" not in review or "## Verdict\nAPPROVED" not in review:
        raise SystemExit("Review must approve and bind the current plan")
    print((evidence / "plan.md").read_text())
    print(review)
    if input(f"Sign {args.change_id} for {args.version}? Type APPROVE: ") != "APPROVE":
        raise SystemExit("Approval cancelled")
    with tempfile.TemporaryDirectory() as temp_dir:
        payload = Path(temp_dir) / "payload"
        signature = Path(temp_dir) / "signature"
        payload.write_bytes(f"{args.change_id}:{digest}:{args.version}".encode())
        subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", str(args.private_key), "-rawin", "-in", str(payload), "-out", str(signature)], check=True)
        sig_hex = signature.read_bytes().hex()
    approval = {"change_id": args.change_id, "plan_hash": digest, "target_version": args.version, "signature_hex": sig_hex}
    (evidence / "approval-container.json").write_text(json.dumps(approval, indent=2) + "\n")
    print(evidence / "approval-container.json")


if __name__ == "__main__":
    main()
