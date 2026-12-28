---
name: retune-gadapt-parameters
description: Tune or re-tune GAdapt's GA parameters, for a user's cost function or for the library defaults. Use when asked to tune, re-tune or optimise GA settings, mutation rate or selection, crossover, or to check whether a default should change.
---

# Re-tuning GAdapt parameters

Goal: find settings that reach a **lower cost with the same number of cost-function evaluations**, and show that the
gain is not seed noise.

## Ground rules

- Compare at an **equal evaluation budget** (`exit_check="evaluations"`, `max_evaluations=B`), never by iterations or time.
- Compare on **paired seeds** (both `random` and `numpy.random`). Screen with 12 seeds, confirm with 24 or more *new* ones.
- Change **one group at a time**, keep the winner, then go on. Do not run a full grid.
- Keep the default unless a candidate is clearly better. "No measurable difference" is a valid result.
- Use the new parameters. `population_mutation`, `candidate_solution_mutation` and `crossover="blending,cost_diversity"`
  are deprecated.

## The levers: how many, which ones, what value

| Question | Parameter | Values (default in **bold**) |
|---|---|---|
| How many candidate solutions are mutated? | `population_mutation_rate` | **`cost_diversity`**, **`variable_columnar_diversity`**, `random`, `strict` |
| Which candidate solutions? | `population_mutation_selection` | **`parent_diversity`**, `same_parents`, `random` |
| Upper bound of that number | `number_of_mutation_candidate_solutions` or `percentage_of_mutation_candidate_solutions` | **50 %** |
| How many decision variables in each? | `candidate_solution_mutation_rate` | **`variable_columnar_diversity`**, **`random`**, `strict` |
| Which decision variables? | `candidate_solution_mutation_selection` | **`variable_columnar_diversity`**, **`random`** |
| Upper bound of that number | `number_of_mutation_decision_variables` or `percentage_of_mutation_decision_variables` | **20 %** |
| What new value? | `decision_variable_mutation` | **`variable_columnar_diversity`**, **`random`**, `cost_diversity`, `normal_distribution`, `extreme_pointed` |
| Crossover operator | `crossover` | **`blending`**, `blx`, `uniform` |
| Crossover probability | `crossover_probability_method` | **`fixed`**, `cost_diversity`, `variable_columnar_diversity` |

Two values separated by a comma are both used. Where two **bold** values are listed, the default is both together.

## What a setting really does

Read this before choosing candidates. Several settings do less, or something else, than their names suggest.

**Rates**
- Two or more rates: one is picked at random, per generation (population) or per mutated candidate solution (variables).
- `strict` is exactly the upper bound. `random` is 1 to the upper bound.
- `candidate_solution_mutation_rate="variable_columnar_diversity"` **ignores** `number_of_mutation_decision_variables`.
  So with the default rate (it and `random`), the bound only affects part of the mutations.
- The variable bound is `round(variables * percentage / 100)`, and at least 1 variable is always mutated. With 2
  variables, 20 % rounds to 0, so 1 is mutated.
- The candidate-solution percentage applies to **half** of the population: 50 % of 32 gives 8, 100 % gives 15.
- An explicit `number_of_mutation_candidate_solutions` must not exceed the kept part of the population minus
  `immigration_number`.

**Selections**
- `candidate_solution_mutation_selection` never changes the count. With both values, the count is split between them.
- `population_mutation_selection="parent_diversity,random"`: one method, in random order, usually takes the whole count.
- `must_mutate_for_same_parents=True` (default) can mutate more candidate solutions than the rate asked for.
- `same_parents_tolerance` (5e-9) sets which parents count as the same, for `must_mutate_for_same_parents` and the
  `same_parents` selection. Tune it on a logarithmic scale.
- `parent_diversity_mutation_candidate_solution_sampling` matters only with `parent_diversity`;
  `variable_columnar_diversity_mutation_decision_variable_sampling` only with `variable_columnar_diversity` selection.
- A `tournament,N` decision-variable sampling fails validation when rate **and** selection are both exactly
  `variable_columnar_diversity` and `number_of_mutation_decision_variables` is not set to N or more.

**Values and refinement**
- `normal_distribution` has a fixed standard deviation, and is ignored if `cost_diversity` is also listed.
- `normal_distribution_mutation_min_std_dev`, `..._max_std_dev` and `..._min_std_dev_decay_generations` affect only the
  `variable_columnar_diversity` and `cost_diversity` mutators.
