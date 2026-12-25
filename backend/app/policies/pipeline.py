"""Policy compile pipeline. One job per document; every step is timed, logged and stored on the run,
so the UI can show progress live and the full step-by-step log afterwards.

  fetch -> extract_text -> segment -> compile -> validate -> diff -> write_draft -> replay

Nothing goes live here: the result is a draft claim-pack version that a person publishes."""
from __future__ import annotations

import hashlib
import time
from datetime import date

import pymupdf
import yaml

from ..ai.gateway import get_gateway
from ..config import get_settings
from ..core import audit, trace
from ..core.jobs import handler
from ..db import now, session
from ..models import CompileRun, PolicyDocument
from ..rules import packs
from ..rules.replay import replay
from . import compiler
from . import storage as policy_storage

STEPS = [
    ("fetch", "Fetch document"),
    ("extract_text", "Extract text"),
    ("segment", "Split into clauses"),
    ("compile", "Compile rules"),
    ("validate", "Validate against rule catalogue"),
    ("diff", "Compare with live version"),
    ("write_draft", "Write draft version"),
    ("replay", "Replay assessed claims"),
]


def blank_steps() -> list[dict]:
    return [{"key": k, "label": l, "status": "pending", "detail": None, "ms": None, "started_at": None} for k, l in STEPS]


def _save(run_id: str, **fields) -> None:
    with session() as s:
        r = s.get(CompileRun, run_id)
        for k, v in fields.items():
            setattr(r, k, v)


class _Run:
    def __init__(self, run: CompileRun):
        self.id = run.id
        self.steps = run.steps or blank_steps()
        self.result: dict = dict(run.result or {})

    def _set(self, key: str, **kw):
        for st in self.steps:
            if st["key"] == key:
                st.update(kw)
        _save(self.id, steps=[dict(x) for x in self.steps], result=dict(self.result))

    def step(self, key: str):
        run = self
        label = dict(STEPS)[key]

        class _Ctx:
            def __enter__(self_):
                self_.t0 = time.time()
                self_.detail = None
                run._set(key, status="running", started_at=now().isoformat())
                trace.log("step", f"{label} started", step=key)
                return self_

            def __exit__(self_, et, e, tb):
                ms = int((time.time() - self_.t0) * 1000)
                if e is None:
                    run._set(key, status="done", ms=ms, detail=self_.detail)
                    trace.log("step", f"{label} done" + (f": {self_.detail}" if self_.detail else ""), step=key, duration_ms=ms)
                else:
                    run._set(key, status="failed", ms=ms, detail=str(e)[:500])
                    trace.log("step", f"{label} failed: {e}", step=key, level="error", duration_ms=ms)
                return False
        return _Ctx()

    def skip(self, key: str, why: str):
        self._set(key, status="skipped", detail=why)
        trace.log("step", f"{dict(STEPS)[key]} skipped: {why}", step=key)


def _next_version(plan: str, reuse: str | None) -> str:
    if reuse:
        return reuse
    vs = [p.version for p in packs.load_all() if p.plan == plan]
    if not vs:
        return "1.0.0"
    major, minor, _ = max(tuple(int(x) for x in v.split(".")) for v in vs)
    return f"{major}.{minor + 1}.0"


@handler("policy_compile")
def run_compile(payload: dict) -> None:
    run_id = payload["run_id"]
    with session() as s:
        r = s.get(CompileRun, run_id)
        doc = s.get(PolicyDocument, r.document_id)
        s.expunge(r)
        s.expunge(doc)
    if r.status in ("published", "discarded"):
        return
    R = _Run(r)
    R.steps = blank_steps()          # a retry starts the pipeline again from the top
    R.result = {}
    _save(run_id, status="running", started_at=now(), error=None, steps=R.steps, result={})
    trace.log("job", f"Compile {doc.filename} (doc v{doc.doc_version}, plan {doc.plan}) in {r.mode} mode")
    try:
        _pipeline(R, r, doc)
    except Exception as e:
        _save(run_id, status="failed", error=f"{type(e).__name__}: {e}", finished_at=now(), result=R.result)
        audit.log("policy_compile_failed", actor=r.created_by, detail={"run": run_id, "error": str(e)[:300]})
        if payload.get("_attempt", 1) < payload.get("_max_attempts", 1) and not isinstance(e, (ValueError, LookupError)):
            raise                     # infrastructure trouble: let the job queue retry
        return


