import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import container_gate as gate


class ContainerGateTest(unittest.TestCase):
    def test_signature_tampering_and_replay(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            change_id = "CHG-20261203-001"
            evidence = root / "evidence" / change_id
            evidence.mkdir(parents=True)
            plan = b"Deploy isolated test app v1.0.1\n"
            digest = hashlib.sha256(plan).hexdigest()
            (evidence / "plan.md").write_bytes(plan)
            (evidence / "review.md").write_text(f"## Verdict\nAPPROVED\n## Plan Hash\n{digest}\n")
            key = root / "private.pem"
            public = root / "public.pem"
            subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(key)], check=True, capture_output=True)
            subprocess.run(["openssl", "pkey", "-in", str(key), "-pubout", "-out", str(public)], check=True, capture_output=True)
            payload = root / "payload"
            sig = root / "sig"
            payload.write_bytes(f"{change_id}:{digest}:v1.0.1".encode())
            subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", str(key), "-rawin", "-in", str(payload), "-out", str(sig)], check=True, capture_output=True)
            record = {"change_id": change_id, "plan_hash": digest, "target_version": "v1.0.1", "signature_hex": sig.read_bytes().hex()}
            with patch.object(gate, "ROOT", root):
                self.assertEqual(gate.check_record(record, public), (change_id, "v1.0.1"))
                for field, changed in (("target_version", "v1.0.2"), ("plan_hash", "0" * 64), ("signature_hex", "00" * 64)):
                    bad = dict(record, **{field: changed})
                    with self.assertRaises(ValueError):
                        gate.check_record(bad, public)
                (evidence / "plan.md").write_text("tampered")
                with self.assertRaises(ValueError):
                    gate.check_record(record, public)


if __name__ == "__main__":
    unittest.main()
