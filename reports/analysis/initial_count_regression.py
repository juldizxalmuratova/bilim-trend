from pathlib import Path
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

evidence_dir = Path("reports/evidence")
analysis_dir = Path("reports/analysis")

evidence_dir.mkdir(parents=True, exist_ok=True)
analysis_dir.mkdir(parents=True, exist_ok=True)

files = sorted(Path("data/raw").glob("*/*/observations.csv"))

if not files:
    raise FileNotFoundError("No daily observation files found.")

df = pd.concat(
    [pd.read_csv(file) for file in files],
    ignore_index=True
)

cohort = pd.read_csv("data/cohort/cohort_frozen.csv")

df["obs_date"] = pd.to_datetime(df["obs_date"])
df["want_to_read_count"] = pd.to_numeric(
    df["want_to_read_count"], errors="coerce"
)

wide = df.pivot(
    index="work_key",
    columns="obs_date",
    values="want_to_read_count"
).sort_index(axis=1)

if wide.isna().any().any():
    raise ValueError("Missing values found in the observation panel.")

if wide.shape[1] < 2:
    raise ValueError("At least two observation dates are required.")

first = wide.iloc[:, 0]
last = wide.iloc[:, -1]

results = pd.DataFrame({
    "work_key": wide.index,
    "initial_count": first.to_numpy(),
    "final_count": last.to_numpy(),
    "net_change": (last - first).to_numpy(),
    "growth_pct": ((last - first) / first * 100).to_numpy()
})

results = results.merge(
    cohort[["work_key", "subject", "list_name"]],
    on="work_key",
    how="left",
    validate="one_to_one"
)

if results["subject"].isna().any():
    raise ValueError("Some works could not be matched to the cohort.")

if (results["initial_count"] <= 0).any():
    raise ValueError("Initial counts must be positive.")

results["log_initial"] = np.log1p(results["initial_count"])

results["subject"] = pd.Categorical(
    results["subject"],
    categories=["science", "technology", "history", "literature"]
)

results["list_name"] = pd.Categorical(
    results["list_name"],
    categories=["RECENTWANT", "TREND"]
)

model1 = smf.ols(
    "growth_pct ~ log_initial + C(subject) + C(list_name)",
    data=results
).fit(cov_type="HC3")

model2 = smf.ols(
    "growth_pct ~ log_initial + C(subject) * C(list_name)",
    data=results
).fit(cov_type="HC3")

output = []

output.append("BILIMTREND - INITIAL COUNT REGRESSION ANALYSIS")
output.append("=" * 65)
output.append(
    f"Observation period: {wide.columns.min().date()} "
    f"to {wide.columns.max().date()}"
)
output.append(f"Number of daily files: {len(files)}")
output.append(f"Number of works: {len(results)}")
output.append(f"Number of observations: {len(df)}")

output.append("\nMODEL 1: ADDITIVE MODEL")
output.append("=" * 65)
output.append(model1.summary().as_text())

output.append("\nMODEL 2: SUBJECT × SELECTION LIST INTERACTION")
output.append("=" * 65)
output.append(model2.summary().as_text())

output.append("\nMODEL COMPARISON")
output.append("=" * 65)
output.append(f"Model 1 R-squared: {model1.rsquared:.4f}")
output.append(f"Model 2 R-squared: {model2.rsquared:.4f}")
output.append(f"Model 1 AIC: {model1.aic:.2f}")
output.append(f"Model 2 AIC: {model2.aic:.2f}")

output.append("\nDATA SUMMARY")
output.append("=" * 65)
output.append(
    results.groupby(["subject", "list_name"], observed=True)
    ["growth_pct"]
    .agg(["count", "median", "mean", "std"])
    .round(4)
    .to_string()
)

output.append("\nIMPORTANT LIMITATION")
output.append(
    "These are observational comparisons within a selected cohort. "
    "The regression does not establish causation. Growth percentage "
    "may be skewed and contain many zero values. Residual diagnostics "
    "and model assumptions require further inspection."
)

report = "\n".join(output)

report_path = evidence_dir / "initial_count_regression.txt"
data_path = analysis_dir / "work_level_growth.csv"

report_path.write_text(report, encoding="utf-8")
results.to_csv(data_path, index=False)

print(report)
print(f"\nResults saved: {report_path}")
print(f"Analysis dataset saved: {data_path}")
print(f"Analysis script: {analysis_dir / 'initial_count_regression.py'}")
