# MilestoneProof — AI-Rubric Milestone Attestation (GenLayer)

**A standalone Python GenLayer Intelligent Contract.** MilestoneProof combines AI/validator semantic alignment checks with an independent wallet-authenticated review step. It records milestone outcomes and cryptographic submission digests, rather than paying escrow or pretending that an LLM verified the outside world.

## Purpose and novelty

MilestoneProof is distinct from CharterCycle (constitutional voting) and QuestForge (cooperative puzzle): its central state machine tracks three roles — a sponsor, an invited worker, and a designated reviewer — and uses an AI verdict as a **necessary but insufficient** step toward accepting a deliverable. The reviewer must also explicitly sign off. An AI result by itself can never mark a milestone accepted.

## State machine

```text
INVITED --- worker accepts ---> ACTIVE
       --- sponsor cancels ---> CANCELLED
       --- worker declines --> DECLINED
       --- deadline cleanup -> EXPIRED

ACTIVE/REVISION -- submit evidence --> AI classification:
   ALIGNED    -> REVIEW -- reviewer approves -> ACCEPTED
                       -- reviewer rejects -> REVISION or REJECTED
   INCOMPLETE -> REVISION (or REJECTED on last attempt)
   UNCERTAIN  -> REVISION (or REJECTED on last attempt)

ACTIVE/REVISION -- overdue -> EXPIRED
REVIEW          -- overdue -> EXPIRED (never automatic approval)
```

- **Fixed rubric:** Deliverable and rubric freeze at creation; no silent rewriting.
- **Three wallet roles:** Must have different addresses. Distinct wallets are not proof of independent legal identities.
- **Nondeterministic boundary:** `gl.nondet.exec_prompt` exists only inside `gl.vm.run_nondet_unsafe`; independent validator rechecks whitelisted label; malformed replies become `UNCERTAIN`.
- **AI cannot independently verify external delivery:** It only checks the narrative against stated acceptance criteria.
- **Human authorization:** Only designated reviewer may approve, and only after `ALIGNED`.
- **Bounded, replay-safe attempts:** Maximum 3 attempts; SHA-256 fingerprint rejects exact repeat; each submission is recorded by digest, verdict and timestamp.
- **Liveness:** Invitation expires after 48h; active work deadline is 14 days after acceptance; reviewer has 72h after each aligned submission. Permissionless terminal cleanup prevents permanently held active slots. No automatic reward or acceptance.
- **DoS limits:** 3 concurrent milestones per sponsor; 5 new milestones per sponsor per 7-day epoch. Quota recovers across weeks and terminal transitions.
- **No funds:** No payable, treasury, transfers, external calls, token, NFT or frontend.

## Public contract interface

Write actions:

```python
create_milestone(milestone_id: str, worker: str, reviewer: str,
                 deliverable: str, rubric: str)
accept_invitation(milestone_id: str)
cancel_invitation(milestone_id: str)
decline_invitation(milestone_id: str)
expire_invitation(milestone_id: str)
submit_evidence(milestone_id: str, narrative: str)
review_evidence(milestone_id: str, approve: bool, reason: str)
expire_unfinished(milestone_id: str)
```

Read-only actions: `get_milestone`, `get_submission`, `get_milestone_count`, `get_milestone_id`, `get_active_count`, `get_active_total`. JSON-serialized records have stable field names.

### Example narrative scenario (not a chain receipt)

1. Sponsor calls `create_milestone("parser_v1", worker, reviewer, deliverable, rubric)`.
2. Worker calls `accept_invitation("parser_v1")` and `submit_evidence("parser_v1", evidence)`.
3. AI/validators agree on `ALIGNED`; record becomes `REVIEW`, **not** `ACCEPTED`.
4. The assigned reviewer calls `review_evidence("parser_v1", True, "Independent review ...")`; the record becomes `ACCEPTED`. Unauthorized signoff and replayed submissions fail.

## Reproducibility and verification

- Contract: [`contracts/milestone_proof.py`](contracts/milestone_proof.py)
- Security/threat model: [`docs/SECURITY_MODEL.md`](docs/SECURITY_MODEL.md)
- Exact verification and limitations: [`docs/QA_STATUS.md`](docs/QA_STATUS.md)
- CI: [`.github/workflows/contract-quality.yml`](.github/workflows/contract-quality.yml) — does **not** deploy or spend funds.

```bash
# Python >=3.12
python -m pip install -r requirements.txt
PYTHONPATH=tests/local python -m pytest tests/local -v
python -m pytest tests/direct -v
genvm-lint check contracts/milestone_proof.py
python scripts/static_contract_audit.py contracts/milestone_proof.py
```

**Release status:** Offline logic tests passed; the official GenVM/Direct Mode and real Studionet test have **not** been executed in the current restricted environment. Do not claim `FINALIZED` or Portal-ready chain proof until independently verified. No repository push or chain transaction is included in this package.

## Official technical references

- https://docs.genlayer.com/developers/intelligent-contracts/first-contract
- https://docs.genlayer.com/developers/intelligent-contracts/features/non-determinism
- https://docs.genlayer.com/developers/intelligent-contracts/testing
- https://docs.genlayer.com/developers/intelligent-contracts/security-and-best-practices/prompt-injection
