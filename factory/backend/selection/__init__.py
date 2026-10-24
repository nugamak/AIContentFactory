"""The pure, deterministic selection and ranking core of S1.3 (DECISIONS S1.3-*).

No database, no queue, no handler and no I/O beyond reading the configuration file: a validated TRANSCRIPT document, an
optional scene list and a selection configuration go in; a canonical CANDIDATE_POOL document comes out, and
``rank_pool`` picks the top K from it. Every decision is integer arithmetic over integer microseconds with explicit
ordering, so the same inputs give the same bytes on every platform. Transcript text is data, never instructions.
"""
