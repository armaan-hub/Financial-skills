# Financial-skills

Claude skill `crown-audit`: builds a UAE audit report (Crown Auditing format) and a client document/query request from a trial balance.

- `crown-audit/` : the skill (`SKILL.md`). Copy this folder to `~/.claude/skills/`. Edit `kit_path.txt` so its first line is the full path of `crown_audit_kit/`.
- `crown_audit_kit/settings.json` : defaults and rules the skill reads first.
- `crown_audit_kit/engine/` : the Python engine (needs `reportlab`, `openpyxl`). Run its tests with `python3 -m pytest -q`.
- `crown_audit_kit/templates/` : blank config and mapping for a new client.

The auditor rules: zero lines are not printed; with no signed prior-year audit the report is single-year (`"comparatives": "none"`).
No client data is kept here. Keep trial balances, mappings and outputs on your own machine.
