# Context: data analysis and research questions

This file summarises the decisions taken so far in the analysis of this project's
experiment, and the reasoning behind them. It is meant to be given to an assistant that
has not seen the project, as the starting point for a discussion about the data analysis
and the research questions. Numbers come from the analysis of the full data set
(1,614 runs) with a warm-up cut of 200 requests.

## 1. The study in brief

The project is a master's course project (parallel and concurrent programming). It asks
how the choice of **concurrency model** and **concurrency primitive** affects a load
tester written in Kotlin on the JVM.

- **Concurrency models (2):** fork-join, master-worker.
- **Concurrency primitives (3):** platform threads, virtual threads, Kotlin coroutines.
- **Pairs (6):** every model combined with every primitive. A "pair" below always means
  one model + one primitive, for example fork-join/coroutines.

The load tester is an **open system**: it issues requests at a fixed target rate without
waiting for earlier responses. The system under test is **mocked**, with a configurable
artificial latency, so that the load tester itself is the object of study.

### Experiment grid

| Factor | Values |
|---|---|
| Pair | 6 (2 models × 3 primitives) |
| Mocked latency | 0, 10, 50 ms |
| Target rate | 1,000, 10,000, 50,000 requests per second |
| CPU cores | 4 (only value run) |
| Run duration | 50 s |
| Runs per configuration | 30 planned |

That gives 54 configurations and 1,614 analysed runs. One configuration
(fork-join/threads, 10 ms, 50,000 req/s) has 24 runs instead of 30.

A **workload** (also called a **context**) below means one combination of mocked latency
and target rate. There are 9, and each contains the six pairs.

### What is measured

| Quantity | How | Unit |
|---|---|---|
| Request start time | `System.nanoTime()` taken just before the request is handed to the executor or launched as a coroutine | ns |
| Start-up latency | time from that moment until the request's thread, virtual thread or coroutine starts running | ns, reported in ms |
| Response time | time of the mocked call, measured inside the request's thread | ns, reported in ms |
| Memory | resident set size (RSS) of the JVM process, sampled twice per second with `ps -o rss=` | reported in MiB |
| Power | PowerJoular 2.0.0, per-process estimate from RAPL package power × the process's share of CPU time, one sample per second | W |
| Energy | sum of the power samples × 1 s | J |

The experiment cannot be re-run, so the analysis has to work with the data as recorded.

## 2. How the research questions changed, and why

### Original questions

1. Do coroutines outperform virtual threads in throughput, for any number of CPU cores?
2. Does fork-join outperform master-worker in throughput?
3. Do virtual threads have higher latency than Kotlin coroutines?

### Why they were dropped

**Throughput does not differ between configurations.** Every configuration reaches its
target rate. Two throughput metrics were computed per run:

- *scheduled ratio*: requests issued inside the 50 s window ÷ (target rate × 50).
- *throughput ratio*: requests whose thread actually started inside the window ÷
  (target rate × 50).

Both have a mean between 0.99989 and 1.00000 in all 54 configurations.

The reason is in the load generator, not in the pairs. The pacer is a **catch-up loop**:
every millisecond it computes how many requests should have been issued by now and
issues all the missing ones at once. Issuing a request only queues work and never blocks.
So falling behind is always recovered, and a pair that cannot keep up does not slow the
pacer down. Throughput is therefore about 1 by construction, and overload can only show
up as start-up latency (time spent waiting to start), not as lost requests.

The original questions also compared one factor at a time (model with the primitive
fixed, or primitive with the model fixed). Comparing the six pairs directly was judged
the more interesting question.

### Current questions

- **RQ1.** What concurrency-model + concurrency-primitive pair has the lowest start-up latency?
- **RQ2.** What concurrency-model + concurrency-primitive pair consumes the most memory?
- **RQ3.** What concurrency-model + concurrency-primitive pair consumes the most energy?

