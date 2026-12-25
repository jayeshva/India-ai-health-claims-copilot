# ClaimProof: end-to-end architecture

Dec 22, 2026 · @Jayesh · updated Dec 25, 2026 to match what is built

ClaimProof reads a claim file, works out the payable amount and gives the officer a proof for every rupee. AI reads and suggests; plain code calculates and checks; a person decides.

Four principles shape every part:

1. **Every rupee is accounted for.** Billed amount = payable amount + deductions, and each deduction names a policy clause.
2. **Doubt is measured in rupees.** An uncertain field needs attention only if it could change the payment or decision.
3. **We correct our own reading, never the document.** A bill that is wrong on paper is flagged, not fixed.
4. **New requirements are added, not rewritten.** Claim types, rules, documents, fraud checks and connectors plug into a fixed core.

Policy limits and the worked ledger below come from the claims pack. Examples marked illustrative do not.

## What the claims pack shows

The pack has 60 claims with 286 page images: bills, discharge summaries, prescriptions, ID cards and lab reports. The three policies share the same clause numbers and differ only in their limits.

| Rule | Clause | Smart Health | Family Floater | Senior Care |
| --- | --- | --- | --- | --- |
| Normal room, per day | 4.1 | 1% of sum insured | ₹6,000 | ₹5,000 |
| ICU, per day | 4.1 | 2% of sum insured | ₹12,000 | ₹10,000 |
| Cataract limit, per eye | 4.3 | ₹40,000 | ₹35,000 | ₹30,000 |
| Co-pay | 6.1 | 10% from age 61 | None | 20% on every claim |
| Initial waiting period | 3.1 | 30 days, except accidents | Same | Same |
| Cataract, hernia, knee replacement, hysterectomy, kidney stones | 3.2 | After 24 months | Same | Same |

### What the gold set teaches

| Finding | Evidence | Design effect |
| --- | --- | --- |
| Small non-payable deductions still count as `approve` | Approved with up to 1.5% deducted; `partial` at 9.1% | The cut-off is a setting; its exact value is unknown |
| `query` still carries a payable amount | CLM008 and CLM016 | Always calculate, even when a claim is flagged |
| Total billed is the sum of the lines | CLM008: lines add to ₹57,250, the gold value | Report the line sum; keep the printed total as evidence |
| Gold can hold a corrected date | CLM016 prints discharge as 14 Oct, before admission; gold says 17 Oct | Report admission date plus room days, and flag the claim |
| Amounts are whole rupees | CLM003: 83,766.67 becomes 83,767 | Round once, at the end |

The 20 gold claims contain no `reject`, no waiting-period case, no duplicate bill and no name or age mismatch. Those need hand-made tests.

## System overview

The backend is one codebase with separate workers, so slow model or SOAP calls never block the officer.

*All claim data and AI processing stay inside India*

```mermaid
flowchart LR
  officer["Officer workbench<br/>React"] --> api
  tests["Automated tests<br/>eval hook"] --> api
  subgraph india["Google Cloud, asia-south1 (India)"]
    api["API service<br/>FastAPI on Cloud Run"] --> queue[("Job queue<br/>Postgres jobs table")]
    queue --> read["1. Read<br/>pages, fixed forms, boxes"]
    queue --> check["2. Check<br/>arithmetic, fraud"]
    queue --> adj["3. Adjudicate<br/>rules, ledger, stress test"]
    queue --> sync["4. Sync<br/>SOAP, outbox, retries"]
    queue -.-> agent["5. Agent review (optional)<br/>LangGraph"]
    check <--> db[("Cloud SQL Postgres + pgvector<br/>Cloud Storage")]
    adj <--> db
  end
  read <--> model["Gemini on Vertex AI, asia-south1<br/>Bedrock India fallback"]
  agent <--> model
  sync <--> core["Starr core<br/>SOAP"]
  style adj stroke-width:3px
```

Only the adjudication step (highlighted) can set a payable amount.

| Layer | Technology | Why |
| --- | --- | --- |
| Workbench | React, TypeScript, Tailwind | Document viewer with source highlights |
| Live progress | Polling (2.5 s while a claim is processing) | Simple, works behind any load balancer |
| API | FastAPI, Pydantic, SQLAlchemy | Typed contracts shared by all modules |
| Jobs | Postgres jobs table; workers as a Cloud Run job started on demand | Retries without another service; nothing billed when idle |
| Data | PostgreSQL (with pgvector), Cloud Storage or local disk | Records and policy vectors in one database, files in object storage |
| Reading | Gemini vision on Vertex AI, India region | Layout, handwriting and Hindi; a box for every value |
| Agent | LangGraph, through the same AI gateway | Bounded, tool-using second opinion with checks |
| Money | Python `Decimal` | No floating-point rounding errors |

## Claim journey

Each step saves its result with an input hash and version, so a retry or rule change reruns only what is affected.

1. **Receive.** Validate files, store the originals untouched, record a SHA-256 hash and return a status URL.
2. **Prepare.** Split into pages at 200–300 DPI, then fix rotation and contrast on a copy.
3. **Classify.** Label each page as bill, discharge, prescription, ID or other.
4. **Read.** The vision model fills a fixed form for that page type, copying values exactly as printed, with a box for each value. Code validates the form. (A second, OCR reader is designed for in the gateway but not built: the arithmetic checks, cross-page reconcile, the stress test and the optional agent cover reading errors today.)
5. **Reconcile.** Match values, attach page positions and check the bill arithmetic.
6. **Fetch policy.** `GetPolicy` supplies plan, member, date of birth, sum insured and first start date.
7. **Check fraud.** Compare dates, totals, names and earlier claims.
8. **Adjudicate.** Run the claim pack’s rules in order and write the ledger.
9. **Stress test.** Recalculate with each plausible alternative reading.
10. **Agent review (optional).** A LangGraph agent assesses the claim on its own; the differences are shown to the officer.
11. **Decide and sync.** The officer acts, then the core is updated and reconciled.

*No payment reaches the core without an officer decision*

```mermaid
flowchart TD
  a["Claim assessed"] --> b{"Proof holds?<br/>ledger balances, no open doubt"}
  b -- yes --> c["Officer decides"]
  b -- no --> q["Ask one question"] --> a
  c --> v["Save new decision version"]
  c -- reject --> r["Committee review"] --> v
  v --> s["Submit to Starr, reconcile"]
```

The proof holds when the ledger balances, every clause quote is verified and no open doubt could change the result. A rejection goes to the claims review committee.

### When readings disagree (across pages, or with the arithmetic)

| Situation | Action |
| --- | --- |
| Exactly one observed reading makes the sums work | Use it and log the correction |
| Sums fail and a line may be missing | Zoom in, reread and search for skipped rows, tax or discounts |
| Both readings are clear and the sums still fail | Report the line sum, keep the printed total as evidence and raise `total_mismatch` |
| Still unreadable, or several answers fit | Return `query` for that field |

The system never invents a value to make a bill balance.

## AI gateway: switchable models

No module calls a model directly. It asks the gateway for a task, and a config profile decides which provider and model does the work.

*Every AI call passes through one gateway, so models can be swapped*

