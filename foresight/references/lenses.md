# Lenses

Pick the ones with something to look at. The questions are starting points for the section you write, not a checklist to answer.

| Lens | Look for | Pick it when |
|---|---|---|
| security | The way around the front door: recovery, fallback, support, old sessions. Who can read or change another user's data | Login, permissions, personal data, public endpoints, uploads |
| data | Lost, duplicated or orphaned records. Two writes at once. Deletes and restores. Schema that cannot hold the next case | It stores or changes data |
| performance | What grows with users or rows. Work on every request. Behaviour at ten times today's load | Lists, search, reports, fan-out, a known load target |
| observability | A failure nobody notices. What support would be unable to explain | Background work, sign-in, payments, anything silent when it breaks |
| dependencies | An outside service, device or browser that is slow, down, changed or unsupported | It calls something you do not run |
| rollout | Old and new versions running together. Migration half done. No way back | Existing users or data |
| adoption | People who cannot or will not use it, and what they do instead | It changes something people already do |
| cost | A bill or a workload that grows faster than its value. Who runs it at night | Paid services, manual steps, on-call |

Boundaries between lenses, so that two agents do not report the same thing: getting in is security, losing it is data; an outside service failing is dependencies, not seeing it fail is observability.
