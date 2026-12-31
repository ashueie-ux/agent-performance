# Morning run (Tuesday to Saturday, for the session before)

1. `python3 -m desk.run daily`
2. If it prints a `FAULT` with `session 1 in a row`, read that system's latest commits and records under `cache/` and find out what it means: were any trades or prices affected, and has it been fixed? Then write one or two plain sentences for the page:
   `python3 -m desk.run note "..."`
   State only what the records show. With no new fault, skip this step.
3. `python3 -m desk.run email fault`
4. Finish as `AGENTS.md` says: commit, push, update the Claude copy, then send the email if one is ready.