def _pipeline(R: _Run, r: CompileRun, doc: PolicyDocument) -> None:
    # 1. fetch
    with R.step("fetch") as st:
        data = policy_storage.read(doc.storage_backend, doc.storage_bucket, doc.storage_key)
        sha = hashlib.sha256(data).hexdigest()
        if sha != doc.sha256:
            raise ValueError("stored file does not match its recorded checksum")
        st.detail = f"{len(data) / 1024:.0f} KB from {'Cloud Storage gs://' + (doc.storage_bucket or '') if doc.storage_backend == 'gcs' else 'local disk'}, checksum ok"

    # 2. extract text
    with R.step("extract_text") as st:
        pdf = pymupdf.open(stream=data, filetype="pdf")
        pages = [p.get_text() for p in pdf]
        text = "\n".join(pages)
        if len(text.strip()) < 200:
            raise ValueError("almost no text found: this looks like a scanned PDF. Upload a text PDF")
        R.result["title"] = compiler.title_of(text)
        R.result["pages"] = len(pages)
        R.result["chars"] = len(text)
        st.detail = f"{len(pages)} page{'s' if len(pages) != 1 else ''}, {len(text):,} characters · “{R.result['title'][:60]}”"

    # 3. segment
    with R.step("segment") as st:
        clauses = compiler.segment(text)
        if len(clauses) < 3:
            raise ValueError("could not find numbered clauses (like 3.1, 4.2) in the wording")
        R.result["clauses"] = clauses
        st.detail = f"{len(clauses)} numbered clauses"
        trace.log("rule", f"Clauses: {', '.join(clauses)}", step="segment", data={"clauses": clauses})

    # 4. compile
    with R.step("compile") as st:
        used = r.mode
        meta: dict = {}
        rules: list[dict] = []
        notes: list[dict] = []
        if r.mode in ("llm", "auto"):
            try:
                rules, notes, meta = compiler.compile_llm(clauses, get_gateway())
                used = "llm"
                trace.log("ai", f"Model proposed {len(rules)} rules via {meta.get('provider')} {meta.get('model')}",
                          step="compile", data=meta, cost_inr=meta.get("cost_inr"), duration_ms=meta.get("latency_ms"))
            except Exception as e:
                if r.mode == "llm":
                    raise ValueError(f"model compile failed: {e}") from e
                trace.log("ai", f"Model compile unavailable, using the pattern compiler: {str(e)[:300]}", step="compile", level="warn")
        if not rules:
            rules, notes = compiler.compile_pattern(clauses)
            used = "pattern"
        for n in notes:
            if n["result"] == "unparsed":
                trace.log("rule", f"§{n['clause']} not understood: {n['why']}", step="compile", level="warn")
            elif n["result"] == "rule":
                trace.log("rule", f"§{n['clause']} → {n['use']}", step="compile")
            else:
                trace.log("rule", f"§{n['clause']} no rule: {n.get('why', '')}", step="compile", level="debug")
        R.result.update({"compiler": used, "model": meta or None, "notes": notes})
        st.detail = f"{len(rules)} rules by the {'model' if used == 'llm' else 'pattern'} compiler"

    # 5. validate
    with R.step("validate") as st:
        errors, warnings = compiler.validate(rules, clauses)
        warnings = [f"§{n['clause']}: {n['why']}" for n in notes if n["result"] == "unparsed"] + warnings
        for w in warnings:
            trace.log("rule", f"Warning: {w}", step="validate", level="warn")
        R.result["warnings"] = warnings
        if errors:
            for e in errors:
                trace.log("rule", f"Error: {e}", step="validate", level="error")
            R.result["errors"] = errors
            raise ValueError(f"{len(errors)} rule error{'s' if len(errors) != 1 else ''}: {errors[0]}")
        st.detail = f"all {len(rules)} rules valid" + (f", {len(warnings)} warning{'s' if len(warnings) != 1 else ''}" if warnings else "")

    # 6. diff against the live pack
    with R.step("diff") as st:
        try:
            live = packs.select(doc.plan, date.today())
        except LookupError:
            live = None
        if live:
            rules, kept = compiler.reconcile(rules, live.rules)
            for k in kept:
                trace.log("rule", k, step="diff")
            d = compiler.diff_rules(live.rules, rules)
        else:
            d = {"added": rules, "removed": [], "changed": [], "unchanged": 0, "has_changes": True}
        R.result["base"] = live.key if live else None
        R.result["diff"] = d
        R.result["rules"] = rules
        for x in d["added"]:
            trace.log("rule", f"Added {x['use']} (§{x.get('clause')})", step="diff")
        for x in d["removed"]:
            trace.log("rule", f"Removed {x['use']} (§{x.get('clause')})", step="diff", level="warn")
        for x in d["changed"]:
            trace.log("rule", f"Changed {x['use']} (§{x.get('clause')}): {', '.join(x['fields'])}", step="diff",
                      data={"old": x["old"], "new": x["new"]})
        st.detail = (f"vs {live.key}: " if live else "no live version: ") + (
            f"{len(d['added'])} added, {len(d['changed'])} changed, {len(d['removed'])} removed, {d['unchanged']} unchanged"
            if d["has_changes"] else f"identical to live ({d['unchanged']} rules)")

    if not d["has_changes"]:
        R.skip("write_draft", "wording compiles to the live rules; no new version needed")
        R.skip("replay", "nothing changed")
        _save(R.id, status="unchanged", finished_at=now(), result=R.result)
        audit.log("policy_compiled", actor=r.created_by, detail={"run": R.id, "document": doc.id, "unchanged": True})
        return

    # 7. write draft pack
    with R.step("write_draft") as st:
        base_dir = get_settings().config_dir / "claim_packs" / doc.plan
        base_dir.mkdir(parents=True, exist_ok=True)
        old_draft = next((p for p in packs.load_all() if p.plan == doc.plan
                          and p.status == "draft" and (p.source or {}).get("compiled_by")), None)
        version = _next_version(doc.plan, old_draft.version if old_draft else None)
        pack = {
            "plan": doc.plan, "version": version, "status": "draft",
            "effective_from": doc.effective_from or date.today().isoformat(),
            "applies_by": live.applies_by if live else "admission_date",
            "changelog": f"Compiled from {doc.filename} (document v{doc.doc_version}). "
                         + (f"{len(d['added'])} added, {len(d['changed'])} changed, {len(d['removed'])} removed vs {live.key}." if live else "First version."),
            "required_documents": live.required_documents if live else ["bill", "discharge"],
            "source": {"document_id": doc.id, "filename": doc.filename, "doc_version": doc.doc_version, "sha256": doc.sha256,
                       "compiled_by": R.result["compiler"], "run_id": R.id},
            "rules": rules,
            "decision": live.decision if live else {"approve_if_deduction_pct_below": 5, "query_on_fraud": True,
                                                    "reject_when_nothing_payable": True},
            "clauses": clauses,
        }
        head = ("# Draft claim pack written by the policy compile pipeline. Review, replay, then publish from the UI.\n"
                "# Never edit a published version: compile or copy to a new version instead.\n")
        path = base_dir / f"{version}.yaml"
        packs.write(path, head + yaml.safe_dump(pack, sort_keys=False, allow_unicode=True, width=110))
        packs.reload()
        R.result["draft"] = f"{doc.plan}@{version}"
        R.result["version"] = version
        st.detail = f"{R.result['draft']} (draft)" + (", replaces earlier draft" if old_draft else "")

    # 8. replay
    with R.step("replay") as st:
        rep = replay(version, plan=doc.plan, include_eval=False)
        R.result["replay"] = {k: rep[k] for k in ("claims", "changed", "total_delta")} | {"rows": [x for x in rep["rows"] if x["changed"]][:50]}
        for x in R.result["replay"]["rows"]:
            trace.log("decision", f"{x['claim_id']}: {x['old']['decision']} ₹{x['old']['payable']:,.0f} → {x['new']['decision']} ₹{x['new']['payable']:,.0f}",
                      step="replay")
        st.detail = f"{rep['claims']} claims re-priced, {rep['changed']} would change (₹{rep['total_delta']:+,.0f})"

    _save(R.id, status="review", finished_at=now(), result=R.result)
    audit.log("policy_compiled", actor=r.created_by, detail={"run": R.id, "document": doc.id, "draft": R.result["draft"]})
