# Method

Reference date for status checks: 2026-12-31. A policy is `Active` only if
its end date is on or after the reference date, `Expired` only if before it;
`Cancelled` is exempt from the date rule. Product codes must match exactly
`Auto`, `Home`, or `Health` — case and trailing-space variants are flagged
as inconsistent rather than silently cleaned, because silent cleaning hides
source-system problems from governance reporting. Duplicate policy IDs flag
both copies so neither is trusted until deduplication decides which survives.
