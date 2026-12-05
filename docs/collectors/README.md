# Collector documentation (Phase 3.0)

Start with the matrix if you are deciding whether a platform belongs, and with
the architecture if you are reading the code.

| Document | What it answers |
| --- | --- |
| [PLATFORM_MATRIX.md](PLATFORM_MATRIX.md) | Which platforms are in, which are out, and what was observed to decide it |
| [ARCHITECTURE.md](ARCHITECTURE.md) | How a check flows from an investigation to a stored finding, and why the collector never fetches |
| [DETECTION_RELIABILITY.md](DETECTION_RELIABILITY.md) | What each response is allowed to mean, with the full decision table and the false-positive and false-negative analysis |
| [RESULT_SCHEMA.md](RESULT_SCHEMA.md) | The unified result shape, its mapping to the findings table, and the invariants |
| [SECURITY_PRIVACY.md](SECURITY_PRIVACY.md) | What is contacted and stored, the network controls, and the threat model |
| [TESTING.md](TESTING.md) | The three test layers, the coverage map, and how to re-verify a platform claim |
| [PHASE_3_1_PLAN.md](PHASE_3_1_PLAN.md) | The proposed next subphase, its risks and the decisions it needs |

The evidence behind every platform claim is in
`phase3-evidence/platform-probes.json`, produced by
`scripts/capture_platform_evidence.py`. Re-run the script and diff the output to
see whether a platform still behaves the way these documents say.
