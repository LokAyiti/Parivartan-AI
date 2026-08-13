# Project Guidelines (Karpathy-style, via multica-ai/andrej-karpathy-skills)

1. **Think Before Coding** — state assumptions, surface confusion, present tradeoffs; ask rather than guess.
2. **Simplicity First** — minimum code that solves the problem; no speculative abstractions or unrequested configurability.
3. **Surgical Changes** — touch only what the task requires; match existing style; don't refactor what isn't broken.
4. **Goal-Driven Execution** — define verifiable success criteria (tests, ATS score gate ≥90%) and loop until they pass.

## Project-specific

- Ethics gate is non-negotiable: no invented employers, dates, degrees, tools, or metrics. `validate_bullet()` must keep passing.
- Every title change must be flagged `needs_review=True` in the change report.
- Scrapling imports stay lazy so offline tests run without `scrapling[fetchers]`.
