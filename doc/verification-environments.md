# Verification environments

Completion records and task notes name the machines that ran verification by
placeholder. This page records the facts those records rely on.

| Placeholder | Facts |
| --- | --- |
| `macos-host-a` | Development host. macOS 26.6.2 (build 25G83), arm64, APFS. CPython 3.14.5 (Clang 21.0.0) and Homebrew Python 3.11.17; Git 2.54.0 (Homebrew) and Apple Git 2.50.1 (Apple Git-155, `/usr/bin/git`); bash 5.3.9, zsh 5.9, fish and Node.js. |
| `linux-vm-a` | Lima virtual machine on `macos-host-a`. Ubuntu 24.04.4, aarch64, Linux 6.8.0-134-generic, ext4, `/bin/sh` is dash. System Python 3.12.3 and CPython 3.11.15 built from python.org source; Git 2.43.0; zsh 5.9, fish 3.7.0 and Node.js 18.19.1, installed for the release rows. |
| `linux-vm-b` | Lima virtual machine on `macos-host-a`. Ubuntu 24.04.4, aarch64, Linux 6.8.0, glibc 2.39. System Python 3.12.3; Git 2.43.0 (`/usr/bin/git`); zsh 5.9, fish 3.7.0 and Node.js 18.19.1, installed for the release rows. |
