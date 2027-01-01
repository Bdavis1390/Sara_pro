# Validation protocol

1. Create and review the manifest before measurements; freeze module pins,
   parameters, seeds, planned alternatives, statistical tests, failure criteria,
   output definitions, and comparison tolerances.
2. Record public-synthetic input paths and SHA-256 digests. Do not put secrets,
   private research, personal contact details, or proprietary data in a public
   manifest.
3. Validate with `--dry-run`, then execute offline. Preserve every module's
   `PASS`, `FAIL`, `UNAVAILABLE`, `INCOMPATIBLE_VERSION`, or `INTERRUPTED`
   status and its warnings.
4. Keep deterministic results separate from execution metadata. A post-hoc
   registration or unplanned alternative is marked exploratory, not treated as
   preregistered evidence.
5. Compare independent outputs only after checking exact input digests and
   module pins. Tolerances must be declared before comparison and must match in
   both reports.
6. Have a human reviewer inspect provenance, contradictory results, uncertainty,
   controls, and limitations. No automated event changes a claim state.

## Statistical definitions and limits

- Sample variance uses denominator `n-1`; undefined for a singleton.
- Monte Carlo empirical p-values use inclusive ties and
  `(number_at_least_as_extreme + 1)/(resamples + 1)`, so finite resampling
  never reports zero. The two-sided helper is centered on zero.
- Monte Carlo label permutation is seeded, includes tied permutations, and uses
  the same finite-resampling correction; exchangeability under the null is
  required.
- Cohen's d uses pooled sample variance and assumes independent groups.
- Percentile bootstrap confidence intervals use seeded resampling with
  replacement and assume iid observations; they are not used for dependent
  series without an appropriate sampling design.
- Bonferroni and Benjamini-Hochberg return adjusted p-values. BH controls FDR
  under independence and common positive-dependence conditions; arbitrary
  dependence requires a different justified method.
- Sensitivity ranges report observed min/max/range only; they do not establish
  robustness outside the supplied scenarios.

Statistical significance is not causation. Structural resemblance is not
decipherment. Internal code execution is not external scientific validation.
