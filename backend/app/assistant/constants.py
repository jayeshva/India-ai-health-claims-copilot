"""Assistant limits and the officer actions a draft can be written for."""
HISTORY_TURNS = 6
MAX_CONTEXT_CHARS = 60000
ACTIONS = {"approve": "accept the recommendation", "query": "raise a query", "reject": "recommend rejection",
           "override": "override the recommendation"}