```mermaid
flowchart LR
  read["Document reading"] --> gw
  label["Item labelling"] --> gw
  chat["Officer chat"] --> gw
  agent["AI agent review"] --> gw
  comp["Policy compiler,<br/>vector store embeddings"] --> gw
  subgraph gw["AI gateway"]
    direction TB
    r1["Route: active profile"] --> r2["Guard: India or local only"] --> r3["Run: validate, retry, fall back"] --> r4["Record: prompt version, cost, time"]
  end
  gw --> ad["Adapters: Vertex Gemini, Bedrock, Anthropic,<br/>OpenAI-compatible (Sarvam, vLLM, Ollama)"]
```

### One profile controls everything

Profiles are versioned YAML in `backend/config/ai_profiles/` (default, bedrock-india, sarvam, openai-compatible, local). An administrator picks the active one and can override a task's model in Settings.

```yaml
profile: default
allowed_regions: [india]
retries: 2

providers:
  vertex_gemini: { adapter: gemini, vertex: true, location: asia-south1, model: gemini-3.5-flash, region: india }
  bedrock_india: { adapter: bedrock, aws_region: ap-south-1, model: in.anthropic.claude-sonnet-4-5…, region: india }

tasks:
  read_page:    { provider: vertex_gemini, fallback: [bedrock_india] }
  label_item:   { provider: vertex_gemini, fallback: [bedrock_india] }
  officer_chat: { provider: vertex_gemini, fallback: [bedrock_india] }
  agent_review: { provider: vertex_gemini, fallback: [bedrock_india] }

embeddings: { provider: vertex_gemini, model: text-multilingual-embedding-002, dims: 768 }
```

To swap a model, change its provider or model name. No code changes. The `local` profile runs everything on Ollama for a fully on-premises install.

### Shared contracts

- Every adapter takes a `ModelRequest` (task, system prompt, prompt, images) and returns a `ModelResponse` (text, provider, model, tokens, cost in ₹).
- The caller passes a validator. Output that fails it is retried once with the same provider, then sent to the fallback. JSON is parsed leniently (fences, prose around it, two objects in one reply).
- Prompts live with the code that uses them, one `prompts.py` per package, each with a prompt version that is recorded on every call.

### Switching safely

1. Pick another profile, or override one task's model, in Settings.
2. Run the gold set under it (Evaluations lets you choose the profile) and compare accuracy, cost and speed.
3. Keep it or switch back. Every call records the profile, provider, model and prompt version.

### Adding a new provider

1. Write one adapter that implements `run` (and `embed` for the vector store).
2. Register its name and declare its region.
3. Add it to a profile and compare it in the evals.

Any service with an OpenAI-compatible API, including many self-hosted models, can use the existing `openai_compatible` adapter.

### Residency guard

