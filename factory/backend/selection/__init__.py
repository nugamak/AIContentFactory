"""The pure, deterministic selection and ranking core of S1.3 (DECISIONS S1.3-*). Standard library only: no third-party
package and no other ``factory`` package is imported (S1.3-A-REVIEW-STDLIB; guarded by a test).

No database, no queue, no handler and no I/O beyond reading the configuration file: a validated TRANSCRIPT document, an
optional scene list and a selection configuration go in; a canonical CANDIDATE_POOL document comes out, and
``rank_pool`` picks the top K from it. Every decision is integer arithmetic over integer microseconds with explicit
ordering, so the same inputs give the same bytes on every platform. Transcript text is data, never instructions.

Modules, in the order the data flows: ``config`` (the frozen-by-value configuration and the canonical JSON helpers),
``transcript_view`` (the validated integer view and the expected TRANSCRIPT producer key), ``cohesion`` (topic signal,
word rarity), ``boundaries`` (the pause lattice), ``windows`` (candidate windows, hard exclusions), ``features`` (integer
features, reason codes, score), ``pool`` (non-maximum suppression, identity, canonical bytes, strict validator) and
``rank`` (``rank_pool(pool, K)``).
"""
