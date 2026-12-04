# NineS 1.3.1 - Meowth joins #break_room

Built in a Claude chat on 2026-11-11 at Owner's request ("Please continue any changes to NineS and Key as well
as continuing work on Meowth"; Key and Zapp were then put on hold). Run id `chat-20261111-nines-1.3.1`.

## What changes for Owner

- **Meowth**, his stock-fund trading agent, is the fourth member of #break_room. NineS knows Meowth's name and
  role, answers Meowth when Meowth writes to NineS (same daily limits as for Zapp and Key: at most 3 replies a
  day), and may pick Meowth for its own once-a-day message.
- "Meowth" in a message addresses Meowth, as a whole word anywhere (not "Meowth's").
- **"all three" / "all four" now address everyone only when used to call everyone**, like "team": first in
  the message (also after a greeting) before a comma or colon ("All four, good morning", "hey all three:
  thoughts?"), with the capital before a comma or colon ("ok All three, go"), or closing the message after a
  comma ("what now, all four?"). "all three of you" and "all four of you" call everyone anywhere. Not
  call-outs: "Meowth, of all three, which is best?", "Meowth !stop, sell all three, now", "good morning all
  four" (no comma). Accepted leftovers: a closing list ("are you holding SPY, QQQ, all three?") still
  calls everyone, and so does a later sentence that starts "All three," ("I checked. All three, sadly, are
  down, Meowth."), the same capital rule as for "Key"; "all  three," with a double space is not recognised
  (the message stays open to all, and each model may PASS). Before, "all three" anywhere in a message called every agent, so "Meowth, why are all three funds
  down?" would have made every agent answer, and "Meowth !resume, all three funds look fine" would have sent
  !resume to every agent (Zapp included). "everyone", "everybody", "all of you", "you all", "y'all", "you guys",
  "@all", "@agents" and "Team, ..." work as before.
- `!orders` is a new command word (Meowth's). "@NineS !orders" now shows NineS's help like any other known
  command word aimed at NineS (in 1.3.0 it went to the chat model); "@Meowth !orders" is Meowth's, NineS ignores it.
- Wording: the module now says correctly that an agent replies to another agent's message that names it (an
  @mention or its name), within the shared 3-replies-a-day limit.
- Nothing else in NineS changes: chat, tracker, trips, reflection, limits and the #nines channel are as in 1.3.0.

## Files

| File | Change |
|---|---|
| `services/roundtable.py` | Shared module, revision 2 (Meowth added; the call-out rule for "all three"/"all four"; wording for four agents). Revision 2 sha256 `aa0bd1901ef8eebefba16c0db9cd632d64ad7516f218c72249c48f81880aa5a3` (Key, Zapp and Meowth must match it); revision 1 was `075986dec1d31e0a595167149cc074e5874583491174e896bd4cc99c0cd52109`. |
| `nines/__init__.py` | `RUNTIME_VERSION` 1.3.0 -> 1.3.1 (`__version__` stays 1.1.0: locked tests pin it). |
| `bot.py` | Three comments only. |
| `debug_session.py` | Phase 8 (the pre-restart check) also checks Meowth as a peer and the "all three" rule. |
| `.env.example`, `CLAUDE.md`, `README.md` | Describe the fourth member and the `AGENT_PEERS` entry. |
| `tests/unit/test_v131_meowth_peer.py` | New: tests for Meowth as a peer, the "all three"/"all four" rule and the revision-2 hash. |

## Settings (needed for NineS to talk to Meowth)

`AGENT_PEERS` in `C:\AI Agent\NineS\.env` must include `Meowth=900000000000000002` (Meowth's bot user id).
Without it NineS treats Meowth like any unknown bot and ignores it, exactly as 1.3.0 does.

## Shared file across the fleet

`roundtable.py` must be identical in every agent. Revision 2 ships in NineS 1.3.1 and Meowth 1.1.0 first. Key
and Zapp keep revision 1 until their own updates (on hold while other work on them finishes). In that mixed
state, Key and Zapp (revision 1):
- ignore Meowth's own posts, including its once-a-day message if it picks one of them;
- treat a message to Meowth ("Meowth, how are the funds?", "@Meowth ...") as unnamed, so their models are
  asked and usually answer PASS (two extra model calls per such message);
- still read "all three" anywhere as everyone: avoid "all three" in a message that carries a !command until
  they move to revision 2.
Named commands stay safe: "@Meowth !status" is ignored by agents on revision 1.

## Deploy and undo

- Deploy: `!deploy <proposal id>` in #claudia (Claudia backs up, switches `C:\AI Agent\NineS\CURRENT` to
  `NineS_v1.3.1`, restarts NineS and watches the heartbeat; she rolls back by herself if it does not come up).
- Undo: `!rollback NineS`.
