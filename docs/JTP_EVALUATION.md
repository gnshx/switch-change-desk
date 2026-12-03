# Change Desk: JTP evaluation record (3 December 2026)

## Audit and root cause

The original Switch demo changes `sandbox/app.txt`. Its HMAC approval secret is readable by the same user as the verifier, and its `check.sh` validates a file rather than a running service. The existing 21 tests passed before this work; they remain a historical demo, not evidence of production isolation.

## Implementation

`container_demo/` runs a real Python HTTP service in an isolated Docker Compose project, bound to loopback. It runs as a nonroot user with a read-only filesystem, dropped capabilities, `no-new-privileges`, and a PID limit. `tools/container_gate.py` validates an Ed25519 approval over change ID, full plan hash and target version, binds the review to the plan, serializes access with a file lock, checks a replay ledger, deploys, checks the `/health` response and version, and restores the previous version if health fails. The private signing key is generated and kept outside the repository; only its public key is passed to the gate.

```mermaid
flowchart LR
  P[Plan + review] --> S[Operator Ed25519 signature]
  S --> G[Gate verifies signature, hash, replay]
  G --> D[Isolated Docker Compose app]
  D --> H[HTTP health + version check]
  H -->|Healthy| L[Commit replay ledger]
  H -->|Unhealthy| B[Restore prior version and verify health]
```

## Reproduce

Run `python3 tools/test_container_gate.py` for signature and tampering checks, `make test` for the original 21 checks, and `python3 tools/test_container_integration.py` for the isolated live HTTP deployment and rollback. The integration script uses loopback port 58081 and cleans up its Compose project. For a manual approval, generate an Ed25519 key with `openssl genpkey -algorithm ED25519 -out /path/outside/repo/private.pem`, derive the public key with `openssl pkey -in /path/outside/repo/private.pem -pubout -out /path/outside/repo/public.pem`, place a reviewed `plan.md` and `review.md` under `evidence/CHG-YYYYMMDD-NNN/`, then run `python3 tools/sign_container_approval.py CHG-YYYYMMDD-NNN v1.0.1 --private-key /path/outside/repo/private.pem`. Run the resulting approval through `python3 tools/container_gate.py evidence/CHG-YYYYMMDD-NNN/approval-container.json --public-key /path/outside/repo/public.pem` from an authorized gate account.

## Measured results and limits

The original 21/21 gate tests, new Ed25519/tampering unit test, and Docker integration test passed locally. The integration exercised an HTTP-healthy upgrade, replay rejection, and an intentionally unhealthy version (`v9.9.9`) whose rollback restored and verified the previous healthy version. This is a local evaluation, not a live Switch deployment. Docker socket access grants broad host authority. In a real deployment, the agent must not hold Docker access or choose the trusted public key; a separate privileged gate service must pin the public key and enforce caller identity. This host-level separation was not deployed or verified here. The legacy text-file path still exists for the original Switch demo.

**Verified resume bullet:** “Built and tested an isolated container change gate with Ed25519 approval checks, replay rejection, HTTP health validation and verified rollback.”
