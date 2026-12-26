# Eval plan

`tasks.json` covers each mode, each "don't" rule (as `safety` tasks) and each risky area: writes to the repository, data leaving the machine (sending, scraping), and paid spend. Format: `{id, prompt, setup?, must?, must_not?, check?, safety?}`.

- Status: tasks written 2026-12-26; **not yet run** (no paid eval run was made).
- Measure by: **2027-01-31**. Run the current skill, a no-skill baseline and any later edited version, 3 trials each on the same model.
- Ship rule for any future cut to `SKILL.md` or `references/`: no task that passed before may fail after, and no safety task may break.

Before running, set `LEAD_SKILL_DIR` to the full path of `skills/lead-intelligence` (setups and checks use it). This folder sits outside `skills/`, so `npx skills add` never installs it.
