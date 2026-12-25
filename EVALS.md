# Evaluation results

How ClaimProof scores on the gold set from the Starr claims pack, run by run. How to run an evaluation is in
[README §4](README.md#4-evaluations-and-the-eval-hook).

## Latest run: gold-20

The latest full run on `gold-20` (profile `default`: Gemini in asia-south1, rules in force). Each run writes its
summary to [`evals/reports/`](evals/reports/): this one is
[`20261224-144812-fbdf.md`](evals/reports/20261224-144812-fbdf.md).

| Metric | gold-20 |
|---|---|
| Decision accuracy | 95% (19 / 20) |
| Payable exact (±₹1) | 85% (17 / 20) |
| Payable mean error | ₹1,837 per claim |
| Field accuracy (5 fields, micro F1) | 100% |
| Fraud precision / recall | 100% / 100% |
| Citation accuracy | 75% |
| Cost per claim | ₹1.56 |
| Latency, median | 21.3 s |

**What the misses were, and the fix.** The three payable misses (CLM002, CLM007, CLM014) had one cause: the bill
says `Room: ICU @ Rs X/day` but prints the charge as plain "Room rent", and the room was capped at the *normal*
room limit instead of the ICU limit (clause 4.1). That cut the room and, through clause 4.2, nursing and doctor
fees too, and turned CLM007's approve into a partial. The room-rent rule now gives an ICU stay the ICU limit
whatever the line is called, and the reader also takes "ICU" from the room text. The other two citation misses
(CLM008, CLM016) cited clause 7.4 for a fraud flag; a flag sends the claim to an officer but changes no amount,
so it now stays on the flag and in the reasons and is not cited for the payable. Unit tests reproduce each of the
three claims from their bills (`tests/test_rules.py`). By the gold arithmetic this gives 100% decisions and
payables and 100% citations; the next evaluation run confirms it and its report is added here.

## Run history

| Run | Date | Rules | Decisions | Payable exact | Fields | Fraud P / R | Citations | Note |
|---|---|---|---|---|---|---|---|---|
| [20261224-144812-fbdf](evals/reports/20261224-144812-fbdf.md) | 24 Dec 2026 | in force | 95% | 85% | 100% | 100% / 100% | 75% | before the ICU fix |
| [20261225-030847-647f](evals/reports/20261225-030847-647f.md) | 25 Dec 2026 | in force | 95% | 85% | 100% | 100% / 100% | 75% | on GCP, with the AI agent; before the ICU fix |

## Pipeline vs AI agent (run 20261225-030847-647f, on GCP)

The same gold-20 claims, each also assessed by the LangGraph agent.

| Metric | Pipeline | AI agent |
|---|---|---|
| Decision accuracy | 95% | 75% |
| Payable exact (±₹1) | 85% | 75% |
| Field accuracy | 100% | 84% |
| Fraud recall | 100% | 50% |
| Citations | 75% | 30% |
| Cost per claim | ₹1.53 | ₹0.68 |

**The agent found the pipeline's three errors.** On CLM002, CLM007 and CLM014 the agent read the ICU room and
got the gold payable, where the pipeline applied the normal room limit. That is the point of the agent: the rules
decide, the agent challenges, and an officer resolves where they differ. The pipeline has since been fixed (above).

**Why the agent scored lower, and what changed (prompt `agent-v2`):**

| Cause | Claims | Change |
|---|---|---|
| Gemini sent two JSON objects on two lines; the parser failed ("Extra data") | CLM006, CLM008, CLM018 (and so the missed fraud flag on CLM008, and most field misses) | the parser takes the first complete JSON value |
| Right payable, but "partial" for a ~1% deduction | CLM004, CLM007 | the verify step derives approve / partial from payable ÷ billed and the plan's threshold, and sends a wrong decision back |
| ₹1 off after the proportionate deduction | CLM010, CLM015 | told to round each reduced line to whole rupees, half up, as the insurer does |
| Cited clauses it only checked (4.1 within limit, 2.1, 3.2) or left out 5.1 | most claims | told to cite only clauses that changed the amount; the verify step requires 5.1 when the bill has non-payable items |
| "Corrected" an impossible discharge date | CLM016 | told to copy dates exactly as printed; the fraud flag reports the problem |

Each change has a unit test in `backend/tests/test_agent_review.py`. The next run with the agent confirms the effect.
