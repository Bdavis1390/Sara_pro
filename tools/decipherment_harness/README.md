# Decipherment Corpus Diagnostics v1

Dependency-free, deterministic structural metrics and null-model generators
for bounded corpus analysis. The tools do not infer meanings, translate a
corpus, or establish a decipherment.

Run from the repository root:

```sh
python3 -m unittest tools.decipherment_harness.test_harness
python3 tools/decipherment_harness/run.py tools/decipherment_harness/example.json
```

The package uses Python 3.10 or later and only the standard library.

The library provides whitespace tokenization that preserves token characters,
unigram and first-order conditional entropy, n-gram counts, positional-bin
profiles, repetition summaries, deterministic shuffling, circular
first-order Markov surrogates, and metric difference vectors. Seeded null
models preserve sequence length; shuffled surrogates preserve the unigram
inventory and frequencies. The circular Markov model estimates transitions
from adjacent pairs plus a last-to-first wraparound pair.

Contamination metadata follows the C0-C4 classes in issue #381. It is
self-reported and structurally checked; it cannot establish that a target
translation was not encountered during model training. C2-C4 are never
reported as blind decipherment. Every report says semantic decipherment is
not established by these statistics.

Resource bounds are 1,000,000 characters per tokenized text input, 100,000
tokens per corpus, n-gram order 16, 100 position bins, 1,000 replicates, and
1,000,000 generated token slots per null-model batch.
Conditional entropy is calculated from observed adjacent pairs; Markov
surrogates use circular transitions to ensure every state has an outgoing
edge. Statistical significance, p-values, correction across candidate
hypotheses, corpus authenticity, segmentation validity, and semantic
correctness are outside this module.
