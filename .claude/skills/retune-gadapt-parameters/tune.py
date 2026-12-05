"""
Compares GAdapt parameter sets on paired seeds, at an equal budget of cost function evaluations.

    python tune.py --candidates candidates.json [--problem problem.py ...] [--budget 10000] [--seeds 0:12]

candidates.json: {"baseline": {...GA keyword arguments...}, "name": {...}, ...}. Every candidate is compared
with "baseline", which is the library defaults if it is not given. A candidate does not inherit from the baseline,
so repeat in it everything it should keep.

problem.py defines cost_function(args) and VARIABLES = [(min, max, step or None), ...].
Without --problem, a built-in benchmark suite is used.
"""
import argparse
import importlib.util
import json
import random
import sys
from math import comb
from multiprocessing import Pool
from pathlib import Path

import numpy as np

# Use the GAdapt sources of the repository this skill is in, if there are any
_REPOSITORY = Path(__file__).resolve().parents[3]
if (_REPOSITORY / "gadapt" / "ga.py").exists():
    sys.path.insert(0, str(_REPOSITORY))

RESERVED = {"cost_function", "exit_check", "max_evaluations", "timeout"}
DEPRECATED = {"population_mutation", "candidate_solution_mutation"}


def _shift(args):
    # moves the optimum away from the centre of the range
    return np.asarray(args) - 1.3


def sphere(args):
    x = _shift(args)
    return float(np.sum(x * x))


def rastrigin(args):
    x = _shift(args)
    return float(np.sum(x * x - 10 * np.cos(2 * np.pi * x) + 10))


def ackley(args):
    x = _shift(args)
    return float(-20 * np.exp(-0.2 * np.sqrt(np.mean(x * x))) - np.exp(np.mean(np.cos(2 * np.pi * x))) + 20 + np.e)


def rosenbrock(args):
    x = np.asarray(args)
    return float(np.sum(100 * (x[1:] - x[:-1] ** 2) ** 2 + (1 - x[:-1]) ** 2))


SUITE = {
    f"{function.__name__} {n}{' step' if step else ''}": (function, [(-5.0, 5.0, step)] * n)
    for function in (sphere, rastrigin, ackley, rosenbrock)
    for n, step in ((5, None), (10, None), (20, None), (10, 0.01))
}


def load_problem(name):
    """A problem of the built-in suite, or the problem defined in a Python file"""
    if name in SUITE:
        return SUITE[name]
    spec = importlib.util.spec_from_file_location("tuning_problem", name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.cost_function, module.VARIABLES


def run(job):
    """One optimisation. Returns the minimal cost."""
    problem, parameters, seed, budget = job
    from gadapt.ga import GA

    cost_function, variables = load_problem(problem)
    random.seed(seed)
    np.random.seed(seed)
    ga = GA(cost_function=cost_function, exit_check="evaluations", max_evaluations=budget, timeout=10 ** 7, **parameters)
    for variable in variables:
        ga.add(*variable)
    results = ga.execute()
    if not results.success:
        raise RuntimeError(f"{problem}, {parameters}: {results.messages}")
    return results.min_cost


def p_value(baseline, candidate):
    """Paired two-sided test: Wilcoxon signed-rank, or the sign test without SciPy"""
    if np.all(baseline == candidate):
        return 1.0
    try:
        from scipy.stats import wilcoxon

        return float(wilcoxon(baseline, candidate).pvalue)
    except ImportError:
        wins, losses = int(np.sum(candidate < baseline)), int(np.sum(candidate > baseline))
        total = wins + losses
        return min(1.0, 2 * sum(comb(total, i) for i in range(min(wins, losses) + 1)) / 2 ** total)


def holm(p_values):
    """Holm correction for comparing several candidates with the same baseline"""
    order = sorted(range(len(p_values)), key=p_values.__getitem__)
    adjusted, highest = [0.0] * len(p_values), 0.0
    for rank, i in enumerate(order):
        highest = max(highest, min(1.0, (len(p_values) - rank) * p_values[i]))
        adjusted[i] = highest
    return adjusted


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--candidates", required=True, help="JSON file with the parameter sets")
    parser.add_argument("--problem", action="append", help="Python file or built-in problem name; can be repeated")
    parser.add_argument("--budget", type=int, default=10000, help="cost function evaluations per run")
    parser.add_argument("--seeds", default="0:12", help="start:end (end excluded)")
    parser.add_argument("--processes", type=int, default=None)
    parser.add_argument("--out", help="JSON file for the minimal costs of every run")
    args = parser.parse_args()

    candidates = json.loads(Path(args.candidates).read_text(encoding="utf-8"))
    candidates = {"baseline": candidates.pop("baseline", {}), **candidates}
    for name, parameters in candidates.items():
        if RESERVED & parameters.keys():
            parser.error(f"{name}: {sorted(RESERVED & parameters.keys())} are set by this script")
        if DEPRECATED & parameters.keys():
            parser.error(f"{name}: use the _rate and _selection parameters instead of {sorted(DEPRECATED & parameters.keys())}")
    problems = [p if p in SUITE else str(Path(p).resolve()) for p in args.problem or SUITE]
    start, end = (int(x) for x in args.seeds.split(":"))
    seeds = range(start, end)

    # fail on an invalid parameter set before the long runs
    for problem in problems:
        for parameters in candidates.values():
            run((problem, parameters, start, parameters.get("population_size", 32)))

    jobs = [(p, c, s, args.budget) for p in problems for c in candidates.values() for s in seeds]
    # a new process for every run: GAdapt has state which is shared by GA instances
    with Pool(args.processes, maxtasksperchild=1) as pool:
        costs = iter(pool.map(run, jobs, chunksize=1))
    results = {p: {name: [next(costs) for _ in seeds] for name in candidates} for p in problems}

    print(f"budget {args.budget}, seeds {start}:{end}, lower cost is better")
    print("wins / losses against the baseline; p is Holm-corrected within a problem\n")
    totals = {name: [0, 0] for name in candidates if name != "baseline"}
    for problem, by_candidate in results.items():
        baseline = np.array(by_candidate["baseline"])
        print(f"{Path(problem).name}   baseline median {np.median(baseline):.4g}")
        others = {name: np.array(v) for name, v in by_candidate.items() if name != "baseline"}
        for (name, values), p in zip(others.items(), holm([p_value(baseline, v) for v in others.values()])):
            wins, losses = int(np.sum(values < baseline)), int(np.sum(values > baseline))
            verdict = ""
            if p < 0.05 and wins != losses:
                verdict = "BETTER" if wins > losses else "WORSE"
                totals[name][0 if wins > losses else 1] += 1
            print(f"    {name:28s} median {np.median(values):11.4g}   {wins:3d} / {losses:<3d}  p {p:8.3g}  {verdict}")
    print("\nsignificant over all problems (better / worse):")
    for name, (better, worse) in totals.items():
        print(f"    {name:28s} {better} / {worse}")
    if args.out:
        Path(args.out).write_text(json.dumps(results), encoding="utf-8")


if __name__ == "__main__":
    main()
