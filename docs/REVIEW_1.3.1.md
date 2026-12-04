# NineS 1.3.1 - independent review

Run id `chat-20261111-nines-1.3.1`. Reviewer: a separate Claude subagent that did not write the change
(all seats are Claude; independence comes from separate contexts, not different vendors).

## Round 1 - FIX FIRST
- N1 (major): "all three" / "all four" anywhere in a message called every agent, so a command for one agent
  ("Meowth !resume, all three funds look fine") would spread to all. Fixed with the call-out rule
  (`EVERYONE_COUNTS`).
- N2 (major): Meowth's contract described an older draft of the shared file. Contract regenerated with the
  hash pinned.
- N3 (minor): release manifest still 1.3.0. Regenerated at release (this file's sibling).
- N4, N5 (minor): README / CHANGES wording. Fixed.
- N6 (minor): comments and `debug_session.py` Phase 8 did not cover Meowth. Fixed.
- N7 (minor): agent-to-agent docstring inaccurate. Fixed.
- N8 (minor): tests for the new rule and a hash pin. Added (`tests/unit/test_v131_meowth_peer.py`).

## Round 2 - FIX FIRST
- R1 (major): the first fix still matched "all three," / "all four:" in the middle of a lower-case sentence
  ("Meowth !stop, sell all three, now"). Fixed with `_count_called_out` (leading before a comma or colon,
  capitalised before a comma or colon, or closing after a comma).
- R2 (minor): "all four of you" forms no longer reached everyone. Added "all three of you" and "all four of
  you" to `EVERYONE_WORDS`.
- R3 (minor): two doc lines described the old rule. Fixed.
- R4 (suggestion): record the final hash. Done in `CHANGES_1.3.1.md`.

## Round 3 - SHIP
All findings fixed, no blocker or major. Reviewer's differential check: 33,128 messages from 5 authors as
Zapp, NineS and Key with three peers; no difference in `decide()` or `names_in()` from revision 1 outside
messages containing "all three", "all four" or "!orders". Remaining minor edge cases are documented in
`CHANGES_1.3.1.md`.
