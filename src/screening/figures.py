"""Charts from reports/metrics.json and reports/threshold_sweep.csv."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "reports"
LABELS = {"word_order": "Word order\nchanged", "drop_token": "One word\ndropped", "typo": "One-letter\ntypo",
          "diacritic": "Accents\nadded", "alias": "Alias\n(alt.csv)"}


def main() -> None:
    m = json.loads((REPORTS / "metrics.json").read_text())
    th = m["thresholds"]
    pos = m["test"]["positives"]
    sweep = pd.read_csv(REPORTS / "threshold_sweep.csv")
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 5.2), gridspec_kw={"width_ratios": [1.25, 1]})

    order = ["typo", "drop_token", "word_order", "diacritic", "alias"]
    x = range(len(order))
    w = 0.27
    series = [("recall_exact_baseline", "Exact match on normalised name (baseline)", "#b0b0b0"),
              ("recall_review_or_block", f"Review or block (score >= {th['review']:g})", "#1f77b4"),
              ("recall_block", f"Block (score >= {th['block']:g})", "#d62728")]
    for i, (k, lab, c) in enumerate(series):
        vals = [pos[d][k] for d in order]
        bars = a1.bar([xi + (i - 1) * w for xi in x], vals, w, label=lab, color=c)
        for b, v in zip(bars, vals):
            a1.text(b.get_x() + b.get_width() / 2, v + 0.01, f"{v:.0%}", ha="center", va="bottom", fontsize=7.5)
    a1.set_xticks(list(x), [f"{LABELS[d]}\nn={pos[d]['n']:,}" for d in order], fontsize=8.5)
    a1.set_ylim(0, 1.38)
    a1.set_yticks([0, 0.2, 0.4, 0.6, 0.8, 1.0])
    a1.set_ylabel("Share of damaged SDN names caught (correct entity)")
    a1.set_title("Recall on scripted damage to real OFAC SDN names (test half)", fontsize=10.5)
    a1.legend(fontsize=8, loc="upper left", ncol=1, frameon=False)

    a2.plot(sweep["false_alert_test"] * 100, sweep["recall_test"] * 100, "-", color="#1f77b4", label="Test half")
    a2.plot(sweep["false_alert_train"] * 100, sweep["recall_train"] * 100, "--", color="#7f7f7f", label="Train half")
    for t, c, lab in ((th["review"], "#1f77b4", "review"), (th["block"], "#d62728", "block")):
        row = sweep.loc[(sweep["threshold"] - t).abs().idxmin()]
        a2.plot(row["false_alert_test"] * 100, row["recall_test"] * 100, "o", color=c, ms=8)
        a2.annotate(f"{lab} >= {t:g}\nrecall {row['recall_test']:.1%}, false alerts {row['false_alert_test']:.2%}",
                    (row["false_alert_test"] * 100, row["recall_test"] * 100), textcoords="offset points",
                    xytext=(12, -28) if lab == "block" else (-60, -75), fontsize=8,
                    arrowprops={"arrowstyle": "-", "color": c, "lw": 0.8})
    a2.set_xscale("symlog", linthresh=0.1)
    a2.set_xlabel("False alerts on real non-sanctioned names, % (Fulton vendors + Congress)")
    a2.set_ylabel("Recall on damaged SDN names, %")
    a2.set_title("Threshold trade-off (thresholds chosen on the train half)", fontsize=10.5)
    a2.grid(alpha=0.3)
    a2.legend(fontsize=8, loc="lower right")
    lv = m["list_version"]
    fig.suptitle(f"OFAC SDN list folder {lv['ofac_folder_date']}, downloaded {lv['downloaded_at_utc'][:10]}; "
                 f"{lv['entities']:,} entries, {lv['names']:,} names", fontsize=9, color="#555")
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    out = REPORTS / "figures"
    out.mkdir(exist_ok=True)
    fig.savefig(out / "recall_and_tradeoff.png", dpi=150)
    print("wrote", out / "recall_and_tradeoff.png")


if __name__ == "__main__":
    main()
