# Security policy

Nia is a safety layer, so its own security matters: rules, evidence logs and keys must not be tampered with.
Nia is simulation-stage software and **not** a certified safety function.

## Reporting a vulnerability

Please report privately, not in a public issue: see https://openwist.com/security or email support@openwist.com
with the subject "Nia security". Include what you found, how to reproduce it, and the version (`nia --version`).

We aim to acknowledge reports within 7 days and to tell you what we will do within 30 days. Please give us
reasonable time to fix before publishing, and only test against systems you own.

## Scope

In scope: rule and profile loading (including malformed or duplicate-key files), the evidence log and its
verification, key handling, the command-line tools, and any wire protocol added later.
Out of scope: third-party software (for example Meta Motivo), and findings that need physical access to a machine.

## Supported versions

Only the latest release is supported while the project is pre-1.0.

## Our own checks

Tamper tests on logs, fuzzing of loaders, a written threat model, signed releases and a software bill of materials
are on the public roadmap (NIA_ROADMAP.md, gates G1 and G3).
