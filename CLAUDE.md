# GAdapt

Self-adaptive genetic algorithm library (Python 3.10+, NumPy only), published on PyPI as `gadapt`.
Pure Python, no compiled code. `README.md` is also the PyPI long description.

## Running and verifying
- There is **no test suite**. Verify a change by running the README examples (`from gadapt.ga import GA`) and,
  for anything that affects search behaviour or speed, by a paired-seed benchmark (multiprocessing, the experiments' GA configuration,
  gap to the known optimum, Wilcoxon per function); there is no benchmark script in the repo, write one in a scratch directory.
- Use the repo's pyenv Python (`.python-version` = 3.12). Other interpreters on this machine lack NumPy.
- `logging=True` writes a `log/` folder into the current working directory (git-ignored). Run experiments
  from a scratch directory so it doesn't land in the repo.
- Results are stochastic. Seed **both** `random.seed(s)` and `numpy.random.seed(s)`, and compare over several
  seeds (6+) before concluding anything about speed or quality; per-run differences under ~10% are noise.
  Compare cost-function evaluations, not only wall-clock time: iteration counts vary between runs.

## Architecture
- `GA` (`gadapt/ga.py`) holds the user-facing parameters and validates them. `execute()` clones the GA, builds
  `GAOptions` from it, and runs `GAExecutor` with a factory. Defaults that depend on the added variables
  (e.g. `ensure_unique_individuals=None`) must be resolved in `GAOptions`, not in `GA.__init__`, because
  variables are added after construction.
- Each generation (`gadapt/execution/ga_executor.py`): exit check -> immigrate -> mate -> mutate -> find costs
  (the elitism cost finder keeps the best `keep_elitism_percentage`, then decision-variable and population stats are updated).
- `gadapt/operations/*` holds one package per step (selection, sampling, crossover, mutation, exit check, ...),
  each with a `base_*` abstract class. `GAFactory` (`gadapt/factory/ga_factory.py`) builds all of them from
  the options; users customise by subclassing it and overriding a `_get_*` method. The factory is only
  initialised inside `GA.execute()`, so don't create option-dependent objects before that.
- Mutation/crossover choices are comma-separated strings (`"cost_diversity,variable_columnar_diversity"`); the valid
  tokens live in `gadapt/ga_model/definitions.py`. How many to mutate and which ones are separate parameters
  (`population_mutation_rate` / `_selection`, `candidate_solution_mutation_rate` / `_selection`), and so are
  `crossover` (the operator) and `crossover_probability_method`. The deprecated combined forms (`population_mutation`,
  `candidate_solution_mutation`, `"blending,cost_diversity"`) are resolved by the `GA` properties (`_resolve_option`),
  so read the new properties, never the deprecated ones.
- The decision-variable **rate determinator alone** decides how many decision variables are mutated (called once, in
  `BaseDecisionVariableMutationSelector.mutate`). A selector only picks which ones: `_mutate_candidate_solution` mutates
  `number_of_mutation_decision_variables` not-yet-mutated variables and returns the count; the composed selector splits
  that count randomly between its selectors. Do not draw another random count in a selector.
- Model: `Population` -> `CandidateSolution` -> `VariableValue` (a value) -> `DecisionVariable` (bounds, step, shared by variable values).

