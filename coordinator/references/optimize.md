# Improving how the coordinator works

> `$CO` below means the `scripts/` folder of this skill, as an absolute path (see `SKILL.md`). Run every command from the project folder.

Every run is measured. Proposing improvements is the manager's choice: `ledger.py config --optimize on|off`, once for all their projects. A line `Optimization: off` in the manager's rules file, or in a project file it points to, turns it off there.

## The section in the chat

After the delivery message, when `optimize` is `on`, add a short section titled "Improvement opportunities" in the manager's language. Start from the findings `run_trace.py` prints, and add only what you saw yourself in this run.

- At most three, most expensive first. Look at the review figures too: a first review that rejects often points at unclear tasks or too small a model; second reviews that never find anything point at `second_review: off`.
- Each one: what happened, with the number; the change you would make; what you expect it to save, marked as an estimate.
- Say where the change belongs:
  - **This project** (verify commands, limits, a habit of this codebase): `PROJECT.md` or `MODELS.md` in the ledger. Make it yourself and say so. Raising a limit needs the manager's yes.
  - **The skill** (its instructions or scripts, useful to anyone): a pull request, only if the manager accepts.
- Nothing worth changing is a valid result. Say it in one line.

End with one question: whether to prepare the pull request for the skill changes. If there are none, ask nothing.

## The pull request

It goes to the public repository of the skill, `https://github.com/abrahamjaimeo/skills`. Anyone can read it, for good, so it may hold nothing about the manager's project.

1. **Write the lesson without the project.** One or two sentences that would be true in any codebase: "agents that passed 30 steps used most of the tokens". No project, company, person, file, task title, ledger id, address, code or quote. Ratios and step counts are fine.
2. **Send a fresh worker** with that lesson, the skill file to change and a new clone of the public repository in a temporary folder. Never edit the installed skill: other runs may be using it. Tell the worker nothing about the project. It makes the smallest change, adds a test if a script changed, runs the tests and commits on a new branch.
3. **Check the whole diff and the commit author** yourself, plus the title and text of the pull request. Search them for the project's name, the user's name, folder paths, email addresses and hosts. The commit's email becomes public: use the one the manager chooses.
4. **Show the manager** the diff, the exact title and text, the repository, and the GitHub account that will open it (`gh auth status`). Wait for a clear yes to exactly that. Accepting the idea in the chat is not that yes. If the account is not the one they want, do not switch or sign in: stop and give them the branch.
5. **Open it.** Without write access to the repository, use a fork; creating the fork is part of what the manager approves. Set no reviewers, assignees or labels. Never merge it.
6. Give the manager the link.

If any step cannot be done, give the manager the change as a patch file and say what stopped it.
