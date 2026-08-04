"""Optuna TPE optimization over the experiment state machine.

python -m controller.optimize --trials 20
"""

import argparse
import copy
import sys
from pathlib import Path

import optuna
import yaml

from .objective import calculate_score
from .runner import RAN_LAB_DIR, RESULTS_DIR, run_experiment

BASE_SCENARIO = RAN_LAB_DIR / "scenarios" / "baseline.yaml"


def build_objective(base_scenario, results_dir, max_ue):
    def objective(trial):
        scenario = copy.deepcopy(base_scenario)
        scenario["name"] = f"optuna-t{trial.number:03d}"
        scenario["ue"]["count"] = trial.suggest_int("ue_count", 1, max_ue)
        scenario["ue"]["attach_stagger_ms"] = trial.suggest_int(
            "attach_stagger_ms", 0, 1000)
        scenario["traffic"]["parallel_streams"] = trial.suggest_int(
            "parallel_streams", 1, 8)
        scenario["transport_impairment"]["delay_ms"] = trial.suggest_float(
            "delay_ms", 0, 100)
        scenario["transport_impairment"]["loss_percent"] = trial.suggest_float(
            "loss_percent", 0, 5)

        result, _ = run_experiment(scenario, results_dir)
        if result["ue"]["registered"] == 0:
            raise optuna.TrialPruned()
        return calculate_score(result)["score"]
    return objective


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=20)
    parser.add_argument("--max-ue", type=int, default=10)
    parser.add_argument("--scenario", default=str(BASE_SCENARIO))
    parser.add_argument("--results-dir", default=str(RESULTS_DIR))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--storage", default=None,
                        help="e.g. sqlite:///results/optuna.db")
    args = parser.parse_args(argv)

    base = yaml.safe_load(Path(args.scenario).read_text())
    study = optuna.create_study(
        direction="maximize",
        sampler=optuna.samplers.TPESampler(seed=args.seed),
        storage=args.storage, study_name="ran-lab",
        load_if_exists=bool(args.storage))
    study.optimize(build_objective(base, args.results_dir, args.max_ue),
                   n_trials=args.trials)

    print("best_value:", study.best_value)
    print("best_params:", study.best_params)
    return 0


if __name__ == "__main__":
    sys.exit(main())
