"""Recompute the two plots, Table B3 checks and paired restart experiment.

Usage: python reproduce.py                       # uses the adjacent rounds.csv
       python reproduce.py --source /path/to/manifest   # rebuild CSV from v1.0
       python reproduce.py --plots               # also rebuild curves.js

Data: Yufa Zhou et al. (2026), Scaling Laws for Autoresearch Agents, CC BY 4.0.
https://huggingface.co/datasets/MasterZhou/autoresearch-scaling/tree/v1.0/manifest
https://creativecommons.org/licenses/by/4.0/
rounds.csv is a 40-run, numeric/ID-only extract from experiments and runs.
Methods follow the authors' scripts/reproduce_laws.py and
scripts/reproduce_schedule_transfer.py at commit 8b180c9.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize

HERE = Path(__file__).resolve().parent
CSV = HERE / "rounds.csv"
GROUPS = {"p1-vliw": "session", "plateau-stock": "plateau_refresh",
          "stateless-stock": "refresh_every_1", "vliw-branch-322": "branch_session"}


def extract(src):
    runs = pd.read_parquet(src / "runs.parquet")
    rows = pd.read_parquet(src / "experiments.parquet")
    keep = runs.usable & (runs.task == "vliw") & (runs.model == "claude-haiku-5-5")
    keep &= runs.arm == runs.stage.map(GROUPS)
    sel = rows.merge(runs.loc[keep, ["run_uid", "start_score"]], validate="many_to_one")
    cols = ["stage", "run_id", "round", "start_score", "changed", "search_score",
            "best_after", "generated_tokens"]
    assert (sel.generated_tokens == sel.thinking_tokens + sel.output_tokens).all()
    sel[cols].sort_values(cols[:3]).to_csv(CSV, index=False, float_format="%.0f", lineterminator="\n")


def load():
    df = pd.read_csv(CSV).sort_values(["stage", "run_id", "round"])
    runs = df.groupby(["stage", "run_id"])
    assert len(df) == 3880 and runs.ngroups == 40
    assert (runs.cumcount() + 1 == df["round"]).all()
    df["W"] = runs.generated_tokens.cumsum()
    df["prev"] = runs.best_after.shift().fillna(df.start_score)
    df["gain"] = df.prev - df.best_after
    assert (df.gain >= 0).all()
    return [df.loc[df.stage == s] for s in GROUPS]


def compare(solo, stall):
    # For Fig. 4, average across runs at each round, then interpolate.
    a, b = [d.groupby("round")[["W", "best_after"]].mean() for d in (solo, stall)]
    w, loss = a.loc[120]
    val = np.interp(w, b.W, b.best_after)
    print(f"Round 120: {loss:.4f} vs {b.loc[120,'best_after']:.4f}, gap {loss-b.loc[120,'best_after']:.4f}")
    print(f"W={w:.3f}: {loss:.4f} vs {val:.4f}, gap {loss-val:.4f}")
    print("Fraction of changed submissions and average generation per round:")
    print(solo.groupby(pd.cut(solo["round"], [0,10,30,60,90,120]), observed=True)
          [["changed", "generated_tokens"]].mean().round(4))
    return [d.reset_index().values.tolist() for d in (a, b)]


def at_work(d, grid):
    # Table B3 uses a different estimand. At each budget, use only completed
    # submissions per run. A run that never reached that budget is excluded.
    values = []
    for _, r in d.groupby("run_id"):
        k = np.searchsorted(r.W.to_numpy(), grid, side="right")
        scores = np.r_[r.start_score.iloc[0], r.best_after.to_numpy()][k]
        values.append(np.where(grid <= r.W.iloc[-1], scores, np.nan))
    return np.nanmean(values, axis=0), np.isfinite(values).sum(axis=0)


def fit(solo):
    t = solo[solo.W.between(250000, 630000) & (solo.prev < 2500) & (solo.generated_tokens > 0)]
    y = t.gain.to_numpy()
    w = t.generated_tokens.to_numpy() / 1e5
    prev = t.prev.to_numpy()
    print(f"Training: {len(y)} rounds, {(y == 0).sum()} zero gains")
    # Profile out nu: the fitted means must add to the observed total gain.
    def objective(params):
        floor, q = params
        scale = w * (prev - floor) ** q
        mu = scale * (y.sum() / scale.sum())
        return (mu - y * np.log(mu)).sum()

    result = minimize(objective, [1000., 2.], method="Nelder-Mead",
                      bounds=[(850., prev.min()-1.), (1.05, 3.5)])
    if not result.success:
        raise RuntimeError(result.message)
    floor, q = result.x
    nu = y.sum() / (w * (prev - floor)**q).sum()
    start = at_work(solo, np.array([250000]))[0][0]
    print(f"L*={floor:.4f}, q={q:.5f}, nu={nu:.7f} per 100k, L(250k)={start:.2f}")

    def forecast(budgets):
        extra = (budgets - 250000) / 1e5
        return floor + ((start - floor)**(1-q) + (q-1)*nu*extra)**(1/(1-q))
    return forecast


def evaluate(d, predict):
    end = d.groupby("run_id").W.max().quantile(.25)
    grid = np.geomspace(250000, end, 35)
    observed, count = at_work(d, grid)
    assert count.min() >= 3
    pred = predict(grid)
    sq = (pred - observed)**2
    print(d.stage.iloc[0], f"end={end:.1f}, n={count[-1]}, observed={observed[-1]:.2f}, "
          f"predicted={pred[-1]:.2f}, error={pred[-1]-observed[-1]:+.2f}")
    print(f"RMSE={sq.mean()**.5:.2f}, first point share={sq[0]/sq.sum():.2%}, "
          f"RMSE beyond 630k={sq[grid>630000].mean()**.5:.2f}")
    return np.column_stack((grid, observed, pred, count)).round(5).tolist()


def pairs(solo, branch):
    def get(d, r, col):
        return d.loc[d["round"] == r].set_index("run_id")[col].rename(index=lambda x: int(x.split("-")[1])).sort_index()
    assert get(solo, 60, "best_after").equals(get(branch, 1, "start_score"))
    diff = get(solo, 90, "best_after") - get(branch, 30, "best_after")
    print(f"Paired wins: {(diff>0).sum()}/{len(diff)}, mean={diff.mean():.4f}, "
          f"median={diff.median()}, range={diff.min()}..{diff.max()}")


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--source", type=Path)
    args.add_argument("--plots", action="store_true")
    config = args.parse_args()
    if config.source:
        extract(config.source)
    solo, stall, every, branch = load()
    curves = compare(solo, stall)
    pred = fit(solo)
    forecasts = [evaluate(d, pred) for d in (stall, every)]
    pairs(solo, branch)
    if config.plots:
        data = json.dumps(dict(curves=curves, forecasts=forecasts), separators=(",", ":"))
        (HERE / "curves.js").write_text(
            "// Generated by reproduce.py from Zhou et al., v1.0 (CC BY 4.0)\n"
            "// https://huggingface.co/datasets/MasterZhou/autoresearch-scaling\n"
            "window.searchCurves = " + data + ";\n", encoding="utf-8")
