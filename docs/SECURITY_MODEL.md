# MilestoneProof — Threat Model and Invariants

## Adversary model

Anyone can call public entrypoints or submit arbitrary bounded text. Address casing may vary; distinct addresses can be controlled by one party. Both project requirements and evidence may contain prompt injections, forged citations or claimed external events. The AI/validator pair may make incorrect semantic judgments or disagree. Timestamps can be near boundary values. Storage is publicly readable; do not submit private/confidential deliverables.

## Consensus boundary

- The **only** AI-dependent step is `submit_evidence()`; it returns one of `ALIGNED`, `INCOMPLETE`, `UNCERTAIN`.
- Validator callback runs the same `_judge` input and accepts only exact approved label equality. Malformed output maps to `UNCERTAIN` and does not approve.
- The model's instruction cannot amend authorization, role separation, deadlines, accepted status, attempt counts, state transitions or storage mutation logic.
- This design assumes GenLayer's atomic rollback on consensus rejection; official Direct Mode and live SDK validation remain release gates.

## Safety invariants

1. Each created milestone has exactly 3 distinct wallet addresses: sponsor, worker, reviewer.
2. `ACCEPTED` requires prior `ALIGNED` from the consensus step, and an independent authenticated reviewer write (`review_evidence(..., True, ...)`) before deadline.
3. Neither `UNCERTAIN` nor `INCOMPLETE` causes acceptance, even if reviewer tries to approve.
4. At most 3 evidence submissions can be recorded; identical normalized narrative SHA-256 cannot be resubmitted for the same milestone. Data stored is hashed, but transaction calldata/AI inputs may still be publicly accessible.
5. All terminal transitions release the sponsor slot exactly once; a terminal milestone cannot transition again.
6. `INVITED` cannot be accepted after invitation deadline. `ACTIVE`/`REVISION` cannot submit after work deadline. `REVIEW` cannot approve after review deadline. Deadline comparisons are `<` for allowed actions and `>=` for expiry.
7. Permissionless `expire_unfinished` yields `EXPIRED`, **not** `ACCEPTED`. A reviewer who disappears cannot grant default approval.
8. Creator rate limits are per 7-day epoch, so old history cannot permanently exhaust the ability to create new milestones. Global ID index has a practical `u32` maximum rather than an unbounded impossible promise.
9. No transfer or escrow flows; no custody or onchain rewards.

## Known residual risks

- **Evidence truth:** Only narrative alignment is judged. Fake links or fabricated submissions can look aligned. Human reviewer must inspect actual artifacts; the contract cannot force honest review.
- **Independent wallets ≠ independent humans:** Sponsor can choose reviewer wallet and potentially control all three addresses. A third-party identity/role-attestation layer would be required for adversarial procurement.
- **AI disagreement/variable execution:** A mismatch can yield undetermined consensus or revert. This must be exercised on real validators before release.
- **Input variability and privacy:** All inputs are public transaction data. Digest-only persistent storage is not confidential. Hidden Unicode variants or adversarial wording may shift model decisions despite sanitization.
- **No distributed payout arbitration:** Outcomes document attestation, not legal settlement or automatic payment.
- **No formal proof or independent audit:** Offline state tests are not equivalent to full GenVM, EVM fee admission, network consensus or live chain verification.
- **Global milestone ID reservation:** IDs are globally unique. Names can be reserved first by outsiders; choose unpredictable/random slugs. This design deliberately keeps a simple single-key read interface.

## Test mapping

| Threat | Coverage |
|---|---|
| Unauthorized actor/duplicate roles | `test_address_normalization_roles_and_input_spoofing`, `test_invite_cancel_decline_and_unauthorized` |
| AI prompt/malformed label or validator mismatch | `test_invalid_ai_shape_is_uncertain_not_approval`, `test_failed_validator_comparison_cannot_persist` |
| Replay/attempts | `test_duplicate_evidence_after_reviewer_rejection`, `test_third_attempt_reviewer_rejection_closes_exactly_once` |
| Time-boundary/neutral expiry | `test_review_at_deadline_cannot_approve`, `test_invitation_time_boundary_exactly_closed` |
| Slot release/weekly rate | `test_random_authorized_transitions_never_double_release`, `test_rate_limits_active_slots_reusable_and_weekly_capacity` |
| Official SDK validation | `tests/direct/` — **pending in this offline environment** |
