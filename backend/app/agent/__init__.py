"""Optional AI agent review: a second, independent assessment of a claim by a tool-using model.

The deterministic pipeline (reconcile → rules → fraud detectors) stays the system of record: it alone sets the
recommendation, the payable amount and the eval-hook result. The agent reads the same page readings, looks up the
policy wording and earlier claims through tools, and gives its own decision. The two are stored side by side and
compared (agent/compare.py), per claim and across an evaluation run.

- tools.py     what the agent may look up (policy record, clause search, earlier claims, arithmetic)
- review.py    the bounded tool loop and the job handler
- compare.py   pipeline vs agent differences
- settings.py  whether new live claims get an agent review by default
"""
