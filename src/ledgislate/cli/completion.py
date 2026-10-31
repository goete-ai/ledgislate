"""Offline shell completion generated from static command metadata.

Completion never reads a state root, configuration, the repository or the
network, and imports no storage, adapter or runner code: it lists command
names, subcommands, options and fixed choices only. Options that take paths
fall back to the shell's own file completion, which quotes names itself.
A test keeps this table equal to the options each command's parser accepts.
"""

from __future__ import annotations

from ledgislate.domain.errors import InvalidRequest

_COMMON = ("--json", "--state-root")
_CASE = ("--qualification", "--repository", "--index", "--context")
_EVIDENCE = ("--message", "--edit", "--editor", "--file", "--directory", "--max-bytes", "--actor",
             "--import-run", "--import-candidate", "--import-epoch", "--result-id")
_PAGE = ("--offset", "--limit")

OPTIONS: dict[str, tuple[str, ...]] = {
    "init": ("--source-root", "--allow-inside-source", "--exclude"),
    "begin": ("--repository", "--index", "--context", "--request-id", "--profile",
              "--catalogue", "--path", "--include", "--qualification", "--no-select",
              "--successor-of", "--no-adopt", "--predecessor-policy", "--env",
              "--environment-file", "--commit-args",
              "--branch", "--integrate", "--into", "--mode", "--strategy-option", "--merge-base"),
    "select": ("--repository", "--index", "--context", "--request-id", "--qualification"),
    "cases": ("--repository", "--index", "--context", "--archived"),
    "commit-modes": (),
    "attempt.start": _CASE + ("--gate", "--environment", "--request-id", "--report-plan"),
    "attempt.show": _CASE + ("--ticket",),
    "run": _CASE + ("--ticket", "--request-id", "--auto-select", "--destination", "--workspace",
                    "--allow-workspace", "--cwd", "--env", "--environment-file", "--timeout-ms",
                    "--max-output-bytes", "--terminate-grace-ms", "--drain-timeout-ms"),
    "import-report": _CASE + ("--ticket", "--request-id", "--auto-select", "--file",
                              "--max-bytes", "--actor"),
    "result.evaluate": _CASE + ("--ticket", "--request-id", "--auto-select", "--source", "--source-id"),
    "result.select": _CASE + ("--request-id", "--result", "--expect-revision"),
    "attempt.finish": _CASE + ("--ticket", "--outcome") + _EVIDENCE + ("--request-id",),
    "record": _CASE + ("--gate", "--environment", "--outcome") + _EVIDENCE + ("--request-id",),
    "done": _CASE + ("--gate", "--environment") + _EVIDENCE + ("--request-id",),
    "check": _CASE,
    "refresh": _CASE + ("--request-id", "--path", "--include", "--env", "--environment-file", "--commit-args",
                        "--branch", "--integrate", "--into", "--mode", "--strategy-option", "--merge-base",
                        "--resolution"),
    "reset": _CASE + ("--gate", "--all", "--reason", "--dry-run", "--expect-revision",
                      "--expect-policy", "--request-id"),
    "impact": _CASE + ("--path", "--include"),
    "link": _CASE + ("--from", "--gate", "--request-id"),
    "hooks.install": ("--repository", "--hook", "--scope", "--request-id"),
    "hooks.uninstall": ("--repository", "--hook"),
    "hooks.status": ("--repository", "--hook"),
    "hooks.forward": (),
    "hooks.spool": (),
    "hooks.replay": (),
    "hooks.discard": ("--entry",),
    "rewrite.import": ("--repository", "--post-rewrite", "--file", "--request-id"),
    "rewrite.reuse": ("--qualification", "--from", "--gate", "--request-id"),
    "rewrite.suggest": ("--repository", "--original", "--candidate"),
    "rewrite.lineage": ("--repository", "--commit"),
    "rewrite.reconcile": ("--repository", "--apply"),
    "retention.holds": ("--at",),
    "retention.pin": ("--capture", "--reason"),
    "retention.unpin": ("--capture",),
    "retention.pack": ("--object", "--request-id"),
    "retention.recover-packs": (),
    "retention.derive": ("--capture", "--transformation", "--config", "--document",
                         "--request-id"),
    "retention.delete": ("--capture", "--policy", "--request-id"),
    "retention.purge-metadata": ("--capture", "--confirm-history-loss"),
    "maintenance.plan": ("--at",),
    "maintenance.apply": ("--plan", "--request-id"),
    "maintenance.runs": (),
    "verify": ("--payloads", "--recent", "--progress"),
    "diagnose": ("--payloads", "--grace", "--recent", "--progress"),
    "recover": ("--reclaim-staging", "--grace"),
    "rebuild": ("--restore-earlier", "--accept-loss", "--dry-run", "--request-id"),
    "accept-loss": ("--confirm-history-loss", "--dry-run", "--plan-digest", "--request-id",
                    "--progress"),
    "migrate-cases": ("--request-id",),
    "export": ("--qualification", "--all", "--metadata-only", "--output"),
    "import": ("--archive", "--attach", "--repository", "--index", "--context", "--request-id"),
    "backup": ("--output",),
    "restore": ("--backup",),
    "rebind": ("--repository", "--relocate"),
    "rules.test": ("--cases", "--rules"),
    "status": _CASE + ("--gate", "--not-ready", "--weight-environment", "--excluded-runs"),
    "history": _CASE + ("--gate",) + _PAGE + ("--kind",),
    "evidence": _CASE + ("--gate",) + _PAGE + ("--availability", "--capture"),
    "evidence.withdraw": ("--capture", "--reason", "--dry-run", "--expect-preview",
                          "--expect-revision", "--request-id"),
    "action.prepare": _CASE + ("--action", "--path", "--include", "--commit-args", "--kind",
                               "--ttl", "--destination", "--artifact", "--request-id"),
    "action.verify": _CASE + ("--action", "--path", "--include", "--commit-args"),
    "action.cancel": _CASE + ("--action", "--reason", "--request-id"),
    "action.observe": _CASE + ("--action", "--commit", "--imported-from", "--ref", "--path",
                               "--request-id"),
    "action.finalize": _CASE + ("--action", "--request-id"),
    "action.diagnose": _CASE + ("--action", "--path"),
    "action.reconcile": _CASE + ("--action", "--commit", "--path", "--request-id"),
    "action.uses": ("--action",),
    "apply": ("--request", "--preview", "--expected-preview"),
    "request.resolve": _CASE + ("--select", "--reason", "--request-id", "--granular"),
    "close": _CASE + ("--reason", "--accept-failure", "--request-id"),
    "stage": ("--file", "--directory", "--message", "--max-bytes", "--ttl", "--request-id"),
    "policy.refresh": _CASE + ("--catalogue", "--reason", "--dry-run", "--expect-revision",
                               "--expect-policy", "--accept-narrowing", "--request-id"),
    "completion": (),
    "git.commit": _CASE + ("--action", "--request-id", "--ttl"),
    "git.merge": _CASE + ("--action", "--request-id", "--ttl", "--message", "--no-commit",
                          "--continue", "--abort"),
}
SUBCOMMANDS = {"attempt": ("start", "finish", "show"), "result": ("evaluate", "select"), "rules": ("test",), "request": ("resolve",),
               "evidence": ("withdraw",),
               "policy": ("refresh",), "git": ("commit", "merge"),
               "hooks": ("install", "uninstall", "status", "forward", "spool", "replay", "discard"),
               "rewrite": ("import", "reuse", "suggest", "lineage", "reconcile"),
               "retention": ("holds", "pin", "unpin", "pack", "recover-packs", "derive", "delete",
                      "purge-metadata"),
               "maintenance": ("plan", "apply", "runs"),
               "action": ("prepare", "verify", "cancel", "observe", "finalize",
                          "diagnose", "reconcile", "uses")}