## Behaviour to keep in mind
- `ga.add(min, max, step)`: the step is the value grid; no step means a continuous variable.
  Operators that produce values for a discrete variable must round them to `decision_variable.decimal_places`, so they are exact grid
  values (not `0.30000000000000004`) and compare equal to the other copies of the same grid value (the normal distribution mutator's nudge check relies on it).
- Uniqueness (`ensure_unique_individuals`): `Population` remembers value tuples in `_seen_candidate_solutions`.
  Anything that changes variable values after a candidate solution is added must call `population.register_candidate_solution(c)`.
  `add_candidate_solution` returns `False` (and silently drops the candidate solution) when the population is full.
  It is a real cost late in a run (many retries once the search converges), but it avoids repeated evaluations.
- Two coefficients are NaN unless the updater that computes them is created, and the factory creates each only when its token
  appears in a relevant option: `columnar_diversity_coefficient` (`ColumnarDiversityDecisionVariableUpdater`, token `extreme_pointed` or
  `variable_columnar_diversity` in a mutation rate, selection or value option **or `crossover_probability_method`**, see `_get_decision_variable_updater`) and
  `relative_cost_diversity_coefficient` (`CostDiversityPopulationUpdater`, token `cost_diversity` in `population_mutation_rate`,
  `crossover_probability_method` **or `decision_variable_mutation`**, see `_get_population_updater`; `parent_diversity` in `population_mutation_selection` also creates it,
  for `absolute_cost_diversity_in_first_population`: without it the parent cost diversity was NaN for every candidate solution up to 0.6.10). Anything new that reads one of them must be covered there. A NaN crossover
  probability used to hang `BaseCrossover._mate_pair` forever; it is now an error.
- Many `columnar_diversity_coefficient`s are exactly 0 once the population has converged. The samplings keep the given order of equal keys, so `VariableColumnarDiversityDecisionVariableMutationSelector` shuffles the variable values before sampling; without it the decision variables defined last were mutated several times as often as the first ones.
- `normal_distribution_mutation_min_std_dev_decay_generations` (default `None` = off) is an opt-in: the lower bound of the Gaussian mutation's
  standard deviation is divided by 10 per N consecutive generations without improvement of the minimal cost (`Population.generations_without_improvement`,
  the same count that drives the exit rule), floored at one step for discrete variables. With it off, results must stay bit-identical:
  check a seeded run before and after any change to the Gaussian mutators. Measured on the continuous benchmarks:
  min std dev 1e-4 + decay 2.5 gives ~1.8 orders of magnitude lower median gap for ~20% more evaluations; a fixed floor below one step
  hurts discrete variables, and a fixed floor <= 1e-5 hurts 20 variables (the 600-generation cap is reached before convergence).
  The decay stops at `ABSOLUTE_MIN_STD_DEV` (1e-15, about the resolution of a double; it was 1e-9) and is a sawtooth: after one more
  decay period at the floor it restarts from `min_std_dev`. Paired benchmark (20 variables, shifted, 100,000 evaluations, 8 seeds, the
  experiments' separable_functions_20d / all_functions configurations, cost functions without cancellation): with 1e-15 Sphere, Rastrigin,
  Styblinski-Tang, Elliptic, Levy and Ackley end at a gap of exactly 0 instead of 1e-14..1e-21 (p = 0.008 each), with about the same
  evaluations to reach 1e-8 and 1e-12; no difference on Griewank, Rosenbrock, Schwefel 1.2, Expanded Schaffer F6. Without the sawtooth the
  floor of 1e-15 hurt a cost function with limited precision (the usual Styblinski-Tang form, whose value changes only in steps of ~1e-13):
  the bound stayed at the floor, where no improvement is visible, so it was never restored; with the sawtooth it is as good as 1e-9.
- `decision_variable_mutation="adaptive_step"` (opt-in, `AdaptiveStepDecisionVariableMutator`) learns a step width per decision variable with a success rule.
  It is the only mutator with run state: `GAExecutor` calls `start_run()` before a run and `learn(offspring)` after the costs are found (both no-ops in
  `BaseDecisionVariableMutator`, forwarded by the composed mutator). Success = cost below `CandidateSolution.parent_cost_value` (set in the crossover);
  only values flagged `VariableValue.adaptive_step` count, not the mutator's own uniform draws (`adaptive_step_random_probability`) - counting those
  shrank the widths and made results far worse. Measured on 50-variable continuous benchmarks at 40,000 evaluations: much better on shifted Schwefel 1.2,
  much worse on shifted Rastrigin (separable). Without the token no extra random numbers are drawn and results must stay bit-identical.
  `adaptive_step_min_success_rate` (default `None` = off, 0 < x <= 0.2) makes the 1/5 target follow `relative_cost_diversity_coefficient`
  (0.2 at full diversity, the given value when converged); only the failure factor changes, `SUCCESS_FACTOR` stays fixed. The factory creates
  `CostDiversityPopulationUpdater` for it (`_get_population_updater`). The coefficient read in `learn()` is the previous generation's (the updater runs after it).
  Paired benchmark (adaptive_step alone, pop 32, 40,000 evaluations, 8 seeds; 0.1 and 0.05 vs off): shifted Schwefel 1.2 20/50 variables better 8/8
  (p = 0.008, 0.05 the stronger), Styblinski-Tang 20/50 better (0.05: gap 0 at 20 variables, 0.51 -> 4e-7 at 50), shifted Rastrigin 20 variables better
  in 7/8 seeds (finer convergence in the global basin; p = 0.15), 50 variables slightly worse and not significant (median gap 6.2 -> 8.1 / 8.6).
  With it off, seeded runs are bit-identical to before (checked against `git archive HEAD`).
  It trades convergence speed for exploration and helps only under two conditions: the configuration otherwise stagnates (a local minimum, or widths
  that shrank too early), and every variable gets enough width updates. In practice it is a constant lower target: the coefficient falls to ~0 within the first ~10% of
  a 40,000-evaluation run (pop 6 and 32 alike), so the target sits at the minimum from ~4,000 evaluations on. At 0.05 a failure shrinks the
  width by exp(-0.0105) instead of exp(-0.05), so the width needs ~4.75x more updates to shrink as far. Measured (separable 20-variable functions
  sphere, rastrigin, styblinski_tang, high_conditioned_elliptic, levy, shifted, 40,000 evaluations, 8 seeds, the hyperparameter-optimization
  project's area score = log10 gap with time-to-1e-8 as tie-break):
  - Tuned HPO configuration (pop 6, adaptive_step alone, ~1 variable mutated, ~785 updates per variable): with the target off it
    already solves all five; at 0.05 it is worse 8/8 on all five (mean -8.71 -> -5.11). The widths stop at ~5e-4 instead of 1e-12, and the
    elliptic is not solved. At 0.15 it is still worse 8/8, but only slightly (-8.60).
  - adaptive_step alone with defaults (~2,600 updates per variable): better (-7.27 -> -8.27), mainly Rastrigin (-2.2 -> -7.2, 7/8; median final gap
    5e-3 -> 2e-12), where the default stagnates inside the global basin; sphere and levy slightly slower but with a lower final gap.
  The non-separable group of the HPO got worse too (search score -5.02 -> -4.23; paired, same setup: -4.91 -> -4.53, Rosenbrock, Ackley and
  Griewank worse, Expanded Schaffer F6 better 8/8). A target that falls on stagnation (`generations_without_improvement`) instead of cost diversity is untested.
  `adaptive_step_diversity_lookback` (default `None` = off, int >= 1, only with the min success rate) replaces the first-population reference by
  the diversity k generations ago: `CostDiversityPopulationUpdater(lookback)` keeps the last k + 1 log-space diversities (`_log_cost_diversity`, the
  same measure; a second update in one generation, after a saturation reset, replaces the value) and sets
  `Population.recent_relative_cost_diversity_coefficient`, clipped to [0, 1]. The factory then hands the mutator
  `get_recent_cost_diversity_coefficient_function` instead of the usual one, so the mutator is unchanged. The target is 0.2 most of the run and dips
  only while the diversity collapses (10-40% of generations). Kept as a separate option so the 0.6.7 behaviour of the min success rate stays
  reproducible. With it off, seeded runs are bit-identical (checked against `git archive HEAD`, modes off / on / sel).
  Paired benchmark (same setup as above, target 0.05, mean log10 area; off / first population / lookback 5 / lookback 50): HPO separable
  -8.71 / -5.11 / -8.65 / -8.63 (still worse than off, 0-1/8 better per function, but by < 0.1 orders); adaptive_step alone -7.27 / -8.27 /
  -8.55 / -8.62 (Rastrigin 8/8 better, no speed loss on sphere at 5: 3/8, p = 0.46; final gaps much lower where the default stalls);
  HPO non-separable -4.91 / -4.53 / -4.72 / -4.78 (mixed, mostly not significant: Ackley better at 50, 7/8, p = 0.016; Griewank's mean depends on
  whether 1-2 runs reach 1e-8).
  `candidate_solution_mutation_selection` token `adaptive_step` (`AdaptiveStepDecisionVariableMutationSelector`) prefers decision variables with the
  widest learned step width (key `-step_width`, since the rank-based roulette wheel favours low keys; shuffled first, all widths start equal). The
  factory finds the cached adaptive step mutator (also inside a composed mutator, `_find_adaptive_step_mutator`); the validator requires the token
  in `decision_variable_mutation`. Paired benchmark (min success rate 0.05, 40,000 evaluations, 8 seeds, 20/50 variables; "adaptive_step,random" and
  "adaptive_step" vs the default "variable_columnar_diversity,random"): only Styblinski-Tang 50 variables significantly better (8/8, p = 0.008,
  gap 4e-7 -> 8e-9); Rosenbrock 20 "adaptive_step" 6/8 (p = 0.055); Rastrigin, Schwefel 1.2, Rosenbrock 50 no significant difference. The widths do
  differ at the end of a run (log10 spread 0.2 on Styblinski-Tang up to 1.8 on Rosenbrock), so the selector is not inert, the effect is small.
  Evaluations to reach a gap (same runs, a miss counted as the budget): Styblinski-Tang 50 about 20% fewer to 1e-2 / 1e-4 (p <= 0.016) and 1e-8
  reached in 5-7/8 runs instead of 0/8; shifted Rastrigin 20 "adaptive_step,random" about 28% fewer to 1e-2 / 1e-4 (p = 0.039, 8/8 runs instead
  of 7/8 reach them); Styblinski-Tang 20 no difference (medians within 1%). Schwefel 1.2, Rosenbrock and Rastrigin 50 reach no target within
  40,000 evaluations, so their speed is not measured.
- `candidate_solution_mutation_rate` token `adaptive_step` (`AdaptiveStepDecisionVariableMutationRateDeterminator`, a strict determinator) repeats the
  number of mutated decision variables that last made a candidate solution better than its better parent. The state is on the candidate solution
  (`successful_mutation_rate`, a `SuccessfulMutationRate` object shared by a parent and its offspring, inherited from the better parent in the
  crossover), not in the determinator, because the factory creates several determinators. `GAExecutor.find_costs` calls `learn(offspring)` on the
  decision-variable mutation selector, which forwards it to its determinator (no-op in the base class). After `MAX_FAILURES` (5) mutated offspring in
  a row without success it draws from 1 to 2 x the number; without a success yet, from 1 to the maximum. Both draws are proportional to 1/k^2.
  The number that is learned is `CandidateSolution.all_mutated_variable_ids`, over all mutations of the candidate solution (it is mutated again to avoid
  a duplicate, and `mutated_variables_id_list` holds only the last mutation). It is independent of the adaptive step mutator.
  Without the token seeded runs are bit-identical (checked against `git archive`).
  Rejected variants (screened on 4 seeds): never forgetting is a lottery (one number takes over the whole population; high conditioned elliptic -8.5 -> -3.8);
  drawing from the full range after the failures is barely better than `random`; never forgetting with a strict fallback, combined with `random`, is no
  better than `random` (a strict fallback alone can only ever learn the maximum); draws proportional to 1/k are weaker than 1/k^2 on Rastrigin.
  The final rule combined with `random` is untested.
  Paired benchmark (20 variables, shifted, 40,000 evaluations, 8 new seeds, adaptive_step as the only mutator, mean log10 area, separable / non-separable;
  "uniform" = the first committed version, with uniform draws):

  | Rate | maximum 20 % | maximum 100 % |
  |---|---|---|
  | `adaptive_step`, 1/k^2 draws | -8.08 / -2.33 | -8.43 / -2.66 |
  | `adaptive_step`, uniform draws | -8.12 / -2.36 | -6.15 / -1.86 |
  | the 1/k^2 draw without memory | -8.36 / -2.92 | -7.46 / -2.35 |
  | exactly 1 (`strict`) | -8.45 / -2.24 | |
  | default rate | -7.35 / -2.21 | |

  So the 1/k^2 draw makes the maximum unimportant (at 100 % Rastrigin -1.42 -> -7.18 and Schwefel 1.2 3.49 -> 1.62, p < 0.05), but at 20 % it is no better
  overall than uniform draws (Schwefel 1.2 better, five easy functions slower by < 0.1). The memory helps only with a high maximum (at 100 % better than no memory
  on Rastrigin and Schwefel 1.2; at 20 % slightly worse on five functions). Rastrigin varies a lot between seeds: a 4-seed screen showed -4.1 -> -8.3 at 20 %,
  which 8 new seeds did not confirm. Discrete variables (100 steps): all rates within ~0.05. 50 variables: much better than the default on Ackley and
  Schwefel 1.2, about the same as exactly 1. With the default mutators only the uniform version was measured (separable -5.20 -> -5.79).
- `mutation_focus_generations` (default `None` = off) is an opt-in `MutationFocus` (`operations/mutation/mutation_focus.py`) created by the factory and set as
  `.focus` on the decision-variable mutation selector, the rate determinator and every `ComposedDecisionVariableMutator`. While the minimal cost
  stagnates it scales the number of mutated decision variables and the weight of the random mutator by `0.5 ** (stagnation / N)`; with probability
  `mutation_focus_exploration_probability` per mutated candidate solution it is skipped. With it off no random numbers are drawn and results must stay
  bit-identical (compare seeded runs against `git archive HEAD`). Benchmark: `benchmarks/mutation_focus.py`.
  Since the rate determinator is called once per mutation (it was nested before), the count is scaled once; with focus 5 + std dev
  decay the paired benchmark showed slightly worse gaps than before in a few 10/20-variable cells (rosenbrock, rastrigin).
- `saturation_to_reset` (default `None` = off) is an opt-in `SaturationReset` (`operations/saturation_reset/saturation_reset.py`), created per run by
  `factory.get_saturation_reset()` (not cached: it keeps run state) and called at the end of `GAExecutor.find_costs`. It keeps its own count of consecutive
  generations without improvement (restarts after each switch). At N: narrow the min/max of every **continuous** decision variable (`not is_discrete`, so
  discrete variables and the step are never touched) to the min/max over the survivors, widened by `NARROWING_MARGIN` (2.0) x their span on each side
  (clipped to the original bounds, span at least `MIN_RELATIVE_WIDTH` of the original range), set `initial_st_dev = -1` and clear
  `population.relative_cost_diversity_in_first_population` so both diversity benchmarks are re-captured on the survivors (the executor then re-runs
  the two updaters). The narrowed phase lasts exactly N generations **regardless of improvement**, then everything is restored and it repeats.
  Both choices are deliberate, measured on the continuous benchmarks: with "restore only after N more generations without improvement" the narrowed phase
  never ended (tiny improvements kept resetting the count: 55-70% of the generations narrowed, ~0.1 orders gained) and results were 1-2.7 orders
  worse; with a bare survivors' span (no margin) 10 variables stayed worse than off. A variable is skipped if the narrowed range would make it
  `is_discrete`. The parent-diversity state and `generations_without_improvement` are deliberately not touched. With it off, results must stay bit-identical.
  A parent can hold a value outside the narrowed bounds (`parent_pool="evaluated"` selects candidate solutions that were not kept), so while `saturation_to_reset` is set `BaseCrossover` clips the offspring values of continuous variables to the current bounds. Anything else that creates values must stay within them too: the columnar diversity updater takes `log(value - min_value + 1)` and the run fails below `min_value - 1`.
- `directional_diversity_probability` (default `0.0` = off, at most 1) is an opt-in `DirectionalDiversity` (`operations/mutation/directional_diversity.py`): the deviations of the kept candidate solutions
  from their mean, kept as VECTORS (all other diversity measures are costs or single columns, so they cannot see that variables change together). With this probability a candidate solution chosen for
  mutation gets: the log-rank weighted centre of the better half + scale x a random combination of all deviations. The scale is learned (0.3 to 5; success = cost below the median of the kept ones,
  target 0.2). Sources (AREX is the closest) are in the docstring; do not call the idea new. One instance per run (`factory.get_directional_diversity()`), `start_run` before a run, `update` at the end of
  `GAExecutor.find_costs`, `learn` for offspring with `from_directional_diversity` (they are not sent to any other learner). It is asked before the learned coordinates, which apply to the rest.
  With it off no object is created and no random number is drawn; seeded runs are bit-identical (checked against `git archive HEAD`).
  Held-out paired benchmark (mean log10 area gap, seeds and instances not used for any choice; scripts and runs in the hyperparameter-optimization project, `analysis/directional_diversity/`):

  | Functions (20 variables, 40,000 evaluations) | Configuration | off | on | Difference (95 % interval) | Runs better / worse |
  |---|---|---|---|---|---|
  | 10 of gadapt_experiments, shifted and rotated | rotated_functions_20d, 0.8 | -3.41 | -5.12 | -1.71 (-2.02 to -1.42) | 122 / 23 of 150 |
  | the same, the control without direction | rotated_functions_20d, 0.8 | -3.41 | -3.58 | -0.17 (-0.50 to +0.14) | 76 / 69 of 150 |
  | 17 rotated BBOB functions, instances 300-307 | rotated_functions_20d, 0.8 | -0.07 | -1.94 | -1.87 (-2.10 to -1.64) | 119 / 9 of 136 |
  | 10 shifted and rotated | defaults, population 100, 1 | -0.38 | -2.75 | -2.37 (-2.85 to -1.88) | 81 / 19 of 100 |
  | 5 non-separable, shifted | rotated_functions_20d, 0.8 | -4.75 | -6.41 | -1.66 (-1.96 to -1.38) | 53 / 22 of 75 |
  | 5 separable + 5 non-separable, shifted | defaults, population 100, 1 | -2.74 | -4.75 | -2.01 (-2.40 to -1.62) | 61 / 39 of 100 |
  | 10 shifted and rotated, **10 variables**, 20,000 evaluations | defaults, population 100, 1 | -1.75 | -5.82 | -4.07 (-4.51 to -3.65) | 58 / 2 of 60 |
  | 10 shifted and rotated, **50 variables**, 50,000 evaluations | rotated_functions_20d, 0.8 | -1.41 | -1.34 | +0.07 (-0.17 to +0.40) | 21 / 17 of 40 |
  | 4 of them, 50 variables, 100,000 evaluations | rotated_functions_20d, 0.8 | -2.24 | -1.82 | +0.42 (-0.14 to +0.95) | 9 / 3 of 12 |
  | 4 of them, 50 variables, 100,000 evaluations | defaults, population 150, 1 | 2.48 | -0.74 | -3.22 (-4.25 to -2.61) | 12 / 0 of 12 |

  Per function on the rotated set (rotated_functions_20d): elliptic 5.51 -> -0.40, Schwefel 1.2 -4.00 -> -7.91, Rosenbrock -4.67 -> -8.26, Levy -6.54 -> -8.58, Rastrigin 1.36 -> 0.93, none worse. The run time is the same.
  Where it hurts: separable multimodal functions (defaults, probability 1: Rastrigin -3.52 -> +1.27, Levy -6.25 -> -0.22) and expanded Schaffer F6 shifted but not rotated (0.30 -> 0.74). Never make it a default.
  Rosenbrock with 50 variables in rotated_functions_20d got worse, too (3 runs; -7.75 -> -2.77).
  It needs clearly more kept candidate solutions than variables (non_separable_functions_20d has a population of 11: raise it to about 100).
  Rejected in the screens (t90 rotated, 2-4 tuning seeds): the unweighted mean as the centre (half the gain, much worse with probability 1), a target of 0.1, difference vectors as in differential evolution around the
  better parent, a random direction with the same length, probability 0.4. A target of 0.3 and probabilities 0.6-1 are equivalent within the noise.

- `learned_coordinates_probability` (default `0.0` = off, at most 1) is an opt-in `LearnedCoordinates` (`operations/mutation/learned_coordinates.py`): with this
  probability a candidate solution chosen for mutation gets its values from a crossover + mutation along the principal axes of the learned covariance of
  SUCCESSFUL steps (with an evolution path, as in CMA-ES), instead of the usual crossover result + decision-variable mutation. Sources are in the docstring; do not call the idea new.
  One instance is shared by all decision-variable mutation selectors (the crossover has its own selector): `factory.get_learned_coordinates()` caches it and
  `GAExecutor` calls `start_run(decision_variables)` before each run, which resets everything and captures the original bounds (vectors are relative to them; values are
  clipped to the current ones). `BaseCrossover._mate_pair` stores `parent_values` (better, other parent) on the offspring. A candidate solution created by the operator has
  `learned_step` set; `GAExecutor.find_costs` sends it only to `LearnedCoordinates.learn`, never to the adaptive step mutator or the rate determinator. If it is mutated
  again (to avoid a duplicate), the operator is used again. Continuous variables only, at least 2 (`ValueError`). `MIN_STEP_SIZE` (1e-100) only prevents an underflow:
  without it a run with a long flat stretch fails. With it off no object is created and no random number is drawn; seeded runs are bit-identical (checked against `git archive HEAD`).
  With it on, seeded runs were bit-identical to the prototype (every evaluated point, 80 of 80 runs).
  Do not learn the covariance from the population, and do not drop the evolution path: both were much weaker in the prototype.
  Rotation check (ellipsoid, condition number 100, 10 variables, 40,000 evaluations, 6 seeds, probability 1, mean log10 gap unrotated / rotated): default operators
  -25.4 / -25.5, rotated_functions_20d -22.7 / -19.8; off -7.5 / -2.3 and -23.5 / -2.7.
  In the measurements above and in the next table, rotated_functions_20d is the configuration before 2026-12-25 (trial 91 of the 0.6.7 tuning, not made for this option).
  Paired benchmark (rotated_functions_20d, `shifted_rotated`, 20 variables, 40,000 evaluations, mean log10 gap, floor 1e-8; 8 seeds, Levy and Styblinski-Tang 16):

  | Function | off | 0.5 | better / worse | p |
  |---|---|---|---|---|
  | sphere | -8.00 | -8.00 | 0 / 0 | |
  | rastrigin | 1.19 | 1.39 | 1 / 7 | 0.078 |
  | styblinski-tang | 0.16 | -0.42 | 11 / 5 | 0.53 |
  | elliptic | 6.31 | 5.62 | 7 / 1 | 0.016 |
  | levy | -5.15 | -7.57 | 15 / 1 | 0.004 |
  | rosenbrock | -2.45 | -4.45 | 8 / 0 | 0.008 |
  | ackley | -7.78 | -8.00 | 6 / 0 | 0.031 |
  | griewank | -8.00 | -5.73 | 0 / 3 | 0.25 |
  | schwefel 1.2 | 1.78 | -3.75 | 8 / 0 | 0.008 |
  | schaffer f6 | 0.78 | 0.85 | 1 / 7 | 0.11 |

  Styblinski-Tang (gap 1e-8 or a local minimum) and Griewank depend on how many runs find the right basin, so their means vary a lot between seeds. About 20% slower per run.
  Tuned with it (2026-12-25, gadapt 0.6.10, hyperparameter-optimization study `gadapt-0610-all-20d-2000-shifted-rotated-area`, 100 trials, all ten functions rotated, 20 variables,
  40,000 evaluations; the winner, trial 90, is the new rotated_functions_20d): probability 0.79, population 185, elitism 67 %, 60 random parents, BLX alpha 0.18, adaptive_step alone with
  `adaptive_step_min_success_rate` 0.013 and the `random, adaptive_step` selection, `saturation_to_reset` 4. Final test on the published instances (not used by the search), 20 new paired seeds,
  mean log10 gap, floor 1e-8; better / worse and p are trial 90 against the old configuration:

  | Function | old | old + 0.5 | trial 90 | better / worse | p |
  |---|---|---|---|---|---|
  | sphere | -8.00 | -8.00 | -8.00 | 0 / 0 | |
  | rastrigin | 1.17 | 1.46 | 1.38 | 1 / 19 | < 0.0001 |
  | styblinski-tang | -1.00 | 0.99 | -0.46 | 8 / 9 | 0.51 |
  | elliptic | 6.24 | 5.54 | 5.43 | 20 / 0 | < 0.0001 |
  | levy | -4.92 | -6.59 | -7.30 | 18 / 2 | 0.006 |
  | rosenbrock | -2.86 | -3.98 | -4.99 | 20 / 0 | < 0.0001 |
  | ackley | -7.89 | -8.00 | -8.00 | 12 / 0 | 0.0005 |
  | griewank | -6.80 | -4.99 | -7.41 | 4 / 1 | 0.19 |
  | schwefel 1.2 | 1.96 | -3.22 | -4.13 | 20 / 0 | < 0.0001 |
  | schaffer f6 | 0.80 | 0.86 | 0.84 | 7 / 13 | 0.036 |
  | mean | -2.13 | -2.59 | -3.26 | 19 / 1 | 0.00001 |

  So switching it on in an existing configuration gives less than half of the gain (and hurts Griewank and Styblinski-Tang); tune the other options with it. The 12 best trials all use it with
  0.62-0.79, a population of 107-221, BLX and `adaptive_step_min_success_rate` 0.012-0.022. That target hurt in the 0.6.7 tuning, without the learned coordinates; its own effect here was not
  isolated, and `adaptive_step_diversity_lookback` was not in the search. Not tuned with it: the separable and non-separable (not rotated) groups and other numbers of variables.
- `crossover="arithmetic"` (`ArithmeticCrossover`): one alpha per pair of parents for all decision variables; all are combined, so the crossover probability is not used.
  It did not help. Paired benchmark on the same ten functions (8 seeds): in rotated_functions_20d, against `blending`, significantly better on none and worse on Rastrigin, Rosenbrock, Ackley,
  Griewank and Schwefel 1.2 (mean over the functions -1.77 -> -0.77); with the default operators and 10,000 evaluations better on none, worse on Sphere, Levy, Griewank and Schwefel 1.2 (1.14 -> 1.45).
  (rotated_functions_20d before 2026-12-25.) In the 0.6.10 rotated tuning it was in none of the 12 best trials, but only 5 feasible trials used it; the same holds for the `adaptive_step` mutation rate (6 trials).
- `max_evaluations` (default `-1` = off) is an **exact** budget of cost-function calls, also usable as `exit_check="evaluations"` (`EvaluationsExitChecker`,
  whose own criterion is only `number_of_generations`). `BaseCostFinder._execute_function` counts every call (even one that raises) in
  `Population.number_of_evaluations`; `ElitismCostFinder._find_costs_for_population` evaluates only what is left of the budget and removes the unevaluated
  candidate solutions from the population before sorting; `BaseExitChecker.check` exits (after the timeout check) once the budget is used up and sets
  `Population.evaluation_budget_reached`. With the budget on, `CommonOptionsValidator._check_cost_function` skips its two probe calls of the cost function
  (they would not be counted). `timeout` (default 600 s) still stops budget-based runs. Validation errors for it are `ValueError`s (`_add_value_error`).
  With it off results must stay bit-identical.
- "The same parents" are parents with a structural diversity of at most `same_parents_tolerance` (default 5e-9, `BaseCandidateSolutionMutationSelector._has_same_parents`; a constant up to 0.6.10).
  It is used by `must_mutate_for_same_parents` and by the `population_mutation_selection` token `same_parents` (`SameParentsCandidateSolutionMutationSelector`: offspring of the same parents first, the rest
  random; with `must_mutate_for_same_parents` all of them, even above the number; none if the number is 0). Both need `ParentDiversityCandidateSolutionUpdater` (`get_candidate_solution_updater`).
  The selector and tolerances other than 0 and 5e-9 are not benchmarked. Do not make the default exact (0): up to 0.6.10 the coefficient was rounded to 8 decimals, which had the same effect by accident. Paired benchmark of the default options (20 variables, shifted, 40,000 evaluations,
  8 seeds x 5 functions, mean log10 gap against the rounding): exactly identical parents only +0.37 separable / +0.11 non-separable (p = 0.004 / 0.008; the same on 8 other seeds: +0.35 / +0.08),
  the tolerance -0.04 / +0.05 (p = 1 / 0.1), `must_mutate_for_same_parents=False` +0.47 / +0.08 (p = 0.00005 / 0.003). No difference in a tuned BLX configuration.
- `population_mutation_rate_cost_decades` (default `None` = off, > 0) changes only the "cost_diversity" rate of `population_mutation_rate`: rate = decades by which `absolute_cost_diversity` (it is
  (max - min) / (n - 1) of the costs) has fallen since the first population / this value, applied to at most the number of offspring (`population_size` / 2, on which the percentage is based, is often more
  than all offspring; without that cap the rate saturated early again). With it off no result changes.
  Paired benchmark (11 configurations, 20 variables, 40,000 evaluations, 150 runs, mean log10 area gap, 95 % interval): 16 decades with a limit of 100 % against the usual rate with 100 %: -0.95 (-1.30 to -0.58);
  against the configurations as tuned (as the defaults, for the two default ones): +0.51 (+0.16 to +0.88). So it repairs a limit that is too high, it does not replace tuning the limit.
  In the prototype its timing had no measurable effect: against a constant share equal to its own average in the same runs -0.07 (-0.34 to +0.18).
  The scripts are in the hyperparameter-optimization project, `analysis/diversity_usage/`.
- `population_mutation_rate_diversity_lookback` (default `None` = off, int >= 1; not together with `population_mutation_rate_cost_decades`) makes both diversity rules of `population_mutation_rate` compare
  with K generations ago instead of the first population: rate = 1 - ratio. `utils/diversity_lookback.py` (`DiversityLookback`, run state) computes the ratio, also for `adaptive_step_diversity_lookback`; the two lookbacks are
  independent, each with its own coefficient (`Population.mutation_rate_cost_diversity_coefficient`, `DecisionVariable.mutation_rate_columnar_diversity_coefficient`), so no other rule sees it.
  With it off seeded runs are bit-identical (checked against `git archive HEAD`); with it on they were bit-identical to the prototype.
  It measures how fast the diversity changes, not how much is left: steady diversity gives a ratio near 1 and few mutations. So the best upper bound is higher (best 32 for K 5-100 with 16 offspring,
  12 for the first population). The validator therefore allows a `number_of_mutation_candidate_solutions` above the number of kept candidate solutions, but only while the lookback applies
  (`_is_mutation_rate_diversity_lookback_on`); while the option is set, `BaseCandidateSolutionMutationSelector.mutate` caps the number at the offspring (otherwise the composed selector also asks its second selector, which only wastes random numbers: seeded runs then differ from the benchmarked prototype). `percentage_of_mutation_candidate_solutions` keeps its limit (100 % = 15 of 16 there). No gain (mean log10 area gap, 40,000 evaluations, new seeds): default options, 20 variables, 80 pairs,
  K 20 with 32 against the first population with 12: +0.09 (-0.12 to +0.32), against a constant 11: +0.20 (-0.04 to +0.41); 50 variables, 30 pairs: +0.24 (-0.13 to +0.64) / +0.06 (-0.19 to +0.27).
  With 4 x the tuned bound of two tuned configurations K 20 is 1.40 (1.13 to 1.66) better than the first population, nearly all of it in the non-separable one; a constant number with the same share (16 %) is as good.
  The scripts are in the hyperparameter-optimization project, `analysis/diversity_usage/` (`rt.py`, `rt2.py`).
- `BaseGAFactory` caches one instance of each component (`CACHED_COMPONENTS`; add a new cached component there) and drops them in `initialize_factory`, before every run: up to 0.6.12 a custom factory that was used for a
  second run kept the first run's population, so all diversity measures of the second run were wrong (4.5e-8 -> 7.4e-3 in the test). `ParentDiversityCandidateSolutionUpdater` was a singleton up to 0.6.12 (a GA inside the
  cost function of another GA overwrote its state); now the factory caches it and the crossover and the executor share it.
- The cost diversity ignores infinite costs and `sys.float_info.max` (an error in the cost function): one of them in the first population made the cost diversity 0 for the rest of the run up to 0.6.12. A first population with
  equal costs (a plateau) is not used as the reference; the first positive diversity is.
- Known and deliberately not changed, because the default results would change without a measured gain (paired, 390 runs, default / rotated / non-separable configurations): the columnar measure `log(value - min + 1)` depends on
  where the population is in the range (the same spread reads up to ~95 times smaller at the far end; a linear one: -0.58 to +0.23, all intervals contain 0); the parent cost diversity is relative to the average gap
  between neighbouring costs, not to their range, so it is at its maximum of 1 for most offspring in the first generations (relative to the range: 0 to +0.19, all intervals contain 0); with `must_mutate_for_same_parents` and a composed
  `population_mutation_selection`, "random" may take the places before the same parents. Kept immigrants have the cost of the candidate solution they replaced until they are evaluated.
- Pure-Python per-decision-variable overhead dominates for cheap cost functions (~1 ms/generation at pop 32 x 10 decision variables,
  scaling linearly with population size and decision-variable count). For real cost functions, the number of evaluations
  per generation is what matters.

## Ideas not yet tested (diversity and adaptive_step)
- Both diversity coefficients are relative to the first population, so they fall to ~0 early and a rule driven by them acts as a constant
  (`adaptive_step_diversity_lookback` fixes this for the adaptive step target, `population_mutation_rate_diversity_lookback` for the number of mutated candidate solutions; the other rules still use the first population).
  The cost measure is `log(cost - min + 1)`, which is the absolute spread once the costs are within 1 of each other: it is not scale-free.
- Spread-scaled adaptive step: step_i = m_i x spread_i (a variable's spread in the population, in its own units), the success rule
  learning only the multiplier m_i (~0.3-3). The population supplies the scale, so the step follows convergence with few updates per variable
  (the 0.6.7 diagnosis: ~785 updates were too few). It needs a fallback to the absolute width when the spread is 0 (converged columns are often
  identical).
- Variable selection by -log(learned width / spread): a width far above the spread means mutation still succeeds at scales the
  population no longer covers (it converged too early on that variable); far below means crossover is still working there.
- Both are weak with the tiny populations the HPO prefers for separable / non-separable functions (5-7, 2-3 survivors); benchmark a small
  and a large population.

## Conventions
- Version lives only in `setup.py`; this project bumps the patch number per release (0.4.x).
- A new `GA` parameter needs: constructor argument, property + setter in `ga.py`, the field in `GAOptions`,
  a docstring entry, and an entry in the README "Parameters Description". Keep README code blocks runnable.
- Renaming a `GA` parameter: add the old name to `DEPRECATED_PARAMETER_NAMES` in `ga.py` (it gives the constructor kwarg and a
  warning property alias automatically) and to the README "Previous Parameter Names" table.
  Renaming an option value (a token like `"cost_diversity"`): add it to `DEPRECATED_OPTION_VALUES`.
- Known typo kept in sync with the README: "Calculation not succesful" (`ga_strings.py`).
- Don't commit, push or bump the version unless asked.
