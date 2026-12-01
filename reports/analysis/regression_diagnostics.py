from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.formula.api as smf
from statsmodels.stats.diagnostic import het_breuschpagan

evidence_dir = Path("reports/evidence")
analysis_dir = Path("reports/analysis")

evidence_dir.mkdir(parents=True, exist_ok=True)
analysis_dir.mkdir(parents=True, exist_ok=True)

data = pd.read_csv(analysis_dir / "work_level_growth.csv")

data["subject"] = pd.Categorical(
    data["subject"],
    categories=["science", "technology", "history", "literature"]
)
data["list_name"] = pd.Categorical(
    data["list_name"],
    categories=["RECENTWANT", "TREND"]
)

formula = "growth_pct ~ log_initial + C(subject) * C(list_name)"
model = smf.ols(formula, data=data).fit(cov_type="HC3")

# Explore a transformed absolute-change outcome as a sensitivity analysis.
data["asinh_net_change"] = np.arcsinh(data["net_change"])

alternative = smf.ols(
    "asinh_net_change ~ log_initial + C(subject) * C(list_name)",
    data=data
).fit(cov_type="HC3")

growth = data["growth_pct"]
residuals = model.resid
influence = model.get_influence().summary_frame()

# Identify potentially influential observations.
influence_data = data[
    ["work_key", "subject", "list_name", "initial_count",
     "final_count", "net_change", "growth_pct"]
].copy()

influence_data["studentized_residual"] = influence[
    "student_resid"
].to_numpy()

influence_data["cooks_distance"] = influence[
    "cooks_d"
].to_numpy()

influence_data["leverage"] = influence[
    "hat_diag"
].to_numpy()

influence_data = influence_data.sort_values(
    "cooks_distance", ascending=False
)

influence_path = analysis_dir / "influential_books.csv"
influence_data.head(20).to_csv(influence_path, index=False)

# Statistical diagnostics
shapiro_stat, shapiro_p = stats.shapiro(residuals)
jb = stats.jarque_bera(residuals)

bp_lm, bp_lm_p, bp_f, bp_f_p = het_breuschpagan(
    residuals, model.model.exog
)

output = []
output.append("BILIMTREND - REGRESSION DIAGNOSTICS")
output.append("=" * 65)

output.append("\n1. GROWTH PERCENTAGE DISTRIBUTION")
output.append("=" * 65)
output.append(f"Number of books: {len(data)}")
output.append(f"Zero growth: {(growth == 0).sum()} ({(growth == 0).mean()*100:.2f}%)")
output.append(f"Positive growth: {(growth > 0).sum()} ({(growth > 0).mean()*100:.2f}%)")
output.append(f"Negative growth: {(growth < 0).sum()} ({(growth < 0).mean()*100:.2f}%)")
output.append(f"Mean: {growth.mean():.4f}%")
output.append(f"Median: {growth.median():.4f}%")
output.append(f"Standard deviation: {growth.std():.4f}")
output.append(f"Skewness: {stats.skew(growth):.4f}")
output.append(f"Excess kurtosis: {stats.kurtosis(growth):.4f}")
output.append("\nGrowth percentage quantiles:")
output.append(growth.quantile(
    [0, .01, .05, .25, .50, .75, .95, .99, 1]
).to_string())

output.append("\n2. ABSOLUTE CHANGE DISTRIBUTION")
output.append("=" * 65)
output.append(data["net_change"].describe(
    percentiles=[.01, .05, .25, .50, .75, .95, .99]
).to_string())
output.append(f"Absolute-change skewness: {stats.skew(data['net_change']):.4f}")
output.append(f"Books with zero absolute change: {(data['net_change'] == 0).sum()}")

output.append("\n3. GROWTH MODEL RESIDUAL DIAGNOSTICS")
output.append("=" * 65)
output.append(f"Shapiro-Wilk statistic: {shapiro_stat:.6f}")
output.append(f"Shapiro-Wilk p-value: {shapiro_p:.8g}")
output.append(f"Jarque-Bera statistic: {jb.statistic:.4f}")
output.append(f"Jarque-Bera p-value: {jb.pvalue:.8g}")
output.append(f"Breusch-Pagan LM statistic: {bp_lm:.4f}")
output.append(f"Breusch-Pagan LM p-value: {bp_lm_p:.8g}")
output.append(f"Breusch-Pagan F statistic: {bp_f:.4f}")
output.append(f"Breusch-Pagan F p-value: {bp_f_p:.8g}")

output.append("\n4. INFLUENTIAL OBSERVATIONS")
output.append("=" * 65)
output.append(f"Maximum Cook's distance: {influence['cooks_d'].max():.6f}")
output.append(f"Mean Cook's distance: {influence['cooks_d'].mean():.6f}")
output.append(f"Books with Cook's distance > 4/n: {(influence['cooks_d'] > 4/len(data)).sum()}")
output.append("\nTop 10 observations by Cook's distance:")
output.append(influence_data.head(10).to_string(index=False))

output.append("\n5. ALTERNATIVE OUTCOME: ASINH(NET CHANGE)")
output.append("=" * 65)
output.append("This transforms absolute count changes while retaining negative values.")
output.append(alternative.summary().as_text())

output.append("\n6. INTERPRETATION CAUTION")
output.append(
    "These diagnostics do not automatically identify a final model. "
    "A significant normality test is not, by itself, a reason to reject "
    "OLS with robust standard errors. However, severe skewness, influential "
    "observations, and a large zero-growth proportion require careful "
    "interpretation. The asinh model is a sensitivity analysis, not a "
    "replacement selected solely because its results look better."
)

report = "\n".join(output)

report_path = evidence_dir / "regression_diagnostics.txt"
report_path.write_text(report, encoding="utf-8")

print(report)
print(f"\nDiagnostic report saved: {report_path}")
print(f"Influential observations saved: {influence_path}")
