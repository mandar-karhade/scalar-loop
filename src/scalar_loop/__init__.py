"""scalar-loop: deterministic autonomous iteration with structural guarantees.

Unlike prompt-only autoresearch skills, scalar-loop enforces three invariants
in Python code, not in agent instructions:

1. Harness integrity - sealed files are SHA-256 pinned; any agent tampering
   is detected before a metric value is trusted.
2. Precondition gate - the loop refuses to start unless the problem shape
   is compatible with autonomous iteration (mechanical metric, bounded scope,
   fast verify, clean git).
3. Scope enforcement - commits that touch files outside the declared scope
   are rejected at commit time, not requested politely in a prompt.

The agent (Claude Code, or any adapter) is responsible only for proposing
edits. Everything else - verify, guard, commit, revert, detect plateau,
summarize - is deterministic Python.
"""

__version__ = "0.1.0"
__all__ = ["__version__"]