The original hypotheses (H1, H2) were about throughput and were removed. **No new
hypotheses have been written yet.** Throughput is kept only as a validity check ("all
configurations reached the target rate").

## 3. Analysis decisions and their reasons

### One run is the unit of analysis

Each run is first reduced to one value per metric (for example its median start-up
latency). Statistics are then computed over the ~30 per-run values of a configuration.
Individual requests are never used as independent samples in a test, because requests of
the same run are not independent. This follows Georges et al. (2007), "Statistically
rigorous Java performance evaluation". Request-level data is only used to draw
distributions (ECDFs).

### Warm-up

The first 200 requests of each run (the earliest by start time) are left out of the
latency metrics. The cut cannot be applied to power and memory (see limitations), and
is not applied to throughput.

### No assumption of a normal distribution

The first version of the analysis reported the mean with a 95% Student's t confidence
interval. This was dropped because there is no evidence that the per-run values are
normally distributed. The replacements:

- **Description:** median, quartiles, and a 95% confidence interval of the median from
  order statistics (binomial ranks; for 30 runs, the 10th to the 21st smallest value).
  It is exact and distribution-free. Mean and standard deviation are still reported as
  plain descriptive columns.
- **Figures:** box plots of the per-run values (box = quartiles and median, whiskers =
  1.5 × IQR, circles = runs beyond that), instead of bars with error bars.

### Comparing the six pairs

Within each workload and for each metric:

1. **Kruskal-Wallis** test across the six pairs: do they differ at all?
2. **Mann-Whitney U** (two-sided) on all 15 pairings of the six pairs.
3. **Holm** correction over the 15 pairings of that workload and metric.
4. **Vargha-Delaney A12** as the effect size.
5. **Ranking** of the pairs by median. Rank 1 is the answer to the question (lowest
   median for RQ1, highest for RQ2 and RQ3). A pair is said to be "in the first group"
   if it is first or not significantly different from the first (Holm-adjusted p ≥ 0.05).

An earlier version only tested 9 of the 15 pairings (those differing in one factor), so
it could not say which pair was lowest or highest overall.

### Combining all workloads into one answer

Looking at nine workloads separately makes it hard to give one answer per question, and
the workload factors are not the subject of the study. So each question also gets a
combined view.

Raw values cannot simply be pooled: a metric changes far more with the target rate than
with the pair (energy ranges from about 400 J to 2,500 J). Therefore:

- Each run's value is divided by the **typical value of its own workload**, defined as
  the median of the six pairs' medians at that mocked latency and target rate.
- The result is a ratio: 1× is typical for that workload, 2× is twice that.
- The ratios of all nine workloads are pooled, giving about 270 values per pair.
- The same procedure is applied to the pooled ratios: Mann-Whitney U on all 15 pairings,
  Holm correction, ranking by median.

### Headline metric per question

| Question | Headline metric | Secondary |
|---|---|---|
| RQ1 | start-up latency, per-run median (p50) | per-run 99th percentile (p99) |
| RQ2 | mean RSS over the run | peak RSS |
| RQ3 | process energy | mean process power |

Because every run lasts the same time, energy and mean power give the same ranking.

## 4. What the data shows so far

### Combined over all workloads (median of the relative values)

| Pair | RQ1 start-up p50 | RQ2 mean RSS | RQ3 energy |
|---|---|---|---|
| fork-join/threads | 1.42× | 0.88× | **1.17×** |
| master-worker/threads | 1.41× | 0.86× | **1.15×** |
| fork-join/virtual-threads | 0.61× | **1.15×** | 0.98× |
| master-worker/virtual-threads | 0.61× | **1.16×** | 0.98× |
| fork-join/coroutines | **0.57×** | 1.01× | 0.99× |
| master-worker/coroutines | 1.55× | 0.99× | 0.54× |

Bold marks the answer to each question, including pairs tied with the first.

- **RQ1:** fork-join/coroutines has the lowest start-up latency, significantly ahead of
  the two virtual-thread pairs, which are tied with each other. On the p99 metric the
  order changes: the two virtual-thread pairs are first (0.88×), fork-join/coroutines is
  third (0.90×), and master-worker/coroutines is far behind (3.17×).
- **RQ2:** the two virtual-thread pairs use the most memory and are tied. Threads use
  the least.
- **RQ3:** the two thread pairs use the most energy and are tied. master-worker/coroutines
  uses by far the least, about half the typical value.

### Per workload (how often each pair is ranked first, out of 9)

- **RQ1 (p50):** fork-join/coroutines 5, fork-join/virtual-threads 3,
  master-worker/virtual-threads 1. Virtual threads win at 1,000 req/s; fork-join/coroutines
  wins at 50,000 req/s for all three latencies.
- **RQ2:** master-worker/virtual-threads 6, fork-join/virtual-threads 3; usually tied.
- **RQ3:** fork-join/threads 9 of 9.

### The fork-join/coroutines anomaly at 0 ms, 1,000 req/s

RQ1's combined answer hides a strong dependence on the workload. At mocked latency 0 ms
and 1,000 req/s, per-run start-up latency p50 is:

| Pair | Median (ms) | Min – max (ms) |
|---|---|---|
| fork-join/virtual-threads | 0.0034 | 0.0031 – 0.0036 |
| master-worker/virtual-threads | 0.0034 | 0.0032 – 0.0037 |
| master-worker/coroutines | 0.0047 | 0.0027 – 0.0059 |
| fork-join/threads | 0.0207 | 0.0166 – 0.0280 |
| master-worker/threads | 0.0219 | 0.0165 – 0.0365 |
| fork-join/coroutines | 0.0322 | 0.0160 – 0.0442 |

- fork-join/coroutines is the **slowest** pair here, about ten times the virtual-thread
  pairs, although it is the fastest pair at 50,000 req/s (about 0.0013 ms).
- Both coroutine pairs vary most between runs: a factor of 2.8 between the fastest and
  slowest run for fork-join/coroutines, against 1.2 for the virtual-thread pairs.
- In the other eight workloads fork-join/coroutines has a median between 0.0013 and
  0.010 ms. This one workload is the source of its wide box and its outliers in the
  combined RQ1 figure.

**No explanation for this has been established.**

## 5. Known limitations

- **Clock mismatch.** Request timestamps use `System.nanoTime()` (monotonic, no
  wall-clock meaning), while power samples carry Unix seconds and memory samples
  wall-clock `HH:MM:SS`. The two cannot be aligned. Energy, power and memory therefore
  cover the whole monitoring recording, **JVM start-up included**, and the warm-up cut
  cannot be applied to them.
- **Energy is an estimate.** PowerJoular attributes package power to the process by its
  share of CPU time. Only the CPU package domain is covered; DRAM is not.
- **Start-up + response is a lower bound on end-to-end latency.** The delay between a
  request's thread starting and its first timestamp is not measured.
- **RSS is not heap in use.** It is resident physical memory; the JVM rarely returns
  touched pages, so RSS tends to rise and plateau. Heap was fixed at 4,096 MB and not
  pre-touched.
- **Start time is the issue time, not the ideal schedule time.** If the pacer itself is
  late, that lateness is not part of the measured start-up latency.
- **Unit caveats.** The `ps` manual says RSS is "in kilobytes" without saying 1,000 or
  1,024 bytes; MiB assumes 1,024. PowerJoular's documentation states watts explicitly
  for its ring-buffer output, and only implies it for the CSV columns that were used.
- **One configuration is short.** fork-join/threads at 10 ms and 50,000 req/s has 24
  runs, not 30.
- **Only 4 cores were run.** The number of cores, part of the original design, is not a
  factor in the data.

## 6. Open questions worth discussing

1. **Is the combined test sound?** Pooling ratios from nine workloads treats about 270
   values per pair as one sample. The values are independent runs, but they come from
   nine different distributions. Alternatives: a Friedman test with workloads as blocks
   (only 9 blocks), a stratified test such as van Elteren, or a model with pair, latency
   and rate as factors.
2. **Rank the six pairs, or model the two factors?** The questions ask about pairs, but
   the results suggest structure: memory and energy seem driven mostly by the primitive,
   while master-worker/coroutines and fork-join/coroutines differ sharply. A factorial
   view (model × primitive, with interaction) might describe this better.
3. **Is p50 the right headline for RQ1?** The answer changes between p50 and p99. Tail
   latency may matter more for a load tester.
4. **How should RQ1 be answered when the winner depends on the rate?** One combined
   answer, an answer per target rate, or "it depends" with the per-workload figures?
5. **What explains the coroutine spread at 0 ms and 1,000 req/s?** Candidates to
   examine: dispatcher behaviour at low load, JIT warm-up, the 1 ms pacing interval,
   the order in which runs were executed.
6. **Are "most memory" and "most energy" the intended directions?** RQ1 asks for the
   best pair (lowest), RQ2 and RQ3 for the worst (most). The rankings contain both ends.
7. **Does including JVM start-up bias RQ2 and RQ3?** It affects all pairs, but possibly
   not equally.
8. **Energy per request versus total energy.** All runs issue the same number of
   requests at a given rate, so within a workload the two rank identically; across
   workloads they do not.
9. **Hypotheses.** None are stated for the new questions.

## 7. Where things are

| Path | Content |
|---|---|
| `scripts/generate-data-report.py` | entry point; writes all tables and figures |
| `scripts/data_report/` | the analysis package; its `__init__.py` holds the definitions and threats to validity |
| `scripts/data_report/metrics.py` | catalogue of metrics and the research questions |
| `scripts/data_report/summaries.py` | all statistics described in section 3 |
| `docs/finalReport/main.tex` | the report; its Goals paragraph states the current questions |

Output, per warm-up cut, under `<output>/warmup-200req/`:

| File | Content |
|---|---|
| `tables/runs.csv` | one row per run, every metric |
| `tables/config_summary.csv` | median, quartiles, median interval, mean, std per configuration and metric |
| `tables/comparisons.csv` | all 15 pairings per workload and metric: U, p, Holm p, A12 |
| `tables/omnibus_kruskal_wallis.csv` | Kruskal-Wallis per workload and metric |
| `tables/rq1_startup_latency.csv`, `rq2_memory.csv`, `rq3_energy.csv` | ranking of the pairs per workload |
| `tables/rq_summary.csv` | how often each pair is first, per question |
| `tables/rq_overall.csv` | ranking over all workloads combined |
| `figures/rq*_overall.svg` | main figure per question: all workloads combined |
| `figures/rq*.svg` | the same per workload, with the answer marked |
| `figures/rq1_startup_latency_0ms_1000rps.svg` | the single workload discussed in section 4 |
| `figures/<metric>.svg`, `ecdf_*.svg`, `methods_*.svg` | per-metric box plots, request-level ECDFs, per-method response times |