The gateway refuses any provider whose region is not `india` or `local`, including fallbacks. A declared region is only a label, so an administrator must confirm the endpoint before approving it. For Gemini, Google states that [regional processing outside the US and EU needs Single Zone Provisioned Throughput](https://docs.cloud.google.com/gemini/platform/resources/data-residency?hl=en).

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/ai/profiles` | List profiles and the active one |
| POST | `/api/ai/profiles/activate` | Switch the active profile |
| PUT | `/api/ai/profiles/{name}/overrides` | Change one task's model |
| GET, PUT, DELETE | `/api/ai/connections/{name}` | Provider credentials (encrypted) |
| GET | `/api/ai/usage` | Calls, tokens and cost by task and model |

## Adjudication

The LLM drafts rules once per policy and labels unclear items; it never outputs a payable amount.

| Done by the model | Done by code, never the model |
| --- | --- |
| Reading each page into a fixed form, exactly as printed | Choosing which reading wins (reconcile) |
| Labelling a bill line the dictionary cannot place, from a fixed list | Every amount: waiting periods, limits, deductions, co-pay, the payable |
| Drafting rules from a policy PDF (a person publishes them) | The decision and its threshold |
| Officer chat answers and decision messages (read-only) | Fraud flags, date and arithmetic checks |
| The optional agent's second opinion (shown, never applied) | What is sent to the core, and when |

The reason is the officer's question: *can I trust this number?* Each amount is a ledger line with its rule, its clause and the page box it came from; the ledger always balances; the stress test shows any reading that could change it; the same claim gives the same number tomorrow; and every action is in the audit trail.

### Policy compiler

Rules come from a separate pipeline that turns each policy into approved, versioned rule sets. The Policy compiler pipeline section covers it in full.

During a claim, the LLM only answers questions such as “is this item a consumable?”, choosing from a fixed list. Rules are looked up by plan and date, never by similarity: retrieval never changes an amount. The policy text itself is in a pgvector store (see "The policy vector store" under Implementation details), which the officer assistant and the AI agent search, so long policy documents never have to fit in a prompt.

### Claim pack

```yaml
plan: smart
claim_type: hospitalisation
version: 1.0.0
required_documents: [bill, discharge, id]
rules:   # runs in this order
  - { use: waiting_period, days: 30, except: accident, clause: "3.1" }
  - { use: waiting_period, months: 24, clause: "3.2",
      conditions: [cataract, inguinal hernia, knee replacement, hysterectomy, kidney stones] }
  - { use: non_payables, clause: "5.1",
      items: [admission kit, toiletries, attendant charges, documentation charges,
              gloves, diet charges for attendant, telephone charges, cosmetic charges] }
  - { use: room_rent_cap, normal_percent_of_si: 1, icu_percent_of_si: 2, clause: "4.1" }
  - { use: proportional_deduction, clause: "4.2",
      applies_to: [nursing, doctor_visit, surgeon, anaesthetist, ot] }
  - { use: sub_limit, condition: cataract, amount: 40000, per: eye, clause: "4.3" }
  - { use: co_pay, percent: 10, when: { age_at_admission: { gte: 61 } }, clause: "6.1" }
  - { use: sum_insured_limit, clause: "1.3" }
decision:
  round_to: 1
  query_on_fraud_flag: true
  approve_if_deducted_below_percent: 5   # assumption: gold shows only 1.5% to 9.1%
```

The policies fix the order that matters: the cataract limit applies after other deductions, and co-pay applies after all deductions and sub-limits. The other two plans use the same rules with their own limits.

### Rupee ledger

Real example, CLM003 on Smart Health: sum insured ₹10,00,000, so the room limit is ₹10,000 a day. The patient’s room cost ₹18,000 a day for 6 days.

| Item | Billed (₹) | Allowed (₹) | Reason | Clause |
| --- | --- | --- | --- | --- |
| Room rent | 108,000 | 60,000.00 | ₹10,000 × 6 days | 4.1 |
| Nursing charges | 4,800 | 2,666.67 | Proportion 10,000 ÷ 18,000 | 4.2 |
| Doctor visit charges | 7,200 | 4,000.00 | Proportion 10,000 ÷ 18,000 | 4.2 |
| Pharmacy | 11,100 | 11,100.00 | Not reduced | 4.2 |
| Diagnostics | 4,800 | 4,800.00 | Not reduced | 4.2 |
| Consumables | 1,200 | 1,200.00 | Not reduced | 4.2 |
| Admission kit, cosmetic, attendant | 2,200 | 0.00 | Non-payable | 5.1 |
| **Total** | **139,300** | **83,766.67** | Rounded to 83,767 |  |

The result matches the gold amount of ₹83,767. Payable 83,767 + deductions 55,533 = billed 139,300, with the ₹0.33 rounding recorded as its own ledger entry. If this check fails, the claim cannot be approved.

### Decision stress test

The engine reruns with every plausible alternative for each doubtful field. If the result never changes, the doubt is harmless. If it does, the officer gets the question with the largest rupee effect first, such as “Is line 14 gloves or medicine? It changes the payment by ₹1,800.”

### AI agent review: the challenger

Rules are reproducible but only as good as what they foresee. An optional LangGraph agent assesses the same claim independently and the two answers are compared; the officer resolves any difference. The pipeline's result is never replaced, and the eval hook always returns the pipeline's result.

```mermaid
flowchart LR
  S((start)) --> P["prepare<br/>claim, pages, threshold"] --> A["agent<br/>one model call"]
  A -- tool call --> T["tools<br/>policy, vector search, clause,<br/>prior claims, calc"] --> A
  A -- final answer --> V{"verify<br/>checks by code"}
  V -- a check fails --> A
  V -- passes --> F["finalise<br/>store, compare with pipeline"] --> E((end))
```

- **Graph:** prepare → agent ⇄ tools → verify (back to the agent when a check fails) → finalise. At most 8 model calls.
- **Tools, read-only:** the Starr policy record, the policy vector store (wording in force on the admission date), one clause in full, earlier claims with the same bill or patient, and safe arithmetic.
- **Verify, by code:** payable within the bill and the sum insured, dates, a flag means query, reject pays nothing, approve or partial follows payable ÷ billed and the plan's threshold, clause 5.1 cited when the bill has non-payable items.
- **Compare:** decision, payable and its difference, fields, fraud flags and clauses (both, pipeline only, agent only).
- **Evidence it earns its place:** in the first run on Google Cloud the agent got three payables right that the rules got wrong (ICU rooms billed as "Room rent"), which led to a rule fix. See EVALS.md.

## Policy compiler pipeline

The compiler is a separate background pipeline that produces versioned rule sets. It never touches live claims and never writes engine code: it generates rule data that the fixed engine runs.

*A rule goes live only after a person sees its impact*

```mermaid
flowchart LR
  pdf["Policy PDF"] --> split["Split into clauses"] --> draft["LLM drafts rules"]
  cr["Change request"] --> draft
  draft --> verify["Code verifies"]
  verify -- check fails --> draft
  verify --> replay["Test and replay"] --> approve["Person approves"] --> pub["Publish version"] --> eng["Rules engine"] --> pin["Pinned to decision"]
```

1. **Ingest.** Store the policy PDF with its hash and split it into numbered clauses with page positions.
2. **Draft.** The LLM fills the fixed rule types. For an update, it drafts only the changed rules.
3. **Verify.** Code checks quotes, numbers, clause coverage and conflicts. A clause from a change request is cited to that document.
4. **Test and replay.** Run the gold claims, then list every claim whose payment or decision would change.
5. **Approve.** A named person reviews the rule differences and the replay report.
6. **Publish.** Save a new read-only version with its effective date. The engine loads it without a redeployment.

### Version states

| State | Meaning | Can price a live claim? |
| --- | --- | --- |
| Draft | Being written or corrected | No |
| Verified | Passed the code checks and tests | No |
| Approved | Signed off, waiting for its effective date | No |
| Active | In force | Yes |
| Retired | Replaced by a newer version | Only claims from its effective period |

### What a version records

```yaml
rule_set: smart/hospitalisation
version: 1.1.0
replaces: 1.0.0
status: active
effective_from: 2026-12-23
applies_by: admission_date
engine_version: ">=1.0"
source_hash: sha256:...
content_hash: sha256:...
approved_by: officer_03
changelog: "Co-pay raised from 10% to 20% (COPAY-01)"
```

| Number | Changes when | Example |
| --- | --- | --- |
| Major (2.0.0) | A rule needs a new engine function | A calculation the engine cannot do yet |
| Minor (1.1.0) | A rule is added, removed or changed | Co-pay 10% to 20% |
| Patch (1.0.1) | No payment can change | A corrected page number |

### Rules for safe versioning

- **Never edit a published version.** Every change is a new version.
- **Choose by date.** The engine picks the version in force on the claim’s `applies_by` date, not simply the newest.
- **Pin every decision.** It stores the rule-set, engine and model versions, so the result can be reproduced.
- **Decided claims stay as decided.** Open claims are recalculated only if the new version applies to them.
- **Roll back forward.** Publish the earlier rules again as a new version, so history stays complete.
- **One source at run time.** Rules are reviewed as YAML in Git; publishing copies them to PostgreSQL, and the engine reads only from there.

### Compiler APIs

| Method | Endpoint | Purpose |
| --- | --- | --- |
| POST | `/api/policies/compile` | Start a compile job from a PDF or change request |
| GET | `/api/policies/runs/{run_id}` | A compile run: its steps, draft and replay |
| GET | `/api/rules/packs`, `/api/rules/diff` | List versions and states; compare two versions |
| POST | `/api/rules/replay` | Show the impact on past claims |
| POST | `/api/policies/runs/{run_id}/publish` | Approve and publish the draft from its effective date |
| POST | `/api/policies/runs/{run_id}/discard` | Throw the draft away |

## Fraud signals

A flag needs evidence the officer can see, and it means “needs review”, not “fraud proven”.

| Flag | Check | False-alarm guard |
| --- | --- | --- |
| `duplicate_bill` | File hash, image fingerprint, then bill number, hospital, dates and amounts | Ignore the same `claim_id`; similar images must also match on content |
| `impossible_dates` | Discharge before admission, future dates, bills outside the stay | Allow pre- and post-hospital bills; test day/month order |
| `total_mismatch` | Quantity × rate, line sums, tax, discount and total | Reread first; allow small rounding |
| `name_age_mismatch` | Bill, discharge, ID and `GetPolicy` | Allow initials and a one-year age difference |

Visual hints, such as a digit in a different font, appear only in the workbench. The eval API returns just these four flags.

## Officer workbench

The officer reviews one screen: queue, document and proof.

| Panel | What it shows |
| --- | --- |
| Queue | Status, time waiting, fraud flags, rupees at stake |
| Document | Original page, with the selected field highlighted |
| Proof | Fields, ledger, policy clause, flags and the open question |

- Clicking any amount shows its page, clause and calculation.
- Approve and override both need a named officer; an override also needs a reason.
- An override creates a new decision version and never erases the old one.
- Metrics show turnaround, officer minutes per claim and override rate.
- An **AI agent review** card shows the agent's answer beside the pipeline's, what differs, its reasoning and tool steps.
- An **assistant** answers questions about this claim only, citing pages and clauses, and drafts decision messages.

## Dashboards and process tracking

Three views answer three questions: how is the operation doing, where is this claim, and why this amount? All three read from saved step, ledger and audit records, so no figure is typed in or estimated by an LLM.

### Operations dashboard

| Metric | How it is calculated | Source |
| --- | --- | --- |
| Claims by status | Count of queued, processing, ready, failed and decided | `claims` |
| Turnaround | Claim received to officer decision; median and slowest 10% | `claims`, `decisions` |
| Officer minutes per claim | Active review time from opening to decision | `audit_events` |
| Stable share | Claims whose result survives the stress test ÷ claims assessed | `decisions` |
| Override rate | Officer changes ÷ claims decided, grouped by reason | `decisions` |
| Fraud flags | Count by type, and the share officers confirmed | `claims` (fraud), `decisions` |
| Deductions by reason | Rupees deducted under each rule | `claims` (adjudication ledger) |
| Cost per claim | AI cost in ₹ ÷ claims processed | `step_runs` |
| Core sync | Decisions unsent, mismatched or retrying | `core_outbox` |

Filters: date, plan, claim type, officer and rule version. Clicking a number opens the claims behind it.

### Process tracker

Each claim shows every step live, with failed steps open for a retry. Example with illustrative values:

| Step | Status | Time | Detail |
| --- | --- | --- | --- |
| Receive | Done | 1.2 s | 3 files, 18 pages |
| Split pages | Done | 6 s | 18 pages |
| Read pages | Done | 38 s | 7 bill, 4 discharge, 5 prescription, 2 ID |
| Reconcile | Done | 4 s | 1 doubt open |
| Fetch policy | Done, 1 retry | 9 s | `SYSTEM_BUSY`, then succeeded |
| Check fraud | Done | 0.8 s | No flags |
| Adjudicate | Done | 0.05 s | Rule version 1.0.0 |
| Stress test | Needs officer | 0.2 s | Line 14 changes the payment by ₹1,800 |
| AI agent review | Done | 12 s | Agrees with the pipeline |

### Claim analysis

This is the full explanation of one claim, on the claim's Summary tab (a PDF export is not built yet):

1. **Summary:** recommendation, payable amount and any open question.
2. **Money path:** billed amount, each deduction, then payable amount.
3. **Evidence:** every field with its source page and box.
4. **Rules:** each rule checked, whether it applied, and its clause.
5. **Fraud:** checks passed, flags raised and their proof.
6. **History:** every automated and human action.

### Dashboard APIs

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/metrics`, `/api/observability`, `/api/costs` | Operations figures, step timings and cost, with filters |
| GET | `/api/claims/{pk}/progress`, `/api/claims/{pk}/logs` | Step status, time, attempts, cost and the detailed log |
| GET | `/api/claims/{pk}/summary` | Full claim analysis |
| POST | `/api/claims/{pk}/retry` | Rerun failed steps |

## SOAP core adapter

The adapter saves each decision before sending it, so a crash or timeout cannot lose it or submit it twice. The [sandbox page](https://d1zpa9eaxy19y4.cloudfront.net) sets the limits: 25 calls or 5 minutes per session, and 2 to 6 seconds per reply.

1. The officer’s decision and an outbox record are saved in one database transaction.
2. The sync worker sends `SubmitClaimDecision` with the saved `RequestId`.
3. It stores the reference number, then compares `GetClaimStatus` with the local decision.
4. A scheduled job rechecks anything unsent or mismatched.

| Situation | Response |
| --- | --- |
| About 22 calls or 4.5 minutes used | Log in again before the limit |
| `SESSION_EXPIRED` | Log in, then repeat the call with the same `RequestId` |
| `SYSTEM_BUSY` or timeout | Wait longer each time, then retry with the same `RequestId` |
| `POLICY_NOT_FOUND` | Send the claim to an officer as `query` |
| `INVALID_REQUEST` | Stop retrying and raise an alert |
| Officer override | New `RequestId`, because the old one returns the first result |

`RequestId` is built from the claim ID and decision version.

## Implementation details

How the build runs today, part by part. The sections above give the design; this one gives the moving parts, the code locations and the APIs.

### Runtime

#### Local and cloud side by side

```
 LOCAL  (docker compose up)                      GOOGLE CLOUD  (asia-south1)

 browser ─► web :8080 (nginx)                    browser ─► HTTPS load balancer  (<ip>.nip.io)
             │  static UI                                    ├─ /*      ─► web bucket + Cloud CDN  (static UI)
             └─ /api/* ─► api :8000                          └─ /api/*  ─► Cloud Armor ─► Cloud Run: api
                           │                                                                │
              postgres :5433  ◄── jobs ──┐                     Cloud SQL Postgres ◄─ jobs ─┐ │
              (data + queue)             │                     (private IP)                │ │
                           ▲             │                                  ▲              │ │
          worker-claims ───┘   worker-evals                Cloud Run: worker-claims ──────┘ │
                           │                                                │               │
              ./storage (files)                            GCS buckets: files, pack (read-only mount)
              ./data/pack (read-only)
              Gemini on Vertex AI (your gcloud ADC)        Gemini on Vertex AI (service account)
```

**One image, five roles.** `backend/Dockerfile` builds one image. `backend/docker/start.sh` chooses the role:

| Role | What it runs |
|---|---|
| `api` | the FastAPI server |
| `worker` | `python -m app.worker`, a queue worker |
| `migrate` | creates the schema and the first admin |
| `beat` | only for Celery mode |
| `all` | everything in one container |

The web image is nginx. It writes its own config from `PORT` and `API_UPSTREAM`.

#### Postgres is the job queue

Background work (claim processing, policy compiles, evals and Starr sync) is stored as rows in the `jobs` table.
Workers take a job with `SELECT … FOR UPDATE SKIP LOCKED`, so two workers never take the same job, and a crashed
worker's job is picked up again.

| Queue | Job kinds |
|---|---|
| `claims` | `process_claim` |
| `evals` | `eval_case`, `eval_ingest` |
| `policies` | `policy_compile` |
| `starr` | `core_sync`, `core_sweep` |

- **Queue selection.** Each worker serves the queues named in `WORKER_QUEUES`.
- **Heartbeats.** Workers write a heartbeat to the settings table. **Settings → Workers** shows which workers
  are alive.
- **Scheduled jobs.** These, such as the Starr retry sweep, run on a tick guarded by a Postgres advisory lock, so
  only one worker runs them.
- **Migrations** take a different advisory lock, so several containers can start together safely.

**On Google Cloud the worker runs only when there is work** (`WORKER_MODE=on_demand`, the default):
- **Starting:** when a job is queued and no worker is awake, the API starts the worker as a Cloud Run job, about
  20 to 30 seconds before the first job runs. Cloud Scheduler also starts it every 10 minutes for periodic work.
- **Stopping:** the worker stops after 30 seconds with nothing to do. It marks itself "draining" before its last
  look at the queue, so a job queued at that moment is never missed.
- **Steady volume:** `WORKER_MODE=always` keeps worker services running instead.
- **Locally,** the compose workers are always on.

A Redis and Celery backend is still built in, for high volume (`QUEUE_BACKEND=celery`, `REDIS_URL`), but neither
local nor cloud needs it.

#### Data, storage and scopes

- **Postgres** holds claims, files, pages, step runs, decisions, the outbox, audit events, AI calls and costs,
  users and sessions, policy documents and compile runs, and settings. The tables are defined in
  `backend/app/models/`.
- **Two schemas.** Live data goes in the main schema. Evaluation runs write to a separate `evals` schema, and
  their claim ids start with `ev`. An evaluation therefore never mixes with live claims, live dashboards or live
  costs.
- **Files.** Originals are stored untouched with their SHA-256. Pages are rendered to images. Storage is local
  disk (`./storage`) or Google Cloud Storage. A stored file's address says where it is: a plain key is local,
  `gs://bucket/key` is GCS. Local disk storage is refused when deployed.
- **Large ZIP imports on Cloud Run.** Requests to Cloud Run are limited to 32 MiB. For bigger ZIPs, the browser
  uploads the file straight to the bucket through a signed URL. The API then imports it from there.
- **Secrets.** Provider keys saved from Settings are encrypted with Fernet (`CREDENTIALS_KEY`). A deployed server
  refuses to start without that key.

#### Sign-in and access

- **Passwords** are hashed with scrypt.
- **Sessions** use an httpOnly, SameSite=Lax cookie (`cp_session`). Set `COOKIE_SECURE=true` over HTTPS.
- **Access is denied by default.** `AccessMiddleware` (in `backend/app/core/access.py`) allows three levels:

  | Level | What it covers |
  |---|---|
  | Public | sign-in, sign-out, `/api/health` and the eval hook `/api/eval/*` |
  | Officer | claims, review, the assistant and their own account |
  | Admin | everything else: settings, users, rules, policies, evaluations, costs, operations and the API docs |

  A test checks that every API route answers 401 when signed out.
- **Forced password change.** An account flagged `must_change_password` can only read `/api/auth/me` and change
  its password.


### The claim ingestion pipeline

#### How claims come in

| Source | How |
|---|---|
| Upload | **New claim** in the UI: claim id, policy number, files (PDF, JPEG, PNG, TIFF, WebP) |
| ZIP import | one ZIP of claim folders; large files go straight to the bucket |
| Claim pack | import claims from `data/pack/claims_index.json` |
| Eval hook | `POST /api/eval/claims` with file URLs (see README "Evaluations and the eval hook") |

Intake checks each file's real type (by content, not by name). It stores the original with its SHA-256,
creates the claim and queues one `process_claim` job.

#### The steps

Each step is recorded as a **step run**: status, attempts, time taken, cost in ₹ and a one-line result. A
detailed log is kept for each run. The claim page shows the steps live. A re-run skips work that is already done:
pages already rendered are not rendered again, and pages already read are not sent to the model again.

```
Receive ─► Split pages ─► Read pages ─► Reconcile ─► Fetch policy ─► Label lines ─► Fraud checks ─► Adjudicate ─► Stress test ┄► AI agent review
                            (AI)                      (Starr SOAP)                                                                 (optional, after)
```

| # | Step | What happens | Code |
|---|---|---|---|
| 1 | **Receive** | Files are validated and stored with their SHA-256 | `pipeline/intake.py` |
| 2 | **Split pages** | PDFs and images become one image per page, with a perceptual hash. A page limit applies | `documents/render.py` |
| 3 | **Read pages** | The only AI step that reads documents (see below) | `documents/reader.py` |
| 4 | **Reconcile** | Page readings become one set of **claim facts** (see below) | `pipeline/reconcile.py` |
| 5 | **Fetch policy** | The policy is fetched from the Starr core system over SOAP and cached | `connectors/policy_cache.py`, `connectors/starr_soap.py` |
| 6 | **Label lines** | Each bill line gets a category and conditions for the rules | `documents/categorise.py` |
| 7 | **Fraud checks** | Detectors run on the facts (see below) | `fraud/detectors.py` |
| 8 | **Adjudicate** | The rules engine computes the payable amount and the decision (see "Adjudication: deterministic rules" below) | `rules/engine.py`, `rules/builtin.py` |
| 9 | **Stress test** | The decision is checked against alternative readings (see "Stress test" below) | `pipeline/stress.py` |
| 10 | **AI agent review** | Optional, its own job after the recommendation is ready: a second, independent assessment (see "The AI agent review" below) | `agent/` |

More detail on three of the steps:

- **Read pages.** Up to 6 pages are read in parallel by Gemini, through the AI gateway.
  - The model classifies each page as bill, discharge, prescription, id, lab or other.
  - It fills a fixed form, copying values *exactly as printed* and giving a box for each one. It never
    calculates or corrects anything.
  - Code then validates the result.
- **Reconcile.** Code, not the model, decides which reading wins for each field, and records why. For example,
  the patient name is trusted from the discharge summary first, then the bill.
  - Line items, room, dates and totals are combined.
  - Contradictions become **doubts**, such as a missing bill or no line items.
  - *A wrong bill is flagged, not fixed.*
- **Label lines.** Each bill line is labelled as room, consumables, pharmacy, diagnostics, non-payable and so on.
  Conditions are detected for the rules: whether the claim is an accident, and which waiting-period conditions
  apply.
- **Fraud checks.** The detectors are `duplicate_bill` (the same bill seen before, found by hash and fingerprint),
  `impossible_dates`, `total_mismatch` (the line items don't add up to the printed total) and
  `name_age_mismatch`. Flags appear as red chips.

#### Adjudication: deterministic rules

The amounts are computed by code, never by the model. The rules come from a versioned **claim pack**, for example
`backend/config/claim_packs/smart/1.0.0.yaml`. Each rule cites the policy clause it applies:
initial waiting period, specific waiting period, non-payables, room-rent cap, proportional deduction, cataract
limit, sub-limits, co-pay, sum-insured limit, and so on.

The rules write a **ledger**, which traces every deduction to its rule, its clause and the pages behind it. The
decision then follows these rules, in this order:

| Decision | When |
|---|---|
| query | any fraud flag, or a blocking doubt such as `missing_bill`, `no_line_items` or `policy_not_found` |
| reject | a rule stops the claim, or nothing is payable |
| approve | the payable amount is close enough to the bill (by default, a deduction under 5%) |
| partial | any other case |

Two details that matter for the amounts and citations:

- **Room type comes from the bill's room line.** A bill that says `Room: ICU @ Rs 5,400/day x 2` but prints the
  charge as plain "Room rent" is an ICU stay and gets the ICU limit (clause 4.1), not the normal-room limit.
- **Cited clauses are the ones that changed the amount.** A fraud flag's clause (7.4) stays on the flag and in the
  reasons: it sends the claim to an officer but moves no rupee.

**Claim type and network (change request M7, admissions from 1 Jan 2027).**

| | How |
|---|---|
| Claim type | `pipeline/claim_type.py`, after reconcile: `daycare` when the discharge summary says "day care" / "day-care" (admission type, diagnosis, procedure or notes) or admission and discharge fall on the same date; else `inpatient`. Stored on the claim, shown on the claim page, first line of the decision reasons, and in the hook result |
| Day-care pricing | In `<plan>@2.0.0` the room-rent cap and proportionate deduction carry `when: {claim_type: inpatient}`; the engine skips them for day-care and records why. Non-payables, waiting periods, the cataract sub-limit and co-pay still run |
| Network status | The sender's value (hook, upload) → the network hospital list (Settings → Network hospitals) → unknown, for the officer to set (`PUT /api/claims/{pk}/network`, which prices the claim again from reconcile). Unknown means no non-network co-pay, and the stress test shows its effect. In practice: the Starr test system always sends `network` (used as sent); the dev claims pack has none, which changes nothing because its claims are 2026 admissions priced by 1.0.0; the list starts empty and would be fed from Starr's provider list in production |
| Co-pay | One `co_pay` rule with `parts` (age co-pay 6.1, non-network 15% 6.2), all on the same base after every other deduction, and `max_total_percent: 30`. The part that would pass the ceiling is reduced, and each part cites its own clause |

#### Stress test

Adjudication is re-run once for each plausible alternative reading: a different category for a line, or a date
one day off. If the result never changes, the doubt is harmless. If it does change, the officer sees the question
with the largest rupee effect first, worded plainly:

- what was read;
- what it might be instead;
- what would change;
- what to check.

#### Policies to rules

Policy wordings (PDF) can be compiled into a new **draft** claim-pack version under **Policies**. The compile
runs these steps: fetch, extract text, segment, compile, validate, diff, write draft, replay. Nothing goes live
until a person publishes the draft. Rules can be viewed and edited under **Rules**.

Each rule version has an `effective_from` date, and a claim is priced by the version in force on its admission
date. A policy update therefore never re-prices older claims.

When a version is published, a stamp is bumped in the database. Every API and worker process reloads its rules
within 5 seconds, with no restart.

**New kinds of benefit without code.** Two general rule types cover wording the specific ones don't:

| Rule type | What it does |
|---|---|
| `benefit_limit` | caps some bill lines or the whole claim. Lines are chosen by category or by words in the description. The cap is a flat amount, a % of the sum insured, a % of the charges, or an amount per day of stay (if several are given, the smallest applies). It can apply only when conditions hold: age, network, condition, plan, accident, or length of stay |
| `officer_check` | for a clause the engine cannot price. When it may apply, the claim goes to the officer as a query, with the question to answer. The clause is never silently ignored |

Only wording that needs a new kind of calculation needs a new rule function in `backend/app/rules/builtin.py`.

#### The policy vector store (pgvector)

Rules decide the money. The **vector store** is for reading the policy: the officer assistant and the AI agent
retrieve the passages that answer a question, so a policy of hundreds of pages never has to fit in a prompt.

| | |
|---|---|
| Store | `policy_chunks` in the app's own Postgres, with the `vector` extension (pgvector). Nothing extra to run or pay for. Cloud SQL has pgvector built in; locally `make infra` builds `backend/docker/postgres` (postgres:16-alpine + pgvector) |
| What is indexed | per plan: the shipped wording, every live rule version's clause text, and the full text of every uploaded policy PDF, cut by clause (long clauses in overlapping ~1,200-character windows) |
| Embeddings | the active AI profile's `embeddings:` section: Vertex AI `text-multilingual-embedding-002` in asia-south1 (default, Sarvam), Titan v2 in ap-south-1 (Bedrock), any `/v1/embeddings` endpoint (OpenAI-compatible), or `nomic-embed-text` on Ollama (fully on-prem). Same residency rules and cost log as every other call |
| By date | each chunk carries the effective date of its rules. A search for a claim returns, per clause, the text in force on the admission date, so a 2026 claim is answered from the 2026 wording after a 2027 policy change |
| Updates | publishing a rule version or uploading a policy queues a `policy_index` job. Only new or changed text is embedded again; changing the embedding model re-embeds the plan |
| Fallback | if Postgres has no pgvector or the profile has no embedding model, search ranks by keywords instead and says so (`mode: keyword`). Nothing else changes |
| Where | `backend/app/policies/vectors.py`; API `GET /api/policies/index`, `POST /api/policies/index`, `GET /api/policies/search?plan=&q=&as_of=`; UI: Rules → Policy library → Vector index |

#### The AI agent review (optional second opinion)

After the pipeline gives its recommendation, a LangGraph agent can assess the same claim from its documents and
the policy, on its own, and the two answers are compared. **The pipeline's result stands**: the agent never changes
the recommendation, the amount or the eval hook result. It shows the officer where to look.

```
START → prepare → agent ⇄ tools → verify ─(a check fails, turns left)→ agent
                                     └──────────────(passes)──────────→ finalise → END
```

| Part | What it does |
|---|---|
| prepare | the claim, its page readings (without coordinates), the plan's approve threshold, the bill's non-payable lines |
| agent | one model call per turn through the AI gateway (same profile, residency rules and cost log as every other call); it replies with one tool call or its final assessment, as JSON. At most 8 turns |
| tools (read-only) | `get_policy` (Starr record), `search_policy` (the pgvector store, wording in force on the admission date), `get_clause`, `prior_claims` (same bill or patient seen before), `calc` (safe arithmetic) |
| verify | checks the answer against facts, not opinion: payable not above the bill or sum insured; the policy was read; impossible dates flagged; a flag means query; reject pays 0; approve / partial follows payable ÷ billed and the threshold; clause 5.1 cited when the bill has non-payable items. A failed check goes back to the agent with the reason |
| compare | decision, payable (and the difference), the five fields, fraud flags and clauses: both, pipeline only, agent only |

**Where it runs.** Off by default (every review is extra model calls). Turn it on for every new claim under
**Settings → AI agent**, tick it when uploading a claim, press **Run agent review** on a claim, or tick it on an
evaluation run, which then scores the agent beside the pipeline and reports how often they agree
([EVALS.md](EVALS.md)).

**Why both.** In the first run on Google Cloud the agent got three payables right that the rules got wrong (an
ICU room billed as "Room rent"), which led to the ICU rule fix described under "Adjudication: deterministic rules". Rules give a reproducible, auditable number;
the agent catches what the rules did not foresee; the officer resolves any difference.

| | |
|---|---|
| Code | `backend/app/agent/`: `graph.py` (nodes and graph), `prompts.py`, `validation.py` (answer checks), `tools.py`, `compare.py`, `review.py` (run and store) |
| API | `POST /api/claims/{pk}/agent-review`, `GET`/`PUT /api/agent/settings`; the claim's `agent` field holds the result and the comparison |
| UI | the **AI agent review** card on the claim page (side by side, reasoning, tool steps, cost), Settings → AI agent, Evaluations → Pipeline vs AI agent |


### The officer decision and Starr core sync

1. The officer reviews the recommendation, the ledger, the pages (with the highlighted boxes), the fraud flags
   and the stress test.
2. They choose **approve** (accept the recommendation), **override** (a new decision and amount), **query** or
   **reject**. A message is required for every decision. Each decision is a new version, and earlier versions
   are kept.
3. The decision and its **outbox** row are written in one transaction. A `core_sync` job sends the decision to
   Starr over SOAP, stores the reference number, and confirms it with `GetClaimStatus`.
4. A scheduled `core_sweep` retries anything stuck. Starr can be down without a decision being lost.

Every step is written to the audit trail: who did it, when, what the system recommended, and whether the action
was taken while an admin was switched into an officer's account.


### The officer assistant (chatbot)

On each claim page, the officer can ask questions about **that claim only**.

**What the model sees.** It gets the claim's own record and nothing else:

- the pages as read (`P1`, `P2`, …);
- the agreed facts and doubts;
- the policy record;
- the rule results with their clauses (`C4.2`, …);
- the fraud flags;
- the stress test;
- earlier officer decisions;
- the last few turns of the chat.

**What it is.** It is not an agent and has no tools (the agent review above
is separate). Each question is one grounded model call.

**Citations.** Every fact in an answer must cite a page `[P3]` or a clause `[C4.2]`. The server checks each
citation against the claim and drops any that don't exist. A grouped citation such as `[P1, C5.1]` is split into
separate citations. Each citation is a clickable chip: a page opens the page, a clause opens the rule.

**Two modes.**

| Mode | What it does |
|---|---|
| `ask` | answers a question in plain words, with amounts in ₹ |
| `draft` | writes the message for an approve, query, reject or override decision. It is under 400 characters and names the clauses behind any deduction, and for a query, which document is needed |

The officer edits the draft and submits it themselves.

**Read-only.** The assistant never changes the recommendation, the amount or a decision.

**Cost and audit.** Each call runs as the `officer_chat` task in the active AI profile (Gemini, with Bedrock as
fallback). Its cost is charged to the claim and the call is written to the audit trail. The API is
`POST /api/claims/{pk}/chat` with `{question, mode, action}`. The code is in `backend/app/assistant/`, and the UI is
`frontend/src/components/ClaimAssistant.tsx`.

## Data model

Every result points back to its evidence and to the versions that produced it.

| Table | Holds |
| --- | --- |
| `claims` | Claim ID, policy number, source, network flag, status, agreed facts, adjudication (ledger, clauses, rule version), result, stress test, agent review |
| `files`, `pages` | Storage key, SHA-256, page type, perceptual hash, the page reading with field boxes |
| `step_runs` | Status, attempts, latency, cost and a one-line result per step |
| `decisions` | Versioned officer decision, payable amount, message, rule version |
| `fingerprints` | File hashes and bill numbers, for duplicate-bill checks across claims |
| `core_outbox` | `RequestId`, attempts, reference number, core status |
| `jobs` | The queue: kind, payload, attempts, run-after, lease |
| `policy_documents`, `compile_runs` | Uploaded policy PDFs and policy-to-rules compile runs |
| `policy_chunks` | Policy text by clause with its embedding (pgvector) and effective date |
| `ai_calls`, `event_logs` | Every model call (task, model, prompt version, tokens, cost) and the detailed step log |
| `chat_messages` | Officer assistant conversations |
| `eval_runs`, `eval_cases` | Evaluation runs, per-case results for the pipeline and the agent |
| `audit_events` | Append-only history, each entry carrying the previous entry's hash (`/api/audit/verify`) |
| `users`, `auth_sessions`, `settings` | Accounts and roles, sessions, encrypted settings |

Rule versions are files (`backend/config/claim_packs/<plan>/<version>.yaml`), mirrored to Cloud Storage when deployed, with a changelog.

## APIs

The main routes (the full list is at `/api/docs` for administrators):

| Method | Endpoint | Purpose |
| --- | --- | --- |
| POST | `/api/claims` | Create a claim from uploaded files |
| POST | `/api/claims/import-zip`, `/api/claims/import-pack` | Bulk import |
| GET | `/api/claims` | Officer queue |
| GET | `/api/claims/{pk}` | Facts, ledger, flags, sources, steps, agent review |
| POST | `/api/claims/{pk}/review` | Approve, override, reject or query |
| POST | `/api/claims/{pk}/agent-review` | Run the optional AI agent review |
| POST | `/api/claims/{pk}/chat` | Ask the assistant about this claim, or draft a message |
| GET | `/api/claims/{pk}/audit` | Decision history |
| POST | `/api/rules/replay` | Show the impact of a rule change |
| GET | `/api/policies/search` | Search the policy wording in force on a date |
| GET, POST | `/api/evals/runs` | Evaluation runs |
| POST | `/api/eval/claims` | Automated test hook (public) |

The eval hook is enabled with `ENABLE_EVAL_API=true` and returns an absolute `status_url`. A finished claim returns:

```json
{
  "status": "ready",
  "result": {
    "decision": "partial",
    "payable_amount": 83767,
    "fields": {
      "patient_name": "Venkat Pillai",
      "admission_date": "2026-11-21",
      "discharge_date": "2026-11-27",
      "diagnosis": "Dengue fever",
      "total_billed": 139300
    },
    "fraud_flags": []
  }
}
```

The hook returns the system’s recommendation and does not push it to the core. The gold set uses ISO dates, whole rupees and the diagnosis without its ICD code.

## Adding new requirements

The core knows nothing about specific claim types or percentages, so most changes touch one file.

| Requirement | What changes |
| --- | --- |
| New co-pay percentage, age or condition | One line in a claim pack |
| New claim type | Detect it once (as `pipeline/claim_type.py` does for day-care), then `when: {claim_type: …}` on the rules it changes, in a new rule version |
| New rule from a date (a new policy year) | A new rule version with its `effective_from` (M7: `<plan>/2.0.0.yaml` from 1 Jan 2027) |
| New document type | A schema and a prompt |
| New kind of calculation | One rule function and its test |
| New fraud check | One detector function and its test |
| Different OCR, vision model or LLM | One line in the AI profile, or one adapter for a new provider |
| Different core system | One connector |

A rule plug-in is a registered function:

```python
@rule("co_pay")
def co_pay(ctx: RuleContext) -> None:
    ok, why = when_ok(ctx, ctx.cfg.get("when"))       # e.g. when: {age_gte: 61}, {network: false}
    if not ok:
        ...                                           # record "not applied" with the reason
    cut = ctx.ledger.deduct_claim(ctx.ledger.admissible() * D(ctx.cfg["percent"]) / 100,
                                  rule=ctx.rule_id, clause=ctx.clause, reason="Co-pay")
```

### Project structure

```text
backend/app/
  api/ services/          routes, and the use cases behind them
  pipeline/               intake, processing steps, reconcile, stress test
  documents/              page rendering, the reader and its prompts, line categorisation
  rules/                  engine, built-in rule plug-ins, claim packs, replay
  fraud/                  detectors
  agent/                  the optional AI agent review (LangGraph)
  assistant/              the officer assistant
  ai/                     gateway and provider adapters
  connectors/             Starr SOAP client, policy cache, outbox
  policies/               policy library, compiler, vector store
  core/ db/ models/ evals/
backend/config/           ai_profiles/, claim_packs/<plan>/<version>.yaml, policies/
frontend/src/             pages/<page>/, components/, hooks/, constants/, utils/, types/
```

README §6 has the full layout.

### Rolling out a change request without breaking queued claims

1. **A new rule version, not an edit.** Add `claim_packs/<plan>/<new version>.yaml` with its `effective_from` date. A claim is priced by the version in force on its **admission date**, so claims already queued or decided keep the rules they were admitted under, and a claim admitted after the cut-off gets the new ones.
2. **Prove it.** Add test claims with hand-calculated answers (unit tests, including either side of the cut-off) and new gold cases; replay existing claims and review every changed payment.
3. **Publish.** Publishing bumps a stamp in the database and every API and worker reloads the rules within 5 seconds, with no restart. Database migrations only add columns, so a running worker never meets a column it doesn't know.
4. **Record.** A changelog entry and an evaluation report, before and after.

**How M7 was rolled out** (day-care claims and the 15% non-network co-pay, from 1 Jan 2027; [CHANGELOG.md](CHANGELOG.md)):

| Concern | What keeps it safe |
| --- | --- |
| Claims already queued or being processed | The rule version is picked by admission date when the claim is adjudicated. Every claim admitted before 1 Jan 2027 still gets `<plan>@1.0.0`, before or after the release, so nothing in the queue changes price |
| A worker on the old image picks up a job | It prices with 1.0.0, which is right for every pre-2027 claim. The new versions are new files in the image and the bucket; workers reload rules within 5 s |
| Database | One added column (`claims.network_source`) and `hospitalisation` renamed to `inpatient`; the code reads both, so old and new workers run side by side |
| Pages read with the old reader prompt | The claim type still comes from the same-date rule and the diagnosis, procedure and notes; only the printed admission type is new |
| Test hook | The result only gains `claim_type`; every other key is as before |
| Decided claims | Never re-priced: their decision, rule version and its hash are stored with them |
| Proof before release | 26 unit tests (either side of the cut-off, the brief's ₹35,000 example, the 30% ceiling, day-care keeping non-payables, the cataract sub-limit and waiting periods), the full gold-20 run again, and the new `m7` dataset run on the old and new rules |

Example: if a new 20% co-pay applied to CLM003, the replay would show its payment moving from ₹83,767 to ₹67,013 before release.

## Deployment and data residency

Locally, Docker Compose runs `postgres` (with pgvector), a one-off `migrate`, `api`, `worker-claims`, `worker-evals` and `web`. On Google Cloud everything is in asia-south1 (Mumbai): Cloud Run for the API, an on-demand Cloud Run job for the workers, Cloud SQL for PostgreSQL, Cloud Storage for files and the web app behind a load balancer (docs/deploy-gcp.md).

- **AI processing:** the default profile is Vertex AI Gemini in asia-south1, with Bedrock India as fallback. The Bedrock India profile (IDs starting `in.`), which [routes only between Mumbai and Hyderabad](https://aws.amazon.com/blogs/machine-learning/amazon-bedrock-expands-claude-model-availability-to-india-cross-region-inference/). Global profiles are blocked in configuration.
- **Storage:** files, database, backups and logs stay in the same India region.
- **Logs:** record claim IDs and timings, never patient names or document text.
- **On-premises:** the application runs locally, but a cloud vision model still sends pages to its India endpoint. A fully local install needs a self-hosted model.

### Expected load

| Measure | Estimate | Basis |
| --- | --- | --- |
| Claims per day | About 1,333 | 40,000 a month over 30 days |
| Pages per month | About 1 million | 25 pages per claim, the middle of 10 to 40 |
| Pages per minute | About 23 | Averaged over 24 hours; daytime peaks are higher |
| SOAP time per month | About 133 hours | 3 calls per claim at 4 seconds each |

OCR and vision need the most workers. One SOAP worker can carry the average load, with a second for peaks and backlog.

## Security

- Block private network addresses when the eval hook downloads files, and limit file size, type and page count.
- Treat document text as data; instructions printed on a page are ignored.
- Give officers, administrators and auditors separate roles.
- Keep API keys, claim files and SOAP credentials out of the public repository.
- No password is written in the code. In production, the database URL (with a random password), the
  credentials key and the first admin password live in Secret Manager and are mounted into Cloud Run at
  start-up; only the app's service account can read them. Rotating one means a new secret version and a
  redeploy. Locally they come from `.env`, which is not committed.
- The first admin password is used only on an empty database and must be replaced at the first sign-in.
- Encrypt stored files and all network traffic.

## Regulatory controls

[WTW’s summary of the IRDAI rules](https://www.wtwco.com/en-in/insights/2024/06/irdai-new-norms-enhancements-in-cashless-facilities-and-claim-settlements) leads to three design choices:

- **Rejection:** the system only recommends it; the claims review committee must approve.
- **Explanations:** every rejection or partial deduction cites the policy terms.
- **Cashless clocks:** one hour for authorisation and three hours for discharge, to be tracked separately in the queue (not built yet).

Check the final wording against the IRDAI master circular before production use.

## Evals

An evaluation run (Evaluations page, or `make eval`) sends the gold claims through the full pipeline and writes one versioned report to `evals/reports/`. Results and run history are in EVALS.md.

| Metric | Answer key |
| --- | --- |
| Payable amount exact (±₹1) and mean error, decision accuracy | 20 gold claims |
| Field-level accuracy (5 fields) | The gold fields |
| Fraud caught and false alarms | The gold flags |
| Citation accuracy | The gold clause set |
| Cost per claim (₹), latency per step | Logged on every run |

A run can also score the AI agent the same way and report how often it agrees with the pipeline. Unit tests cover rules that must always hold, such as "a higher co-pay never increases the payment", and each gold claim that was ever missed (CLM002, CLM007, CLM014 from their bills).

## Trade-offs

| Decision | Chosen | Over | Why | What it costs |
| --- | --- | --- | --- | --- |
| Who computes the amount | Deterministic rules and a rupee ledger | An LLM reading the policy and the bill | Reproducible, explainable clause by clause, testable; the same claim gives the same number tomorrow | Wording nobody foresaw needs a rule or a rule version (the agent and `officer_check` catch it meanwhile) |
| Second opinion | Optional LangGraph agent, shown beside the rules | Agent decides, or no agent | Catches what the rules miss without making the money non-deterministic; in the first run it found three real rule errors | Extra model calls per claim (about ₹0.7), so off by default |
| Job queue | Postgres jobs table (`SKIP LOCKED`) | Redis and Celery | One less service to run, back up and secure; jobs commit with the data they belong to | Lower ceiling than a dedicated broker; fine for ~1,300 claims a day |
| Workers on Google Cloud | Cloud Run job started on demand | Always-on worker services | Nothing billed while idle | The first job after a quiet spell waits 20–30 s |
| Reading | One vision reader (Gemini) with checks | Two independent readers (OCR and vision) | Half the cost and latency; arithmetic, cross-page checks, the stress test and the agent catch reading errors | No independent second read on every field |
| Rule changes | New version selected by admission date | Editing rules in place | Queued and decided claims keep their rules; changes are replayed before release | More versions to keep and review |
| Live progress | Polling every 2.5 s while processing | Server-sent events or websockets | Works behind any load balancer and through Cloud Run scale-to-zero | Slightly more requests while a claim is processing |
| Policy search | pgvector in the same Postgres | A separate vector database | Nothing extra to run; search can filter by plan and effective date in SQL | Fewer index types than a dedicated store |
| Model access | One gateway, YAML profiles, India-only guard | Calling each provider from the code | Swap models without code; residency enforced in one place; every call costed | One more layer to maintain |

## Pilot with 5 officers

Each stage starts only when the previous one meets its agreed targets.

| Stage | How it works | Move on when |
| --- | --- | --- |
| Shadow | The system decides silently; officers work as usual | Payable errors and missed fraud are within the agreed limits |
| Assist | Officers see the proof and approve or override | Officer time falls and override reasons are understood |
| Fast lane | Stable, unflagged claims get one-click approval | Sampled checks stay clean |

Measure today’s officer minutes, turnaround and error rate first, then agree targets with Starr Health.

## Main risks

| Risk | Control |
| --- | --- |
| The reader makes a mistake | Arithmetic and cross-page checks, the stress test, the AI agent's independent reading, officer sampling |
| The rules miss a case nobody foresaw | The AI agent challenges every claim it reviews; differences go to the officer |
| A clause is compiled wrongly | Human approval and gold-claim tests |
| Consistent tampering passes the sums | Cross-document and cross-claim checks |
| Officers approve without looking | Random audits and seeded test claims |
| The core system is slow or down | Saved outbox, retries and reconciliation |
| AI endpoint is unavailable | Fall back to another approved India or local model, else wait in the queue |

## Build status

- [x] Claim facts, ledger, rule registry and claim packs for three plans
- [x] Eval API and `make eval` on the gold claims
- [x] Extraction with one vision model, plus the audit log
- [x] Compile the three policies and rehearse a rule change
- [ ] Second (OCR) reader. The four fraud checks are done
- [x] SOAP adapter with outbox and reconciliation
- [x] Workbench with source highlights and overrides
- [x] Decision stress test
- [x] Officer chat limited to one claim's documents
- [x] Policy vector store (pgvector) and the optional AI agent review
- [x] Change request M7: day-care claims and the non-network co-pay, as rule versions from 1 Jan 2027

## Decisions taken on the open questions

- **Approve vs partial:** a deduction under 5% of the bill is approve. The gold set shows the line lies between 1.5% and 9.1%; it is set per plan in the claim pack (`approve_if_deduction_pct_below`).
- **Which date selects the rules:** the admission date.
- **What `network` changes:** nothing in the current policies; it is carried from the eval hook and the claim for rules that need it (`when: {network: false}`).
- **An impossible discharge date:** reported exactly as printed, and flagged `impossible_dates`; the claim goes to an officer.
- **Vision endpoint in India:** Vertex AI Gemini in asia-south1, with Bedrock India (ap-south-1) as fallback.
