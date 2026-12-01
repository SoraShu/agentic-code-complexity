# Judge predictions and baselines

`pro-zero-shot.jsonl` contains the 731 saved Claude Opus 4.7 predictions from the shared early three-step rubric. The Judge receives task/source context, the reference patch and evaluation-test information. Pro targets are in `../../targets/pro.json`. The 15 predictions lacking source context remain included. Verified zero-/20-shot predictions are held in the private archive.

The shared rubric is reconstructed from historical source and run records;
complete per-call prompts are unavailable. See `../../../packages/judge/README.md`
for the early and released message layouts and response reuse. The saved scores
are not outputs from a new execution of the released wrapper.

`scripts/verify_results.py` also evaluates a constant probability of 0.50 on the
same 731 targets and uses `../../targets/pro-complete-traceable.json` for the
nine-report sensitivity on the fixed 381-task complete-coverage subset. Constant
predictions have undefined Pearson/Spearman correlation, represented as JSON null.

## Compare the Judge with simple baselines

[`baselines.json`](baselines.json) contains aggregate results. From the repository
root, use the original benchmark JSONL files obtained with the
[task export instructions](../../README.md#obtain-benchmark-tasks).

```bash
uv run scripts/compare_judge_baselines.py --pro-records work/benchmark-records/pro-v1.jsonl
```

This reproduces the Pro section using public inputs. To reproduce both datasets,
also pass `--verified-records work/benchmark-records/verified.jsonl --private-workspace work/full`
after preparing the [authorized Verified workspace](../../../README.md#recompute-saved-results).
The script joins records by task ID and writes aggregate JSON to standard output.

- Ranking uses observed difficulty (one minus the Boolean-outcome success rate).
  Size baselines count added hunk lines in the full reference patch and Unicode
  characters in the full test patch. For partial Spearman correlations, regress
  both sets of average ranks on an intercept and the ranks of the controls,
  then correlate the residuals. The first adjustment uses total added plus
  deleted reference lines. The second also includes test-patch length. The Verified
  XGBoost correlation uses one saved outer-fold prediction per task, pooled
  over all five folds.
- Constant predictions are success probabilities. The fixed 0.50, Verified mean
  and Verified median use no Pro outcomes. The latter two use equally weighted
  Verified task rates (0.6956794 and 23/26). The observed Pro median minimizes
  MAE among constants on Pro. It equals the median of the other 730 tasks for
  every held-out task. Both Pro-median references use Pro outcome information.
- To describe repository effects, the script subtracts each repository's mean
  predicted and observed global ranks before correlating them. To document
  recognition cues, it counts task IDs containing a 40-digit hexadecimal hash,
  distinct public problem-statement prefixes (first 6,000 characters after
  trimming, ignoring case and whitespace differences), and tasks whose full
  owner/repository name appears, ignoring case, in the first 12,000 reference-
  or 10,000 test-patch characters. These use the public benchmark fields.
  Measuring a change in Judge scores from masking identifiers requires a
  separately scored condition.
