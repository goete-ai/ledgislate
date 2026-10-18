"""`ledgislate hooks install|uninstall|status|forward`: owned, removable hooks (14.01).

Installation is explicit and cooperative. It writes small forwarding scripts
into the effective hooks directory only for hook names that are free, after
the caller has named that directory's scope. An existing hook that is not an
unchanged Ledgislate file refuses the whole request with instructions for
composing it by hand; nothing is overwritten, chained or reordered. Ownership
(path and exact digest) is recorded in the state root before each file is
written, so an interrupted install can still be removed. Uninstall deletes only
files whose bytes are unchanged. Git configuration is never modified.

`forward` is what installed scripts run. Hook behaviour belongs to later
members; today it accounts for nothing and always succeeds, so an installed
hook never blocks Git by itself.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys

from ledgislate.domain.errors import Conflict, InvalidRequest, UnsupportedCapability

from .commands import _parser, _request, state_root

SCOPES = ("common", "hooks-path")
SUBCOMMANDS = ("install", "uninstall", "status", "forward")


def run_hooks(argv: list[str], ledger) -> tuple[dict, int]:
    if not argv or argv[0] not in SUBCOMMANDS:
        raise InvalidRequest("use 'hooks install|uninstall|status|forward'")
    sub, argv = argv[0], argv[1:]
    if sub == "forward":
        return _forward(argv)
    parser = _parser(f"hooks {sub}")
    parser.add_argument("--repository", required=True)
    parser.add_argument("--hook", action="append", default=[])
    if sub == "install":
        parser.add_argument("--scope", choices=SCOPES, required=True)
        parser.add_argument("--request-id")
    args = parser.parse_args(argv)
    if not os.path.isabs(args.repository):
        raise InvalidRequest("--repository is an absolute path")
    state = state_root(args.state_root)
    root = ledger.admit_root(state)
    context = ledger.hook_context(args.repository)
    if sub == "status":
        return _status(ledger, root, context, args), 0
    if sub == "install":
        return _install(ledger, root, state, context, args), 0
    return _uninstall(ledger, root, context, args), 0


def _forward(argv) -> tuple[dict, int]:
    split = argv.index("--") if "--" in argv else len(argv)
    parser = _parser("hooks forward")
    parser.add_argument("name")
    parser.parse_args(argv[:split])
    # Accounting for each hook is a later member's; never block Git meanwhile.
    return {}, 0


def _instructions(name, line):
    return f"add this line to your existing {name} hook to forward to Ledgislate: {line}"


def _install(ledger, root, state, context, args) -> dict:
    directory = context["hooks_dir"]
    if args.scope != context["scope"]:
        where = (f"core.hooksPath ({context['config_scope']} configuration)"
                 if context["scope"] == "hooks-path" else
                 "the repository's common hooks directory, shared by every worktree")
        raise InvalidRequest(f"hooks for this worktree run from {directory}, set by {where}; "
                             f"pass --scope {context['scope']} to install there explicitly")
    names = list(dict.fromkeys(args.hook))
    if not names:
        raise InvalidRequest("name each hook to install with --hook")
    unknown = [n for n in names if n not in context["supported"]]
    if unknown:
        raise InvalidRequest("Ledgislate forwards only " + ", ".join(sorted(context["supported"]))
                             + "; not " + ", ".join(unknown))
    unsupported = [n for n in names if not context["supported"][n]]
    if unsupported:
        raise UnsupportedCapability(f"{context['git_version']} does not run: "
                                    + ", ".join(unsupported))
    import ledgislate
    runtime = str(Path(ledgislate.__file__).resolve().parents[1])
    absolute_state = os.path.abspath(state)
    manifest, version = ledger.hook_manifest(root)
    install = manifest["installs"].get(directory,
                                       {"scope": context["scope"], "created_directory": False,
                                        "hooks": {}})
    request = _request(args, ledger)
    planned, unchanged, refused = {}, [], []
    for name in names:
        path = os.path.join(directory, name)
        data = ledger.hook_script(name, absolute_state, sys.executable, runtime)
        current = ledger.read_hook(path)
        owned = install["hooks"].get(name)
        if current is None:
            planned[name] = data
        elif owned is not None and _digest(current) == owned["sha256"] == _digest(data):
            unchanged.append(name)
        else:
            line = data.decode().splitlines()[-1]
            refused.append({"hook": name, "path": path,
                            "reason": "edited Ledgislate hook" if owned else "existing hook",
                            "instructions": _instructions(name, line)})
    if refused:
        # Refuse the whole request before writing anything: no partial composition.
        raise Conflict("existing hooks are left untouched: " + "; ".join(
            f"{r['path']} ({r['reason']}); {r['instructions']}" for r in refused))
    installed = []
    for name, data in planned.items():
        # Ownership is recorded before the file exists, so an interrupted install
        # can still be removed: uninstall checks the exact bytes, not the record.
        install["hooks"][name] = {"sha256": _digest(data), "state": "pending",
                                  "request": request}
        manifest["installs"][directory] = install
        version = ledger.save_hook_manifest(root, manifest, version)
        created = ledger.write_hook(os.path.join(directory, name), data)
        install["created_directory"] = install["created_directory"] or created
        install["hooks"][name]["state"] = "installed"
        version = ledger.save_hook_manifest(root, manifest, version)
        installed.append(name)
    return {"hooks_dir": directory, "scope": context["scope"],
            "config_scope": context["config_scope"], "installed": installed,
            "already_installed": unchanged, "request_id": request,
            "note": "cooperative accounting only: --no-verify and uninstrumented paths "
                    "bypass hooks"}


def _uninstall(ledger, root, context, args) -> dict:
    directory = context["hooks_dir"]
    manifest, version = ledger.hook_manifest(root)
    install = manifest["installs"].get(directory)
    if install is None:
        return {"hooks_dir": directory, "removed": [], "left_in_place": [], "missing": []}
    names = list(dict.fromkeys(args.hook)) or sorted(install["hooks"])
    removed, kept, missing = [], [], []
    for name in names:
        owned = install["hooks"].get(name)
        if owned is None:
            continue
        outcome = ledger.remove_hook(os.path.join(directory, name), owned["sha256"])
        {"removed": removed, "edited": kept, "missing": missing}[outcome].append(name)
        del install["hooks"][name]  # An edited file is the person's now.
    if not install["hooks"]:
        del manifest["installs"][directory]
        if install["created_directory"] and Path(directory).is_dir() \
                and not any(Path(directory).iterdir()):
            Path(directory).rmdir()
    ledger.save_hook_manifest(root, manifest, version)
    return {"hooks_dir": directory, "removed": removed, "left_in_place": kept,
            "missing": missing}


def _status(ledger, root, context, args) -> dict:
    directory = context["hooks_dir"]
    manifest, _ = ledger.hook_manifest(root)
    install = manifest["installs"].get(directory, {"hooks": {}})
    rows = []
    for name in sorted(set(install["hooks"]) | set(args.hook)):
        owned = install["hooks"].get(name)
        current = ledger.read_hook(os.path.join(directory, name))
        state = ("absent" if current is None else
                 "foreign" if owned is None else
                 "owned" if _digest(current) == owned["sha256"] else "edited")
        rows.append({"hook": name, "state": state, "recorded": owned is not None})
    return {"hooks_dir": directory, "scope": context["scope"],
            "config_scope": context["config_scope"], "worktree": context["worktree"],
            "git_version": context["git_version"],
            "supported": sorted(n for n, ok in context["supported"].items() if ok),
            "unsupported": sorted(n for n, ok in context["supported"].items() if not ok),
            "hooks": rows,
            "coverage": "cooperative: only commits run with these hooks are seen; "
                        "--no-verify and other tools bypass them"}


def _digest(data: bytes) -> str:
    import hashlib
    return "sha256:" + hashlib.sha256(data).hexdigest()


__all__ = ["run_hooks"]
