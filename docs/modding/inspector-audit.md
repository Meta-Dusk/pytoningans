# Security Audit & AST Sandbox

Because community mods and modpacks can include :simple-python: Python scripts (`pack.py`),
security and sandboxing are critical. PyToNingans provides an automated
**AST (Abstract Syntax Tree) Security Analyzer** and visual **Mod Inspector**.

---

## The Mod Inspector

For any **locally installed** or local workspace mod, you can inspect it inside PyToNingans by clicking the **Inspect** button (for uninstalled community mods, click **GitHub** on the card to review the public source repository before installing):

* **File Hierarchy**: Browse package assets, sprites, audio files, and scripts before extracting.
* **Manifest Viewer**: Review configuration parameters, required engine versions, and authors.
* **Source Code Viewer**: Inspect Python script contents with syntax highlighting.
* **AST Security Audit**: Review automated safety verdicts and audit reports.

---

## AST Security Rules

The AST Security Analyzer statically parses Python code without executing it.
It checks for unsafe operations and assigns one of three safety ratings:

### :material-check: Clean / Passed

No suspicious imports or restricted system calls detected. Safe for execution.

### :fontawesome-solid-warning: Warning

Uses dynamic attribute access (`getattr`, `eval`) or unusual reflection. Permitted, but highlighted for user review.

### :material-block-helper: Prohibited / Blocked

Attempts to import or invoke dangerous system modules:

* `subprocess`, `os.system`, `shutil.rmtree`
* Network sockets (`socket`, raw HTTP callers outside approved clients)
* Direct low-level process memory modification

```mermaid
flowchart TD
    Mod[Community Mod Package] --> Parser[AST Static Analysis]
    Parser --> CheckImports{Dangerous Imports?}
    CheckImports -->|Yes: subprocess, socket, etc.| Block[Flagged as Dangerous / Blocked]
    CheckImports -->|No| CheckCalls{Suspicious Reflection?}
    CheckCalls -->|Yes: eval, exec| Warn[Audit Warning]
    CheckCalls -->|No| Pass[Audit Passed]
```
