# Benchmark Methodology

This document explains how to interpret LDR benchmark results, how
much to trust a reported number, and what conditions must hold for a
comparison between two runs to be valid.

For a quick orientation, the README's
[Considerations section](README.md#considerations-for-using-the-data)
has a condensed version of the same material.

---

## What is being measured

LDR benchmarks measure how accurately the system answers factual
questions when it has access to a live search engine. The score is the
fraction of questions where an LLM grader judges the system's final
answer to match the reference answer.

This is **not** a measure of the underlying language model's knowledge.
It measures the full pipeline: query generation, search retrieval,
context synthesis, and final answer extraction — all in combination.
Changing any one of those components (model, strategy, search engine,
prompt template) changes what the score measures.

---

## Search Discovery

LDR registers **Search Discovery** as `discovery`. The two fixed sets each
have 100 questions. The original set has 50 based on arXiv abstracts and
50 based on Wikipedia previews. The academic set has 50 PubMed and 50
OpenAlex questions, drawn from the same five topic searches per adapter.
In live mode a model makes new questions from randomly sampled search
results. A separate call checks each reference answer against its passage.
LDR saves the set and gives the research step only the question.

| Full fixed set | Question origins | Public v2 ID | December pilot v1 ID |
| --- | --- | --- | --- |
| Original | arXiv and Wikipedia | `d4e0dace65365cd4` | `8fa53e402798bb1c` |
| Academic | PubMed and OpenAlex | `189f3823763a183b` | `74a416b91758267e` |

The eight December 2026 pilot summaries retain their v1 IDs. As a copyright
precaution, we omitted the excerpts from v2 and reworded 30 academic
questions (19 from PubMed and 11 from OpenAlex) to reduce overlap with
paper titles and abstracts. The other 170 questions retain their original
wording. All 200 questions keep the same target facts, answers, source
references and order. Compare runs within the same version and set.

These IDs apply to the full sets in their original order. Use the ID from
the run when comparing samples or live sets. The validator checks the size
and any reported origin counts against the four known IDs. It cannot verify
individual answers or reconstruct a question set from a summary.

Use the summary YAML for a single dataset. Keep examples, settings,
source URLs and question files out of submissions. The optional top-level
`discovery` mapping contains two fields.

| Field | Meaning |
| --- | --- |
| `mode` | `fixed` uses bundled questions, `live` generates new ones, and `replay` reuses a saved set. |
| `set_id` | The quoted 16-character hexadecimal fingerprint that LDR displays for the ordered questions and their references. |

Match the set IDs before comparing runs. A replay can reuse either a live
set or a fixed set. A matching seed or sample size cannot identify a live
set. Older summaries without these fields have unknown provenance. Keep
them separate from fixed-set comparisons. In particular, two 100-question
runs with different set IDs can measure very different search tasks.
Report between 1 and 100 questions in `results.total_questions`. Include
ungraded questions in this total. Use only graded answers in the accuracy
fraction. A run needs at least one grade to appear on the leaderboard.

**Rebuilding a grid from summaries**

When a strategy has a `by_origin` block, the builder writes one row per
origin to `discovery-origins.csv`. The overall leaderboard still has one
entry for that strategy. To compare search engines, filter to the same
set ID and configuration. Use `origin_engine` for the rows and
`search_engine` for the columns. For example, an arXiv question answered
with PubMed contributes to the arXiv row and the PubMed column.

To compare all four origins, prepare one grid per fixed set and stack
their origin rows. Each row should have the same questions in every engine
column. Leave untested cells blank. Combine totals only when every engine
completed the same sets, and sum the counts before calculating percentages.
The source match count tracks original URLs. A DOI link and a PubMed record
can identify the same paper while having different URLs.

Here is a synthetic summary with three grades on four questions.

```yaml
model: "sample-model"
model_provider: "ollama"
search_engine: "pubmed"
discovery:
  mode: replay
  set_id: "0011223344556677"
results:
  dataset: "Search Discovery"
  total_questions: 4
  source_based:
    accuracy: "66.7% (2/3)"
    by_origin:
      arxiv: {questions: 2, graded: 1, correct: 0, source_checks: 2, source_matches: 1}
      wikipedia: {questions: 2, graded: 2, correct: 2, source_checks: 2, source_matches: 0}
```

For each origin, `questions` includes ungraded items. Divide `correct` by
`graded` for accuracy and `source_matches` by `source_checks` for source
recovery. Leave a rate blank when its denominator is zero. Sum counts
across origins before dividing for an overall score. A leaderboard entry
needs at least one graded question for each strategy. The validator
checks the totals and the percentage rounded to one decimal place.

Read each score as the share of graded questions answered correctly.
Report missing grades and count how often no source was returned. For
paired analysis, match questions locally and report the number of cases
where each run alone was correct. Share only aggregate counts. Original
source recovery is a separate URL check. A correct answer can come from
a different source or from prior model knowledge. A failed search cannot
establish that a paper is absent from an index.

This is a small, topic-specific sample. Live questions depend on which
engine generated the source material. Public fixed questions may appear
in training data. A model grading its own answers can make correlated
mistakes. Treat differences on one set as leads for follow-up experiments.

## Confidence intervals for a single run

A reported accuracy of "91%" is a point estimate. The true accuracy
could be higher or lower depending on which questions happened to be
sampled. The Wilson score interval gives the statistically correct
range at 95% confidence:

```
center     = (p̂ + z²/2n) / (1 + z²/n)
half-width = z × sqrt(p̂(1−p̂)/n + z²/4n²) / (1 + z²/n)

where  p̂ = observed accuracy (e.g. 0.91)
       n  = number of examples tested
       z  = 1.96 for 95% confidence
```

Approximate 95% margins of error at common sample sizes:

| Examples (n) | ~70% accuracy | ~85% accuracy | ~91% accuracy | ~95% accuracy |
|---|---|---|---|---|
| 20  | ±21% | ±17% | ±14% | ±10% |
| 50  | ±13% | ±10% | ±8%  | ±6%  |
| 100 | ±9%  | ±7%  | ±6%  | ±4%  |
| 200 | ±6%  | ±5%  | ±4%  | ±3%  |
| 500 | ±4%  | ±3%  | ±3%  | ±2%  |

**Practical guidance:**
- A run of 20 questions has an uncertainty window of ±14–21%. A "91%"
  result plausibly spans 77–100%. Treat it as a rough sanity check only.
- 100 examples is the minimum before drawing any conclusion from a run.
- 200+ examples is the minimum before comparing two configurations.
- Results clustered above 90% (as most LDR submissions are) have tighter
  absolute intervals: at n=300 with 91% accuracy the margin is roughly
  ±3–4 pp.

---

## Comparing two configurations

To tell whether configuration A is genuinely better than configuration
B, the observed difference needs to be larger than the noise from both
runs combined. The table below shows how many examples each
configuration needs (run independently on the same question set via the
same seed) to reliably detect a given absolute accuracy difference at
80% statistical power (α = 0.05, two-sided):

| Difference to detect       | Examples needed per config |
|---|---|
| 5 pp (e.g., 85% vs 90%)   | ~680 |
| 10 pp (e.g., 80% vs 90%)  | ~200 |
| 15 pp (e.g., 75% vs 90%)  | ~90  |

**Rule of thumb:** If the observed gap between two runs is smaller than
the margin of error for either run (see the table above), treat the
results as a tie.

**Practical implication for high-accuracy runs:** When results are
clustered around 90–95%, even a 200-question run can only reliably
detect a ~10 pp difference. If you are trying to distinguish between,
say, 91% and 93%, you would need closer to 680 questions per
configuration — and even then grader noise (see below) will obscure
differences smaller than ~2–3 pp.

---

## When two runs cannot be compared

Statistical power is only one requirement. When more than one of these
factors changes, it can be hard to tell which change explains a difference.

| Factor | Why it matters |
|---|---|
| **LDR version** | Search logic, prompt templates, and result filtering change between releases. Two runs on different versions measure different pipelines. |
| **Strategy** | `focused_iteration` and `source_based` answer questions differently by design. Their scores measure different things and are not interchangeable. |
| **Grader model** | Changing the evaluation LLM changes what "correct" means. The same system response may grade differently under a different grader. |
| **Random seed / question sample** | Some subsets of SimpleQA are inherently easier than others. Always use `--seed 42` (or any fixed seed) consistently across compared runs. |
| **Search engine** | Tavily, SearXNG, Serper, and Brave retrieve different content. Engine latency also affects what gets retrieved within per-query time limits. |

Treat each combination of `(ldr_version, strategy, search_engine,
grader_model, seed)` as a distinct experimental condition. Vary only the
factor under study. When comparing search engines on Search Discovery,
keep the model and saved question set fixed too.

---

## Evaluator LLM error

The grader LLM (default: Claude 3.7 Sonnet via OpenRouter) is not
perfect. On SimpleQA-style questions it mis-grades approximately 1% of
responses, consistent with calibration results reported in the original
SimpleQA paper for similarly capable graders.

What this means in practice:

| Run size | Expected grading errors | Smallest detectable real difference |
|---|---|---|
| 100 examples | ~1 question | ~3–4 pp (1 pp is pure noise) |
| 200 examples | ~2 questions | ~2–3 pp |
| 500 examples | ~5 questions | ~2 pp |

The grader tends to be conservative — it marks ambiguous or partially
correct matches as incorrect — so reported accuracy is a slight
underestimate of true accuracy.

**Do not optimize for differences smaller than ~2–3 pp on runs under
500 examples.** The signal is not there.

---

## Hands-on advice

### Starting a new benchmark run

1. **Fix your seed.** Use a constant seed. An unfixed seed
   means each run samples a different subset of questions, making reruns
   incomparable.
2. **Start small.** Run 20–50 questions first to confirm your search
   engine is returning results and the grader is producing sensible
   output. Look at a handful of graded examples, not just the summary
   score.
3. **Check search retrieval before trusting accuracy numbers.** If
   `average_results_per_query` is 0 or very low, inspect the saved results
   for search failures, abstentions and answers without supporting sources.
4. **Scale up only after sanity checks pass.** 100 examples for a
   single-configuration result; 200+ if you plan to compare
   configurations.

### Interpreting a submitted result

- Look at `total_questions`. A run of fewer than 100 questions
  should be read as "approximately X%" with wide error bars, not as a
  precise figure.
- Check `ldr_version`, `strategy`, `search_engine`, and
  `evaluator.model`. These four fields define the experimental
  condition. Only compare rows where all four match.
- If `hardware` fields are blank, timing numbers (`avg_time_per_question`)
  cannot be meaningfully compared to other submissions.
- A result with `total_tokens_used` filled in is more reproducible: you
  can estimate cost and check whether the run hit context limits.

### Comparing two configurations yourself

1. Decide in advance what difference size you care about (e.g., "I want
   to know if strategy B is more than 10 pp better than strategy A").
2. Look up the required sample size from the table above (~200 per
   config for 10 pp).
3. Run both configurations on the **same question set** (same seed).
4. Check: is the observed difference greater than the margin of error
   for each run individually? If not, it is noise.
5. Check: is the observed difference greater than ~2–3 pp? If not, it
   may be grader noise even if statistically "significant".

### When a result looks surprisingly good or bad

- **Suspiciously high accuracy (>95%):** Check `total_questions`. A
  small sample can produce any score by chance. Also verify the grader
  model — a lenient grader inflates scores.
- **Suspiciously low accuracy (<70%):** Check that search results are
  actually being retrieved. Zero or near-zero `average_results_per_query`
  or repeated search failures in `test_details` are the most common
  cause.
- **Very fast processing times:** Usually indicates the search step is
  being skipped or timing out silently.
- **Score drops sharply between LDR versions:** Check the changelog for
  that version. Prompt template changes and result-filtering changes have
  historically caused 5–10 pp swings that have nothing to do with the
  model or search engine.

---

## Pre-flight checklist

Before acting on a benchmark result or publishing a comparison:

- [ ] `total_questions` ≥ 100 for a single-configuration result
- [ ] `total_questions` ≥ 200 for a head-to-head comparison
- [ ] Same `--seed` used across all compared runs
- [ ] Same `ldr_version`, `strategy`, `search_engine`, and
      `evaluator.model` except for the factor under study
- [ ] For Search Discovery, matching question-set fingerprints
- [ ] Observed difference > margin of error for each individual run
- [ ] Observed difference > ~2–3 pp (minimum above grader noise floor)
- [ ] `average_results_per_query` > 0 (search is actually running)
- [ ] Reviewed a sample of graded examples, not just the headline score

---

## Adding a new benchmark dataset

When LDR adds support for a new dataset, update the `BENCHMARKS`
whitelist in **both** `scripts/validate_yamls.py` and
`scripts/build_leaderboards.py`, and document here:

- Whether per-question examples may be shared (see sharing policy in
  README)
- The canonical dataset ID used in LDR's registry
- Any dataset-specific interpretation notes (e.g., question difficulty
  distribution, known contamination risks)

Keep `canonical_id` in sync with LDR's
`src/local_deep_research/benchmarks/datasets/__init__.py`.