- `saturation_to_reset` affects only continuous variables (no step).
- `crossover_probability` applies to `fixed` only, `crossover_min_probability` / `crossover_max_probability` to the
  adaptive methods only, `crossover_blx_alpha` to `blx` only.

## Procedure

### 1. Describe the problem

Write `problem.py` in a scratch directory (not in the repository):

```python
def cost_function(args):          # the real cost function
    return sum(x * x for x in args)

VARIABLES = [(-5.0, 5.0, None)] * 10   # (min, max, step); None = continuous
```

Ask the user for the evaluation budget they can afford if it is not known. Without `--problem`, `tune.py` uses a built-in
benchmark suite, which is the right choice when re-tuning library defaults.

### 2. Screen one group at a time

Write `candidates.json` with only what differs from the current best. The current best goes in `"baseline"`
(`{}` = library defaults).

```json
{
  "baseline": {},
  "vars_strict_2": {"candidate_solution_mutation_rate": "strict", "number_of_mutation_decision_variables": 2},
  "vars_random":   {"candidate_solution_mutation_rate": "random"},
  "vars_vcd":      {"candidate_solution_mutation_rate": "variable_columnar_diversity"}
}
```

Run it from the scratch directory, with an interpreter that has NumPy (SciPy optional, for the Wilcoxon test).
`<repo>` is the repository root:

```bash
python <repo>/.claude/skills/retune-gadapt-parameters/tune.py --candidates candidates.json --problem problem.py \
    --budget 10000 --seeds 0:12
```

Use at least 12 seeds: with 6, a corrected p-value can hardly get below 0.05. `--out results.json` keeps every cost.

Go through the groups in this order, carrying the winner into the next `"baseline"`:

| Stage | Question | Try |
|---|---|---|
| A | How strong is the variable mutation? | each single `candidate_solution_mutation_rate`; `strict` or `random` with 1, 2, and about 20 % and 40 % of the variables |
| B | Which variables? | each single `candidate_solution_mutation_selection`; then its sampling |
| C | What value? | each single `decision_variable_mutation`; `cost_diversity,random` |
| D | How many candidate solutions? | each single `population_mutation_rate`; percentage 25 and 100 |
| E | Which candidate solutions? | `random`; `same_parents` with its tolerance; `must_mutate_for_same_parents=false`; parent sampling |
| F | Crossover | `blx`, `uniform`; each `crossover_probability_method` |
| G | Population | `population_size` 16, 64; `keep_elitism_percentage` 30, 70 |
| H | Late refinement | see below |

Skip stages that cannot matter: with 1 or 2 variables, skip A and B.

Starting points for stage H, with what is already known:

- `normal_distribution_mutation_min_std_dev=1e-4` with `..._min_std_dev_decay_generations=2.5`: about 1.8 orders of
  magnitude lower median gap on continuous benchmarks, for about 20 % more evaluations. A floor of 1e-5 or lower hurt
  20 variables. For discrete variables the floor should not be below one step.
- `mutation_focus_generations=5`: re-measure. It became a little weaker in some 10 and 20 variable cases when the
  rate started to be applied once.
- `saturation_to_reset`: continuous variables only.

These came from earlier setups. Verify them on the problem at hand.

### 3. Confirm

Put the final combination and the library defaults in a new `candidates.json`, with the defaults as `"baseline"`, and run
on **seeds not used for screening** (`--seeds 100:130`). Screening picks the luckiest candidate, so only this run
counts. Also try one other budget (half or double): a winner at one budget can lose at another.

### 4. Report

Give the winning keyword arguments as a runnable snippet, then per problem: baseline and new median, wins, p-value. Say
which stages were skipped, which budget and seeds were used, and where the new settings are worse.

## Re-tuning the library defaults

Everything above, plus:

- Use the built-in suite and also discrete variables and 5, 10 and 20 variables. Do not change a default that helps one
  group and hurts another.
- A change that is off by default must leave seeded runs bit-identical (compare with `git archive HEAD`).
- Only change defaults when the user asks. They are `DEFAULT_*` constants and constructor arguments in `gadapt/ga.py`;
  update the docstrings, the README "Parameters Description" and `CLAUDE.md` with them.
