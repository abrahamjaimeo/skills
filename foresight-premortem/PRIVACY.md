# Privacy

This covers the foresight-premortem plugin. It has no server, no account and no analytics, and its author receives nothing from you.

- **What it reads:** the design you name, and the few project files needed to check a fact. If those files hold personal data, Claude reads it as it would any file you open in Claude Code.
- **What it writes:** `context.md` and `report.md` inside `foresight/` in your project. They stay there until you delete them. The skill tells Claude to put no secrets or personal data in them.
- **What leaves Claude Code:** it may do a web search when an outside fact decides a risk. The skill tells Claude to put no secrets or personal data in a search.

Claude itself processes your conversation under your agreement with Anthropic.

Questions: [open an issue](https://github.com/abrahamjaimeo/skills/issues). Do not put private data in it.
