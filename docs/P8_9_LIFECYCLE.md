# P8.9 source-only lifecycle hardening

Previous d7aec2c focused/modern desktop and dense Cell tests passed at the time of review; full regression and real SCI remained in progress. P8.6 embedded Free-Svg object completeness remains unaccepted; default Cell Precision 64 retained.

Changes: invalidate trace output as soon as cleanup begins; retain live worker files and surface actionable error if force-stop cannot complete; allow cleanup retry without publishing stale output. Verify imported source digest before trace and before preview; do not claim continuous filesystem monitoring or immunity to transient changes between checks. Preserve raw source. Add actual repeated start/finish/cancel/cleanup tests and simulated locked-directory retry, plus GUI source-change regression.

No EXE or installer build, no new runtime dependency, no change to vector precision. Exact-head CI and long-duration process RSS profiling remain pending. Do not present these lifecycle assertions as proof of zero memory leaks.
