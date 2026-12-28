# Weekly review (Saturday)

Explain what the week showed and suggest improvements without fooling ourselves. Most differences between short records are luck. "Nothing to change" is a good result.

1. `python3 -m unittest` and `python3 -m desk.run daily`
2. Read `docs/data.json` and `state/proposals.json`. For each problem that is new or has lasted three sessions or more, find its cause in `cache/<system>/`.
3. **Suggest at most one change.** It needs evidence from the paper records or a clear fault. Do not search past prices for better numbers, and do not repeat a declined suggestion without new evidence. Write a JSON file in `out/` with `system`, `kind`, `title`, `problem`, `evidence`, `change`, `disproof` and `rollback`, in plain words, then:
   `python3 -m desk.run propose out/idea.json`
   - `maintenance` is a fix or a changed instruction that cannot alter any trade.
   - `trading rule` is anything that could alter a trade. The command refuses it until that system has 63 sessions and 30 closed trades, or its own longer minimum. Suggest it as a separate test portfolio beside the original, never as a replacement.
4. **Check approved changes.** For each one marked `done`, see whether its `disproof` has come true. If so, say it plainly in the note.
5. Write two or three plain sentences on the week: `python3 -m desk.run note "..."`
6. `python3 -m desk.run email weekly`
7. Finish as `AGENTS.md` says.
