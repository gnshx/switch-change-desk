"""Run only against the local, isolated change_desk_jtp_eval Compose project."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import container_gate as gate


def signed(root, key, change_id, version):
    evidence = root / "evidence" / change_id
    evidence.mkdir(parents=True)
    plan = f"Deploy {version} to isolated Compose demo\n".encode()
    digest = hashlib.sha256(plan).hexdigest()
    (evidence / "plan.md").write_bytes(plan)
    (evidence / "review.md").write_text(f"## Verdict\nAPPROVED\n## Plan Hash\n{digest}\n")
    payload = root / "payload"
    signature = root / "signature"
    payload.write_bytes(f"{change_id}:{digest}:{version}".encode())
    subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", str(key), "-rawin", "-in", str(payload), "-out", str(signature)], check=True)
    approval = evidence / "approval-container.json"
    approval.write_text(json.dumps({"change_id": change_id, "plan_hash": digest, "target_version": version, "signature_hex": signature.read_bytes().hex()}))
    return approval


def run(approval, public):
    with patch.object(sys, "argv", ["container_gate.py", str(approval), "--public-key", str(public)]):
        gate.main()


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    key = root / "private.pem"
    public = root / "public.pem"
    subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(key)], check=True)
    subprocess.run(["openssl", "pkey", "-in", str(key), "-pubout", "-out", str(public)], check=True)
    os.environ["APP_PORT"] = "58081"
    try:
        gate.compose("v1.0.0", "up", "-d", "--build")
        assert gate.healthy("v1.0.0")
        with patch.object(gate, "ROOT", root), patch.object(gate, "STATE", root / "state"):
            good = signed(root, key, "CHG-20261203-001", "v1.0.1")
            run(good, public)
            assert gate.healthy("v1.0.1")
            try:
                run(good, public)
                raise AssertionError("Replay accepted")
            except ValueError as error:
                assert "Replay" in str(error)
            bad = signed(root, key, "CHG-20261203-002", "v9.9.9")
            try:
                run(bad, public)
                raise AssertionError("Unhealthy change accepted")
            except RuntimeError as error:
                assert "restored and verified" in str(error)
            assert gate.healthy("v1.0.1")
        print("PASS: HTTP deployment, replay rejection, unhealthy rollback, verified restored health")
    finally:
        gate.compose("v1.0.0", "down")
