# Council

> `$CO` below means the `scripts/` folder of this skill, as an absolute path (see `SKILL.md`). Run every command from the project folder.

A council is five independent voters with different perspectives, on different models where the project has them, scoring the options of one decision.

## When to convene one

All of these hold:
- two or more options are genuinely viable, and
- the choice is hard to reverse, or cuts across modules, or commits the roadmap.

Otherwise decide yourself and record a ruling. A ruling needs a decision to attach to, so it is two commands: `ledger.py add decision --title "..." --option "A" --option "B"`, then `ledger.py rule D-006 --choice "A" --cost-if-wrong "..."`. A council costs five model runs or more; a ruling costs one line. Also use a council to rank candidate work when you have no tasks, and to judge a proactive feature.

If a test, a spike or a measurement can settle the question, run that first. Facts beat votes.

## Set it up

```bash
python3 $CO/ledger.py add decision --title "SQLite or Postgres" --option "SQLite" --option "Postgres" --reversible no --context "..."
```

Write the criteria the options are judged on (3 to 5, for example: risk to user data, cost to build, cost to reverse, fit with the roadmap). Every voter scores against the same criteria.

## Perspectives

Use the set in `PROJECT.md` under "Council perspectives" if there is one. Default:

1. **Security and data risk**
2. **Architecture and maintainability**
3. **User and product value**
4. **Operations**: cost, performance, observability
5. **Skeptic**: assumes the leading option is wrong and argues why

Spread the voters across vendors and models from `MODELS.md`. Different models fail differently; five copies of one model mostly agree with themselves.

## Voter brief

Each voter gets the same brief, alone, with no other voter's answer:

```markdown
You are one voter on a council. Perspective: <perspective>. Judge only from it.
Decision: <title>
Context: <pointers to files and ledger pages>
Options (use these exact texts as keys): "SQLite", "Postgres"
Criteria: ...
Score every option from 1 to 10 overall (10 = best) from your perspective.
Reply with JSON only:
{"scores": {"SQLite": 7, "Postgres": 4}, "rationale": "three sentences", "would_change_my_mind": "one fact"}
```

Voters run read-only. They never see each other's scores or arguments in the same council. This is deliberate: when agents see a majority they follow it, agreement jumps and accuracy does not, so a unanimous debate tells you nothing. Clarity is measured on independent scores only.

## Count the votes

Collect the replies into a file and let the script judge:

```json
[{"voter": "v1", "model": "codex", "perspective": "security", "scores": {"SQLite": 4, "Postgres": 8}, "rationale": "..."}]
```

```bash
python3 $CO/ledger.py council D-006 --votes votes-1.json
```

The script wants exactly five votes (`council_voters` in `PROJECT.md`), each with `voter`, `model`, `perspective` and a score for every option under its exact text. A voter that failed to answer is replaced by another model, not dropped.

It prints `clear` or `unclear`. Clear means at least 4 of 5 voters put the same option first **and** its mean leads the runner-up by 1.0 point or more. Both thresholds live in `PROJECT.md` (`council_min_agree`, `council_min_margin`) and are starting values: adjust them with the manager after real decisions. Keep the votes file; the ledger stores scores, not rationales.

Do not round an unclear result up to clear because you agree with the leader.

## Escalate

| Round | Who | What they see |
|---|---|---|
| Council 1 | Five voters, mixed models | The brief only |
| Council 2 | Five **new** perspectives or models, fresh context | The brief, plus any new evidence you gathered. No scores from council 1. |
| Council 3 | Top-tier models only | The brief, plus the strongest arguments from both earlier councils with voter names and scores removed. Each must state what fact would settle it. |

Between councils, look at the `would_change_my_mind` answers. If a voter named a fact you can get, get it before the next round.

At most three councils per decision; the script refuses a fourth.

## After three unclear councils

The decision is **ambiguous**. The ledger marks it; the report flags it.

- Irreversible, or above your autonomy: it waits for the manager. Bring your own recommendation, the strongest argument against it, and the fact that would settle it. Record their answer with `ledger.py rule D-006 --choice "..." --cost-if-wrong "..." --by manager --note "<the manager's words>"`; the ledger refuses your own ruling here. Every `--by manager` action needs `--note` quoting what they said, and is logged on a `MANAGER:` line they can audit.
- Reversible and low risk: take the leading option, record it with `ledger.py rule ... --cost-if-wrong ...`, and flag it in the report as decided under ambiguity. The ledger keeps `ambiguous: yes` on the decision.

## Chair

You are the chair. You see the scores and who voted how. Your job is to report the result faithfully, including dissent: a 4 to 1 result still records what the one voter said. If the dissent is about security or data, treat it as a gap to check even when the vote is clear.
