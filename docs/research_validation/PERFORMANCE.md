# Bounded performance measurements

Run from the repository root with:

```sh
python3 -m tools.research_validation.benchmark
```

The default run measures descriptive statistics over 10,000 synthetic values
and a seeded 40-vs-40 label permutation comparison with 500 resamples. It runs
each workload three times, records individual and median wall time, peak
`tracemalloc` memory, Python/platform, and deterministic output agreement. The
permutation work is bounded to 40,000 group slots per run. Results are local
microbenchmarks, not portable service-level objectives.
