"""Render README.md from docs/README.template.md and the generated reports.

Every number in the README comes from reports/metrics.json, reports/loadtest_summary.json or
reports/docker_check.json; tests/test_readme_drift.py fails if README.md is out of date.
"""
from __future__ import annotations

import json
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "reports"


def pc(x: float, d: int = 1) -> str:
    return f"{x * 100:.{d}f}%"


def values() -> dict[str, str]:
    m = json.loads((REPORTS / "metrics.json").read_text(encoding="utf-8"))
    lt = json.loads((REPORTS / "loadtest_summary.json").read_text(encoding="utf-8"))
    t, th = m["test"], m["thresholds"]
    P, N = t["positives"], t["negatives"]
    lv = m["list_version"]
    v: dict[str, str] = {
        "folder_date": lv["ofac_folder_date"], "downloaded_utc": lv["downloaded_at_utc"].replace("+00:00", " UTC"),
        "entities": f"{lv['entities']:,}", "names": f"{lv['names']:,}", "list_id": lv["list_id"],
        "review": f"{th['review']:g}", "block": f"{th['block']:g}",
        "alert_budget": pc(th["alert_budget"], 0), "max_false_block": pc(th["max_false_block_rate"], 1),
        "n_pos": f"{P['all']['n']:,}", "n_neg": f"{N['all']['n']:,}",
        "n_fulton": f"{N['fulton_vendors']['n']:,}", "n_congress": f"{N['congress']['n']:,}",
        "recall_rb": pc(P["all"]["recall_review_or_block"]), "recall_b": pc(P["all"]["recall_block"]),
        "recall_exact": pc(P["all"]["recall_exact_baseline"]),
        "fa_all": pc(N["all"]["false_alert_rate"], 2), "fr_all": pc(N["all"]["false_review_rate"], 2),
        "fb_all": pc(N["all"]["false_block_rate"], 2),
        "fa_fulton": pc(N["fulton_vendors"]["false_alert_rate"], 2),
        "fr_fulton": pc(N["fulton_vendors"]["false_review_rate"], 2),
        "fb_fulton": pc(N["fulton_vendors"]["false_block_rate"], 2),
        "fa_congress": pc(N["congress"]["false_alert_rate"], 2),
        "fr_congress": pc(N["congress"]["false_review_rate"], 2),
        "fb_congress": pc(N["congress"]["false_block_rate"], 2),
        "fulton_total": f"{m['workload']['fulton_vendor_names_total']:,}",
        "fulton_reviews": str(m["workload"]["expected_reviews_if_all_fulton_vendors_screened"]),
        "fulton_blocks": str(m["workload"]["expected_blocks_if_all_fulton_vendors_screened"]),
        "alias_full": pc(m["alias_without_alt_csv"]["recall_review_or_block_full_list"]),
        "alias_primary": pc(m["alias_without_alt_csv"]["recall_review_or_block_primary_names_only"]),
        "alias_n": f"{m['alias_without_alt_csv']['n_test']:,}",
        "ivb_n": f"{m['index_vs_brute_force']['sample_positives'] + m['index_vs_brute_force']['sample_negatives']:,}",
        "ivb_agree": pc(m["index_vs_brute_force"]["decision_agreement"]),
        "ivb_recall_i": pc(m["index_vs_brute_force"]["recall_index"]),
        "ivb_recall_b": pc(m["index_vs_brute_force"]["recall_brute_force"]),
        "idx_p50": f"{m['matcher_latency_single_thread']['index_ms']['p50']:.2f}",
        "idx_p99": f"{m['matcher_latency_single_thread']['index_ms']['p99']:.2f}",
        "bf_p50": f"{m['matcher_latency_single_thread']['brute_force_ms']['p50']:.1f}",
        "bf_p99": f"{m['matcher_latency_single_thread']['brute_force_ms']['p99']:.1f}",
        "speedup": f"{m['matcher_latency_single_thread']['brute_force_ms']['p50'] / m['matcher_latency_single_thread']['index_ms']['p50']:.0f}",
        "ab_review": f"{m['ablation_phonetic_on']['thresholds']['review']:g}",
        "ab_recall": pc(m["ablation_phonetic_on"]["test_recall_review_or_block"]),
        "ab_fa": pc(m["ablation_phonetic_on"]["test_false_alert_rate"], 2),
    }
    for d in ("typo", "drop_token", "word_order", "diacritic", "alias"):
        v[f"{d}_n"] = f"{P[d]['n']:,}"
        v[f"{d}_ex"] = pc(P[d]["recall_exact_baseline"])
        v[f"{d}_rb"] = pc(P[d]["recall_review_or_block"])
        v[f"{d}_b"] = pc(P[d]["recall_block"])
    for label in ("light", "saturation"):
        s = lt[label]
        v[f"{label}_users"] = str(s["settings"]["locust_users"])
        v[f"{label}_workers"] = str(s["settings"]["uvicorn_workers"])
        v[f"{label}_secs"] = str(s["settings"]["seconds"])
        for ep, key in (("/screen", "single"), ("/screen/batch (50)", "batch")):
            r = s["results"][ep]
            for f in ("p50_ms", "p95_ms", "p99_ms"):
                v[f"{label}_{key}_{f[:3]}"] = f"{r[f]:g}"
            v[f"{label}_{key}_rps"] = f"{r['rps']:g}"
            v[f"{label}_{key}_req"] = f"{r['requests']:,}"
            v[f"{label}_{key}_fail"] = f"{r['failures']:,}"
    hw = lt["light"]["hardware"]
    v["hw"] = f"{hw['cpu_model']}, {hw['logical_cpus']} logical CPUs, {hw['ram_gb']} GB RAM, Python {hw['python']}"
    dc = json.loads((REPORTS / "docker_check.json").read_text(encoding="utf-8"))
    v["docker_status"] = dc["status"]
    return v


def render() -> str:
    tpl = (ROOT / "docs" / "README.template.md").read_text(encoding="utf-8")
    return Template(tpl).substitute(values())


def main() -> None:
    (ROOT / "README.md").write_text(render(), encoding="utf-8", newline="\n")
    print("README.md rendered")


if __name__ == "__main__":
    main()
