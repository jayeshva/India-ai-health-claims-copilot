"""Agent review constants: the step name, the turn bound, the decisions the model may give."""
STEP = "agent_review"
MAX_TURNS = 8
MAX_PAGES_CHARS = 60000
DECISIONS = ["approve", "partial", "reject", "query"]
CONFIDENCE_LEVELS = ("high", "medium", "low")
