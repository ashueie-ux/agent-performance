# Agent performance

One page that compares six paper-trading systems on NSE stocks: how they perform, what they do right and wrong, and what could be better. **No real orders are placed.**

**[Open the dashboard](https://ashueie-ux.github.io/agent-performance/)**

| When (IST) | Job |
|---|---|
| Tuesday to Saturday 07:08 | [Morning run](agents/daily.md): reads all the systems after the previous session, checks the sums, updates the page. Emails only when something new breaks |
| Saturday 12:23 | [Weekly review](agents/weekly.md): explains the week, may suggest one change, sends the summary |

It reads [Chartwallah](https://github.com/ashueie-ux/d5-paper-trader), [Dark Horse](https://github.com/ashueie-ux/dark-horse-paper-trader), [Sudhir X](https://github.com/ashueie-ux/sudhir-paper-trader), [Ritu Tank](https://github.com/ashueie-ux/ritu-paper-trader), [Gurjar](https://github.com/ashueie-ux/gurjar-paper-trader) and [Sneha SSR](https://github.com/ashueie-ux/leaders-paper-trader), and never writes to them.

## How agents are judged

- **Rank:** gain divided by worst fall, over the dates they all share. Nobody is ranked before 63 sessions and 30 closed trades, or 126 sessions for Gurjar, whose own rules ask for more.
- **Trading:** judged after 10 closed trades. Running, data and risk are judged from the first day.
- **Costs:** the systems assume 0.2% to 0.4% a side. "At equal costs" charges all of them 0.3%.
- **Benchmark:** the Nifty 500 price index, because the systems leave dividends out.
- **Changes:** suggestions only. The owner approves each one, and trading-rule changes are refused before the evidence limit.

| Code | Role |
|---|---|
| `desk/collect.py` | Reads each system into one common format |
| `desk/measure.py`, `findings.py` | Numbers and tests |
| `desk/run.py`, `email.py`, `dashboard.html` | Commands, emails, page |

Run the tests with `python3 -m unittest`. No packages are needed. This is a research tool, not investment advice.
