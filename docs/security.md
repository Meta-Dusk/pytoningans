# Security Policy

## Supported Versions

As unprofessional as this is, the only versions that are technically "supported" are the latest available ones. This applies to all versions before `1.0.0`—while the currently released versions are downloadable and in a _working_ state, their stability is **not** guaranteed.

I originally forgot to mark early releases as pre-releases (e.g., `v0.x.x-exp`), and since several `0.x.x` versions are already out, I'm keeping the same release cycle for consistency. The app started off as a birthday gift gimmick and has evolved a lot since then, so security fixes are rolled directly into ongoing updates—simply update to the latest version if you want the latest patches and stability!

| Version           | Supported          |
| ----------------- | ------------------ |
| `0.x.x >= 0.8.12` | :white_check_mark: |
| `0.x.x < 0.8.12`  | :x:                |

## Reporting a Vulnerability

Please do **NOT** open a public GitHub issue or submit a public pull request for unpatched security vulnerabilities (such as mod sandbox bypasses, arbitrary code execution, or authentication/database flaws), as doing so exposes the vulnerability before a fix is released.

Instead, report vulnerabilities privately through either of the following channels:

1. **GitHub Private Vulnerability Reporting (Preferred):** Go to the [**Security → Advisories**](https://github.com/Meta-Dusk/pytoningans/security/advisories/new) tab on this repository and click **Report a vulnerability**.
2. **Email:** Send the details directly to <metadusk.dev@gmail.com>.

When submitting a report, please include:

- A clear description of the vulnerability and its potential impact (e.g., mod sandbox escape, auth bypass, or local file access).
- Steps to reproduce or a minimal proof-of-concept mod/script.
- The PyToNingans version and OS you tested on.

### What to Expect

- Depending on the severity, I'll look into patching the issue as soon as possible. If I need help reproducing or resolving it, I'll follow up with you directly through the private advisory or email.
- If you already have a fix in mind, mention it in your private report—GitHub's private advisories include a temporary private fork where we can collaborate on a patch before publishing it to `experimental` and `stable`.
- Once a patch is ready, please follow the standard guidelines in [`CONTRIBUTING.md`](contributing.md) if submitting follow-up improvements.
