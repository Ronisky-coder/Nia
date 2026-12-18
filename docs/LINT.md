# nia lint: static checks for profile packs

```powershell
nia lint profiles/robot_arm              # human-readable report
nia lint profiles/robot_arm --json       # for scripts and CI
nia lint profiles/robot_arm --strict     # warnings also fail (exit code 1)
```
Exit code 1 means the pack has errors (or warnings with `--strict`). It reads files only: no data, robot or network is needed, and it reports everything it finds in one pass.

| Code | Level | Meaning |
|---|---|---|
| L001, L002, L003 | ERROR | `profile.yaml` or `rules.yaml` cannot be loaded (including duplicate YAML keys), or the rule pack is empty |
| E101 | ERROR | a rule uses a signal or limit that is not declared |
| E102 | ERROR | a rule is not valid (for example `unknown: ignore` on a safety-critical rule) |
| E201 | ERROR | a `typical_X` limit is above its `hard_X` limit |
| E301, E302, E303 | ERROR | `derived.yaml` is malformed, a formula is invalid, or it uses a signal defined later in the file |
| W101 | WARNING | a signal is declared but no rule uses it |
| W102 | WARNING | a limit is still the disabled placeholder (1,000,000 or more); the message lists the rules it silences |
| W103 | WARNING | a unit differs from the shared signal dictionary |
| W201, W202 | WARNING | a rule can never apply (`when` is false) or can never fire (`require` is always true) |
| W203 | WARNING | two rules have identical conditions but different outcomes |
| W301 | WARNING | a derived signal is not declared in `profile.yaml`, so no rule can use it |
| I101, I102, I103, I201 | INFO | an unused limit (fine if an extractor reads it), a very long freshness window, names outside the shared dictionary, duplicate rules with the same outcome |

Run it before committing any profile or rule change. The test suite also lints every shipped pack, so a broken pack fails `python scripts/dev.py check`.
