# Changelog

## M7: day-care claims and the non-network co-pay — shipped 25 Dec 2026

**Why.** Starr Health approved two changes for its new policy year (change request M7). They apply to claims
admitted on or after **1 Jan 2027**; claims admitted before keep today's rules.

**What changed**

- **Rules by date.** New rule versions `smart@2.0.0`, `family@2.0.0` and `senior@2.0.0`
  (`backend/config/claim_packs/<plan>/2.0.0.yaml`), in force from 1 Jan 2027. The 1.0.0 versions are unchanged and
  still price every claim admitted before then. The admission date picks the version, so a claim admitted on
  31 Dec 2026 and discharged in January 2027 keeps the old rules.
- **Day-care claims (part 1).** A claim is `daycare` when the discharge summary says "day care" / "day-care" (in
  the admission type, diagnosis, procedure or notes) or the admission and discharge are on the same date;
  otherwise `inpatient`. Code decides, from the readings (`backend/app/pipeline/claim_type.py`). In 2.0.0 the
  room-rent cap (4.1) and proportionate deduction (4.2) carry `when: {claim_type: inpatient}`, so they do not apply
  to day-care claims. Non-payables (5.1), waiting periods (3.1, 3.2), the cataract sub-limit (4.3) and co-pay
  still do. New clause 1.4 holds the day-care wording.
- **Non-network co-pay (part 2).** 15% at a hospital outside Starr's network (new clause 6.2). It is applied after
  all other deductions, added to any age co-pay (Smart 10% at 61+, Senior 20%), and the total is capped at 30%.
  The co-pay rule takes `parts` with `max_total_percent`; each part cites its own clause. The brief's example
  (Senior, non-network, ₹50,000 after deductions) pays ₹35,000.
- **Where the network status comes from.** The sender's value first (the test hook always sends `network`; an
  upload may). Otherwise the hospital on the bill is matched against a network hospital list (Settings → Network
  hospitals). Otherwise it stays unknown: no non-network co-pay is applied, the stress test shows what it would
  change, and the officer sets it on the claim page (the claim is priced again without re-reading the pages).
  The Starr test system always sends `network` with each hidden claim, so it is used as sent. The dev claims pack has
  no network field; that changes nothing, because every pack claim is admitted in 2026 and priced by 1.0.0. The list
  starts empty (no provider list is published) and in production would be filled from Starr's provider list.
- **Workbench.** The claim page shows the claim type and why (e.g. "Day-care (discharge summary says “Day Care”)"),
  and the network status with its source. The first line of every decision reason is the claim type.
- **Test hook.** The result gains `"claim_type": "inpatient" | "daycare"`. Every other key is unchanged.
- **Reader.** The page reader also copies the printed admission type (prompt `read-v4`). The AI agent is told about
  claim types and the network co-pay (prompt `agent-v3`) and reads the policy wording in force on the admission date.
- **Clause quotes by version.** A ledger line quotes the wording of the rule version that priced it, so a 2026 claim
  never shows 2027 wording.
- **Test claims and future dates.** A date after the day a claim arrived is still flagged `impossible_dates` for
  real claims, but not for claims from the test hook or an evaluation run: they are admitted in a policy year
  that has not started yet.
- **Stored claims.** `claim_type` was `hospitalisation` on every claim; the migration renames it to `inpatient`.
  New column `claims.network_source`.
- **Tests and evals.** 26 unit tests in `backend/tests/test_m7.py`, including either side of the 1 Jan 2027 cut-off,
  and a new evaluation dataset `m7` (7 synthetic claims: day-care, non-network, both, and a cut-off control) built by
  `evals/datasets/m7/generate.py`. Before and after numbers: README §4.3 and EVALS.md.

**Where the change landed** (57 files; 28 of them code)

| Area | Files | Why it changed |
|---|---|---|
| The pricing change | `backend/config/claim_packs/{smart,family,senior}/2.0.0.yaml` | Configuration only: day-care is `when: {claim_type: inpatient}` on two rules; the network co-pay is two lines under `co_pay` |
| Rules engine (general, not M7-specific) | `rules/engine.py`, `rules/builtin.py`, `rules/packs.py` | `when:` on any rule; co-pay `parts` with a total ceiling; clause text from the version that priced the claim. The next change of this kind is YAML only |
| New fact: claim type | `pipeline/claim_type.py` (new), `pipeline/reconcile.py`, `documents/prompts.py`, `documents/schema.py` | Decided by code from the readings; the reader copies the printed admission type |
| New facts carried through | `core/facts.py`, `models/claim.py`, `db/migrate.py`, `pipeline/intake.py`, `pipeline/imports.py`, `pipeline/process.py`, `pipeline/stress.py` | Claim type and network status stored, priced, stress-tested and returned (a few lines each) |
| Network status workflow | `api/claims.py`, `api/rules.py`, `services/claims.py`, `core/access.py` | The officer sets an unknown network status; the network hospital list |
| Workbench | `pages/claim/PolicyBand.tsx`, `pages/claim/ClaimView.tsx`, `pages/queue/UploadDrawer.tsx`, `pages/settings/Settings.tsx`, `components/settings/NetworkHospitalsCard.tsx` | Claim type and network on the claim page; claim type no longer picked by hand on upload |
| Test hook and evals | `pipeline/process.py` (result), `evals/metrics.py`, `evals/runner.py` | `claim_type` in the result; claim type accuracy in reports |
| Knock-on fixes | `fraud/detectors.py`, `fraud/base.py`, `agent/prompts.py`, `agent/tools.py`, `assistant/grounding.py`, `tests/test_chat.py` | Future dates on test claims; the agent and assistant read the wording in force on the admission date |
| Deliverables | `tests/test_m7.py`, `evals/datasets/m7.json`, `evals/datasets/m7/` (14 PDFs and `generate.py`), this file, README, EVALS.md, ARCHITECTURE.md, `.gitignore`, `backend/Dockerfile` | Tests, the 7 new eval cases (tracked and shipped in the image), docs |

**Rollout without breaking queued claims.** Nothing already in the queue changes price: the rule version is chosen
by admission date when the claim is adjudicated, and every claim admitted before 2027 still gets 1.0.0. The new
versions are new files (no published version was edited); workers reload rules within 5 seconds. The database change
only adds a column and renames a value the code reads either way (`hospitalisation` is read as `inpatient`). A claim
read with the old prompt still gets its claim type from the dates and the other fields. The hook result only gains a
key. See ARCHITECTURE.md, "Rolling out a change request without breaking queued claims".

In order: (1) the new versions were added as new files with `effective_from: 2027-01-01`, no published version
edited; (2) unit tests either side of the cut-off and the `m7` eval cases proved the new rules; (3) the release went
out as one image (migrate job, then API and workers); old and new workers can run side by side because both price
every pre-2027 claim with 1.0.0 and the database change is additive; (4) gold-20 was run again to show 2026 claims
did not move. Released to Google Cloud as release 20261225-102633.
