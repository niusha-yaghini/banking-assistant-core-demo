# M16 v4: installment presentation and continuation budget recovery

Baseline: M15 plus the cumulative M16 routing, expansion, and Mock OTP/Jalali packages.

## Changes

- A final `query_and_present` installment table/list/auto response adds the `loan` relation and `loan.alias` projection before normal semantic validation. The label is `نام وام`. Loan labels are returned by the existing authorized join, not generated from IDs or model prose. Explicit chart projections and intermediate reads remain unchanged. The default table projection uses toman, due date, and status; explicit projections retain their fields.
- Hybrid workflow continuation retries an over-budget context with optional hints removed and, if necessary, with an unused, not explicitly discovered eager terminal wrapper removed from the current discovery selection. The wrapper remains in the authorized catalog and can be rediscovered. A compact directory remains in use for the rest of the run after eviction. The full stored observations, native role groups, current request, policy, and context byte budget are not removed or relaxed. Context fitting uses a copy for continuation retries so a failed fit does not destructively trim previews.
- Inference traces identify `m16-v4-installments-context` and record `budget_evicted_workflows` when an optional wrapper was removed.

## Evidence and limitations

The supplied December 9 conversation traces show `m16-v2-workflow-routing` (not the expansion/OTP release), read-only mode, and four initial inference failures at approximately 100 seconds, before any banking tool ran. That establishes a deadline failure, not a definite unsupported-intent classification or the reason for Ollama slowness. No provider timeout has been increased here.

The second trace's initial batch was two continued queries (accounts/installments) and discovery of `calculate_and_present`; the next inference was blocked by the application's UTF-8 byte budget. The regression reproduces that first batch on the latest source at 16,384 context / 2,048 output, then verifies the second inference is reachable, the unused aggregate wrapper is discoverable again, and all three observations remain recorded. It does not claim the natural-language affordability question is answered or that all future context overflow cases are impossible.

The previous package still handles Gregorian ISO in storage/API and Jalali in supported presentation. Converting Persian natural-language month expressions into exact periods (e.g. Aban versus Azar) and full-period cashflow analytics need dedicated deterministic workflows and coverage-aware handling. This patch does not add those workflows or change the limited transaction sample. It does not authorize or execute payments for affordability questions. The previous OTP migration remains required for financial execution; no new migration is introduced here.

Real Ollama and PostgreSQL are not validated by the controlled-provider regression. The cumulative patch can be extracted over M15 or any M16 patch version; it includes migration 0005 and prior M16 files. Stop backend, apply, run migrations as needed, restart from the intended repo, check health and a new trace's marker.
