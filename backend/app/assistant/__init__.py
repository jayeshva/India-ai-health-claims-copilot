"""Officer assistant (the chatbot on each claim): questions about ONE claim, answered only from that claim's own record.

What the model sees: the claim's pages as read (P1, P2, ...), the agreed facts and doubts, the policy record, the
rule results with their clauses (C4.2, ...), fraud flags, the stress test and earlier officer decisions. Nothing
else, and no tools. Answers must cite [P#] / [C#]; citations that do not exist in the claim are dropped.
It is read-only help: it never changes the recommendation, the amount or a decision. Each question is one model
call (task officer_chat in the active AI profile), costed against the claim and written to the audit trail.
"""
