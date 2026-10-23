# Commit messages

Commit messages follow the existing history, in the style of the
[LLVM commit message guidelines](https://llvm.org/docs/DeveloperPolicy.html#commit-messages).

## Title

`[component] Imperative summary`, short and with no full stop. The tag names
the area changed, such as `[invalidation]`, `[retention]`, `[catalogue]`,
`[git]`, `[docs]` or `[tasks]` for planning-only changes. Reuse an existing tag
when one fits; `git log --format=%s` lists them.

## Body

After a blank line, a concise body wrapped at 72 columns. Explain what changed
and why, and name what verified it: the focused tests added, and the
affected modules or wider runs that passed. Leave exhaustive evidence to the
task's completion record in [DONE.md](../DONE.md) and the external evidence
store.

## Trailer

End with a `Task:` line naming the Queuetie task or tasks, such as
`Task: 26.01` or `Task: 24.01, 24.02`. Add no `Co-authored-by` or other
attribution lines.

## Example

```text
[retention] Cull old evidence automatically when over budget

`[retention] automatic = true`, which requires max_bytes, runs budget
maintenance after a command publishes or stages new evidence, once its
output and exit status are settled. ...

`maintenance runs` lists runs and interrupted applies, and status
reports automatic_maintenance. tests/test_automatic_maintenance.py (8
tests) covers culling, failure and process death mid-run with recovery;
affected modules and a sharded full suite pass.

Task: 25.02
```
