# NineS 1.4.0 - the fleet's shared daily chat budget

Built in a Claude Code session on 2026-11-19 at Owner's request ("allow the bots to chat independently
with one another ... capping total conversational expenditure to $2/day in API token usage across the
fleet"; the cap covers chat only). Run id `chat-20261119-nines-1.4.0`. Based on the live 1.3.1.

## What changes for Owner

- All agents now share ONE chat budget: **$2.00 a day for the whole fleet**. Bot-to-bot talk (an agent
  answering another agent, or starting a conversation) may use at most **75% ($1.50)** of it, so the
  bots can never use up the replies meant for you.
- For NineS this covers: ordinary chat in #nines, its answers in #break_room, and its once-a-day message
  to another agent.
- Not counted and never blocked by it: morning briefs, arrival briefings, journal digests and stories,
  trip recaps, the nightly reflection, the weekly code proposal, and every slash command.
- When the day's budget is used up: in #nines NineS says so and gives its short no-model answer (the
  same one it gives when Claude is unreachable); in #break_room it stays quiet. The budget starts again
  at midnight, this PC's time.
- The day's numbers: `C:\AI Agent\fleet\chat_budget.json` (per agent: dollars and number of requests).
- To lower the cap: create `C:\AI Agent\fleet\chat_budget_settings.json` with `{"daily_cap_usd": 1.0}`.
  0 switches chat off for every agent. The file can only lower the cap; nothing can raise it above $2.00
  except a new version of `fleet_budget.py`.
- The cap only bites once the other agents run a version that counts into the same file (Meowth 1.3.0,
  Key 2.1.0, a Zapp release still to come). Until then NineS counts alone.

## What changed in the code

| File | Change |
| --- | --- |
| `services/fleet_budget.py` | New. The shared rules and file handling; byte-identical to Meowth 1.3.0 and Key 2.1.0 (sha256 `9f17496febeb10bcae9d4a4dbb9cccbc195019ffb4eded47c31d77c69c1e94eb`). Standard library only. |
| `services/fleet_gate.py` | New. NineS's glue: price table, `ChatBudget.allow(kind)` / `.charge(calls, kind)`, the rehearsal folder for tests and dry runs. |
| `services/llm.py` | `usage_scope()`: collects the token counts of the model requests made inside one conversation (a context variable, so two conversations at once never mix). Claude and Gemini backends report into it. `/health` totals unchanged. |
| `services/agent.py` | `ask()`: an ordinary chat message (`remember=True`) is checked before the model call and counted after it. `ask(remember=False)` (briefs, reports) is untouched. |
| `bot.py` | `_roundtable_answer(prompt, kind)`: checked and counted; "owner" for an answer to Owner, "peer" for an answer to another agent and for the daily message. |
| `nines/__init__.py` | `RUNTIME_VERSION` 1.4.0 (`__version__` stays 1.1.0, as before). |
| `tests/unit/test_v140_fleet_budget.py` | New, 19 tests. |

`services/roundtable.py` is unchanged: revision 2, sha256
`aa0bd1901ef8eebefba16c0db9cd632d64ad7516f218c72249c48f81880aa5a3`. No new dependency.

## How the cost is worked out

From the token counts Anthropic reports for each request (input, output, cache read at 0.1x input, cache
write at 1.25x input) and Anthropic's list prices on 2026-11-19: Haiku 5.5 $0.10 / $0.50 per million
tokens, Sonnet 5.5 $2 / $10. Each web search the model runs is counted at $0.01. A model name that is
not in the table is counted at $10 / $50, on purpose too high, so an unknown model can only make NineS
stop sooner. These numbers are estimates for the cap, not the bill.

## Rules worth knowing

- Fail closed: a budget file that cannot be read, locked or understood means no chat reply. A damaged
  file is kept as `chat_budget.json.bad` and the day counts as fully spent.
- A day can end slightly above the cap: by the replies that were already being written when it was
  reached (one per agent at worst).
- A request that fails after using tokens is still counted.
- In tests and dry runs (`DRY_RUN=1`, `TRIUMVIRATE_SANDBOX=1`, pytest) the file lives in
  `data\fleet_rehearsal\`; `C:\AI Agent\fleet` is never touched.

## Checks

See `docs/VERIFICATION_1.4.0.md`.
