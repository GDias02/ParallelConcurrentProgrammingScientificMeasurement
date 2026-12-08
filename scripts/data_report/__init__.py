"""Statistical analysis and SVG figures for the JVM concurrency load-tester experiment.

Reads the processed SQLite database written by ``post_experiment_data_processing.py``
(tables ``runs``, ``request_response_metrics``, ``power_metrics``,
``process_power_metrics`` and ``memory_consumption``) and writes CSV tables and SVG
figures, once for every ``--warmup-requests`` value.

Warm-up: the first N requests of each run (the N earliest by scheduled time, default 200)
are left out of the latency metrics (startup, response, end-to-end, per-method, ECDFs).
Throughput, power and memory always describe the whole run: throughput is the number of
requests made divided by the theoretical number, rps x duration.

Where things are (each module only imports from the ones above it)
  model.py      dataclasses, array aliases and unit constants shared by everything
  metrics.py    the catalogue of metrics: label, unit, compared or not, plotted or not
  database.py   SQLite access: indexes, each run's block of rows, loading one run
  analysis.py   one run -> RunResult; every metric definition lives here
  pipeline.py   process pool over all runs, and the on-disk cache
  summaries.py  per-configuration statistics, comparisons and research-question rankings
  tables.py     CSV rows and the CSV writer
  figures.py    all matplotlib code
  cli.py        command line arguments

Flow: generate-data-report.py main -> database (locate runs) -> pipeline (analysis per run, cached)
      -> summaries -> tables + figures.

Memory model (the database is ~90 GB): request rows are never loaded all at once.
Each run (at most rps x duration = 2.5 M rows) is read on its own, reduced to a small
``RunResult`` (scalars, log-binned latency histograms) and discarded.
Results are cached on disk, so a second invocation only re-plots.

Finding a run's rows without an index: post_experiment_data_processing.py inserts each
run's requests in one executemany into an append-only table, so every run occupies one
contiguous block of rowids. ``find_row_ranges`` locates each block with a few thousand
rowid lookups (seconds, read-only, no sort), and runs are then read by rowid range. An
index on request_response_metrics(run_id) would cost a full sort of ~1.6e9 rows and
~30-50 GB of disk; it is only built with --create-index, and used if it already exists.
If the contiguity assumption is ever violated the script stops and says so.

Unit of analysis: one run. Requests are summarised per run first; statistics compare
the 30 per-run values of each configuration (Georges et al., 2007). Request-level data
is only used for distributions (ECDFs), never as independent samples in a test.

Statistics: nothing assumes a normal distribution. A configuration is described by the
median, quartiles and an order-statistic 95% confidence interval of the median, and
drawn as a box plot of its per-run values. Within each context (mocked latency, target
rate, cores) the six model + primitive pairs are compared with Kruskal-Wallis, then with
Mann-Whitney U on all 15 pairings (Holm-adjusted per context and metric, Vargha-Delaney
A12 as effect size).

Research questions (``RESEARCH_QUESTIONS`` in metrics.py; tables rq*.csv, rq_summary.csv)
  RQ1 which model + primitive pair has the lowest start-up latency   startup_p50_ms
  RQ2 which model + primitive pair consumes the most memory          rss_mean_mib
  RQ3 which model + primitive pair consumes the most energy          process_energy_j
Each question's table ranks the pairs by median within every context; a pair is "in the
first group" when it is first or not significantly different from the first.
The main figure of each question (rq*_overall.svg, table rq_overall.csv) combines every
mocked latency and target rate: each run's value is divided by the typical value of its
own latency and rate combination (the median of the six pairs' medians there) and the
ratios are pooled, one box per pair. The rq*.svg figures show the same per context.
Throughput is kept as a validity check: every configuration reaches its target rate.

Definitions
  scheduled time   request_response_metrics.start_time (ns)
  dispatch time    start_time + thread_startup_latency (when the request thread launched)
  startup latency  thread_startup_latency (launch delay of the primitive)
  response time    response_time (measured inside the request thread)
  end-to-end (lb)  startup latency + response time; a lower bound, as the delay between
                   launching the request thread and its first instruction is not measured
  process power    PowerJoular 2 per-PID estimate: package RAPL power x PID CPU share

Threats to validity (mention these in the report; search the code for "TTV")
  TTV-1 Clock mismatch. runs.start_time and request start_time use System.nanoTime
        (monotonic, no wall-clock meaning), while power samples carry Unix seconds and
        memory samples HH:MM:SS. The two cannot be aligned, so power and memory are
        timed from their first sample (~JVM launch). Consequence: energy, power and RSS
        cover the whole monitoring recording, JVM start-up included; the request-count
        warm-up cut cannot be applied to them (N requests span well under one sample).
        Suggested wording: "Power and memory samples carry wall-clock timestamps while
        request timestamps use a monotonic clock, so these metrics cover the whole
        monitoring recording, JVM start-up included, and no warm-up cut is applied."
        The experiment cannot be re-run. Possible mitigation if needed: estimate the
        first request from the jump in process CPU usage (an estimate; state it as such).
  TTV-2 Process energy is an estimate, not a measurement: PowerJoular 2 attributes
        package power to the PID by its share of CPU time. Package domain only (cores,
        caches, memory controller); DRAM is not included. Rows of -1 (PID unreadable)
        are dropped.
  TTV-3 Startup + response is a lower bound on end-to-end latency: the delay between
        launching the request thread and its t0 = time() is not measured.
  TTV-4 RSS is resident physical memory, not heap in use. The JVM rarely returns touched
        pages, so RSS tends to rise and plateau; heap is not pre-touched (no
        -XX:+AlwaysPreTouch). Memory samples have 1 s timestamp resolution (2 per second).
"""