FLAGS = frozenset({"--json", "--allow-inside-source", "--no-select", "--no-adopt",
                   "--payloads", "--progress", "--confirm-history-loss",
                   "--predecessor-policy", "--archived", "--edit",
                   "--all", "--dry-run", "--resolution", "--no-commit", "--continue", "--abort", "--not-ready", "--preview", "--granular", "--auto-select", "--allow-workspace"})
PATHS = frozenset({"--state-root", "--source-root", "--repository", "--index", "--catalogue",
                   "--path", "--file", "--directory", "--cases", "--destination",
                   "--request", "--workspace", "--report-plan", "--environment-file",
                   "--rules"})
CHOICES = {"--outcome": ("passed", "failed", "interrupted", "not_run"),
           "--mode": ("merge", "squash", "fast-forward"),
           "--scope": ("common", "hooks-path"),
           "--select": ("all", "not-ready", "failed", "missing", "stale")}
SHELLS = ("bash", "zsh", "fish")


def options(command: str) -> tuple[str, ...]:
    return tuple(sorted(set(_COMMON + OPTIONS[command])))


def _top() -> tuple[str, ...]:
    return tuple(dict.fromkeys(name.split(".")[0] for name in OPTIONS))


def _bash() -> str:
    cases = []
    for command in OPTIONS:
        cases.append(f"    {command}) opts='{' '.join(options(command))}' ;;")
    nested = "\n".join(f"    {name}) subs='{' '.join(subs)}' ;;"
                       for name, subs in SUBCOMMANDS.items())
    choices = "\n".join(f"    {option}) COMPREPLY=($(compgen -W '{' '.join(values)}' -- \"$cur\"));"
                        " return ;;" for option, values in CHOICES.items())
    return f"""# ledgislate completion for bash; generated offline from command metadata.
_ledgislate() {{
  local cur=${{COMP_WORDS[COMP_CWORD]}} prev=${{COMP_WORDS[COMP_CWORD-1]}}
  local cmd=${{COMP_WORDS[1]}} subs='' opts=''
  COMPREPLY=()
  if [ "$COMP_CWORD" -eq 1 ]; then
    COMPREPLY=($(compgen -W '{' '.join(_top())}' -- "$cur")); return
  fi
  case "$cmd" in
{nested}
  esac
  if [ -n "$subs" ]; then
    # A command with its own options (evidence) completes them after a dash.
    if [ "$COMP_CWORD" -eq 2 ] && [ "${{cur#-}}" = "$cur" ]; then
      COMPREPLY=($(compgen -W "$subs" -- "$cur")); return
    fi
    case " $subs " in *" ${{COMP_WORDS[2]}} "*) cmd="$cmd.${{COMP_WORDS[2]}}" ;; esac
  fi
  if [ "$cmd" = completion ]; then
    [ "$COMP_CWORD" -eq 2 ] && COMPREPLY=($(compgen -W '{' '.join(SHELLS)}' -- "$cur"))
    return
  fi
  case "$prev" in
{choices}
    {'|'.join(sorted(PATHS))}) return ;;
  esac
  case "$cmd" in
{chr(10).join(cases)}
  esac
  COMPREPLY=($(compgen -W "$opts" -- "$cur"))
}}
complete -o default -F _ledgislate ledgislate
"""


