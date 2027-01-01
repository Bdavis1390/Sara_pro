# Known limitations

- Three external research adapters target exact open PR commits and remain
  unavailable on current `main`; `symbolic_graph` from merged PR #567 is
  present. The RVP integration check still requires the three pending modules
  to be available together with the pinned symbolic graph snapshot.
- Adapter execution has timeout and input/output size bounds, but no portable
  operating-system memory quota. Adapter-specific internal limits remain
  necessary.
- Timestamps and provenance references are self-reported. The pipeline cannot
  authenticate a registration service, dataset owner, source, or human reviewer.
- The initial statistical helpers are small implementations with targeted
  hand-calculated tests; they are not a replacement for a domain-appropriate,
  independently reviewed analysis plan.
- Bootstrap intervals assume iid observations. Cohen's d assumes independent
  groups. The two-sided empirical test is centered at zero.
- Result comparison is exact structural comparison plus predeclared absolute
  numeric tolerances. It does not normalize units, estimate uncertainty, or
  establish scientific equivalence.
- Environment differences are reported; dependency and platform reproducibility
  still require review.
- The public reproduction package uses synthetic values only and is prepared
  locally. No external tester has been contacted, and no external reproduction
  result exists.
- Current claim state is never automatically raised above `HYPOTHESIS`.