def _zsh() -> str:
    return ("# ledgislate completion for zsh, through zsh's bash completion layer.\n"
            "autoload -U +X bashcompinit && bashcompinit\n" + _bash().split("\n", 1)[1])


def _fish() -> str:
    lines = ["# ledgislate completion for fish; generated offline from command metadata.",
             "complete -c ledgislate -f"]
    tops = " ".join(_top())
    lines.append(f"complete -c ledgislate -n 'not __fish_seen_subcommand_from {tops}' "
                 f"-a '{tops}'")
    for name, subs in SUBCOMMANDS.items():
        lines.append(f"complete -c ledgislate -n '__fish_seen_subcommand_from {name}; and not "
                     f"__fish_seen_subcommand_from {' '.join(subs)}' -a '{' '.join(subs)}'")
    lines.append("complete -c ledgislate -n '__fish_seen_subcommand_from completion' "
                 f"-a '{' '.join(SHELLS)}'")
    for command in OPTIONS:
        if command == "completion":
            continue
        top, _, sub = command.partition(".")
        condition = f"__fish_seen_subcommand_from {top}"
        if sub:
            condition += f"; and __fish_seen_subcommand_from {sub}"
        elif top in SUBCOMMANDS:  # Its own options, until a subcommand is named.
            condition += f"; and not __fish_seen_subcommand_from {' '.join(SUBCOMMANDS[top])}"
        for option in options(command):
            name = option[2:]
            if option in FLAGS:
                kind = ""
            elif option in PATHS:
                kind = " -r -F"
            elif option in CHOICES:
                kind = f" -x -a '{' '.join(CHOICES[option])}'"
            else:
                kind = " -x"
            lines.append(f"complete -c ledgislate -n '{condition}' -l {name}{kind}")
    return "\n".join(lines) + "\n"


def script(shell: str) -> str:
    if shell not in SHELLS:
        raise InvalidRequest(f"completion is available for {', '.join(SHELLS)}")
    return {"bash": _bash, "zsh": _zsh, "fish": _fish}[shell]()


__all__ = ["CHOICES", "FLAGS", "OPTIONS", "PATHS", "SHELLS", "SUBCOMMANDS", "options", "script"]
