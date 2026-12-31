"""Generate Phase 23 comparison plots (runs in ai_service/experiments/.venv)."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

OUT_DIR = Path(__file__).resolve().parent
PLOTS_DIR = OUT_DIR / "plots"
SUMMARY_PATH = OUT_DIR / "phase23_live_v13_vs_v14.json"
OFFLINE_PATH = OUT_DIR / "phase23_offline_summary.json"


def main() -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    live = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    off = json.loads(OFFLINE_PATH.read_text(encoding="utf-8"))

    v13 = live["v1_3_baseline"]
    v14 = live["v1_4_candidate_fixed_260"]

    # 1. Acceptance / Retry / Fallback comparison (v1.3 vs v1.4)
    fig, ax = plt.subplots(figsize=(8.5, 4.8))
    labels = ["First-attempt\nacceptance (%)", "Final grounded\nacceptance (%)", "Held-out final\nacceptance (%)", "Fallback\nrate (%)"]
    vals_13 = [v13["first_attempt_pct"], v13["final_accept_pct"], v13["held_out_final_accept_pct"], v13["fallback_rate_pct"]]
    vals_14 = [v14["first_attempt_pct"], v14["final_accept_pct"], v14["held_out_final_accept_pct"], v14["fallback_rate_pct"]]
    x = np.arange(len(labels))
    w = 0.35
    b1 = ax.bar(x - w / 2, vals_13, w, label="v1.3 (baseline)", color="#64748b")
    b2 = ax.bar(x + w / 2, vals_14, w, label="v1.4 (Phase 23 candidate)", color="#0284c7")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Percentage (%)")
    ax.set_ylim(0, 115)
    ax.set_title("DRISHTI Phase 23 (Synthetic, n=156): v1.3 vs v1.4 Reliability")
    ax.legend()
    for bars in (b1, b2):
        for bar in bars:
            h = bar.get_height()
            ax.annotate(f"{h:.1f}%", xy=(bar.get_x() + bar.get_width() / 2, h), xytext=(0, 3), textcoords="offset points", ha="center", fontsize=8.5)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "phase23_v13_vs_v14_reliability.png", dpi=150)
    plt.close(fig)

    # 2. Latency & Narrative Depth comparison
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.5))
    lat_labels = ["p50", "p95", "max"]
    lat_13 = [v13["latency_p50_ms"], v13["latency_p95_ms"], v13["latency_max_ms"]]
    lat_14 = [v14["latency_p50_ms"], v14["latency_p95_ms"], v14["latency_max_ms"]]
    x2 = np.arange(len(lat_labels))
    ax1.bar(x2 - w / 2, lat_13, w, label="v1.3", color="#64748b")
    ax1.bar(x2 + w / 2, lat_14, w, label="v1.4", color="#0284c7")
    ax1.axhline(3000, color="#f59e0b", linestyle="--", linewidth=1.2, label="p95 target (3.0s)")
    ax1.axhline(4200, color="#dc2626", linestyle="--", linewidth=1.2, label="Service deadline (4.2s)")
    ax1.set_xticks(x2)
    ax1.set_xticklabels(lat_labels)
    ax1.set_ylabel("Latency (ms)")
    ax1.set_title("End-to-End Request Latency (ms)")
    ax1.legend(fontsize=8)
    ax1.grid(axis="y", alpha=0.3)

    # Per-stratum avg body words for v1.4 vs v1.3
    strata = sorted(v14["per_stratum"].keys())
    short_s = [s.replace("_", "\n") for s in strata]
    w13 = [v13["per_stratum"].get(s, {}).get("avg_words", 0) for s in strata]
    w14 = [v14["per_stratum"][s]["avg_words"] for s in strata]
    xs = np.arange(len(strata))
    ax2.barh(xs - 0.18, w13, 0.36, label="v1.3", color="#64748b")
    ax2.barh(xs + 0.18, w14, 0.36, label="v1.4", color="#0284c7")
    ax2.set_yticks(xs)
    ax2.set_yticklabels([s.replace("_", " ") for s in strata], fontsize=7.5)
    ax2.set_xlabel("Avg Narrative Words (excl. footer)")
    ax2.set_title("Narrative Body Depth by Category")
    ax2.legend(fontsize=8)
    ax2.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "phase23_latency_and_depth.png", dpi=150)
    plt.close(fig)

    # 3. Concurrency scaling (c=1, 2, 4, 8)
    conc = live["concurrency_v14"]
    c_keys = ["c=1", "c=2", "c=4", "c=8"]
    fig, ax = plt.subplots(figsize=(8.2, 4.6))
    xc = np.arange(len(c_keys))
    p95_c = [conc[k]["p95_ms"] for k in c_keys]
    max_c = [conc[k]["max_ms"] for k in c_keys]
    fb_c = [conc[k]["fallback_count"] for k in c_keys]
    ax.bar(xc - 0.18, p95_c, 0.35, label="p95 latency (ms)", color="#0284c7")
    ax.bar(xc + 0.18, max_c, 0.35, label="max latency (ms)", color="#0f766e")
    ax.axhline(4200, color="#dc2626", linestyle="--", linewidth=1.2, label="Service deadline (4.2s)")
    ax.axhline(3000, color="#f59e0b", linestyle="--", linewidth=1.2, label="p95 target (3.0s)")
    for i, k in enumerate(c_keys):
        ax.annotate(f"fb={fb_c[i]}/{conc[k]['requests']}", xy=(xc[i], max(p95_c[i], max_c[i])), xytext=(0, 5), textcoords="offset points", ha="center", fontsize=8.5, fontweight="bold")
    ax.set_xticks(xc)
    ax.set_xticklabels(c_keys)
    ax.set_ylabel("Latency (ms)")
    ax.set_ylim(0, 5000)
    ax.set_title("Phase 23 v1.4 Concurrency & Deadline Protection (max_conc=2, queue=4)")
    ax.legend(fontsize=8.5)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "phase23_concurrency_scaling.png", dpi=150)
    plt.close(fig)

    # 4. Offline 1,500-case score distribution & HR% per stratum
    ps = off["per_stratum"]
    st_names = list(ps.keys())
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.8))
    y = np.arange(len(st_names))
    means = [ps[s]["score_mean"] for s in st_names]
    mins = [ps[s]["score_min"] for s in st_names]
    maxs = [ps[s]["score_max"] for s in st_names]
    ax1.errorbar(means, y, xerr=[np.array(means) - np.array(mins), np.array(maxs) - np.array(means)], fmt="o", color="#0284c7", capsize=3)
    ax1.axvline(70, color="#dc2626", linestyle="--", linewidth=1.1, label="High-priority threshold (70)")
    ax1.set_yticks(y)
    ax1.set_yticklabels([s.replace("_", " ") for s in st_names], fontsize=8)
    ax1.set_xlabel("Deterministic Threat Score (provisional-v0.2)")
    ax1.set_title("1,500 Synthetic Cases: Score Range & Mean")
    ax1.legend(fontsize=8)
    ax1.grid(axis="x", alpha=0.3)

    hr_pcts = [ps[s]["hr_required_pct"] for s in st_names]
    ax2.barh(y, hr_pcts, color="#f59e0b")
    for i, pct in enumerate(hr_pcts):
        ax2.text(min(pct + 1.5, 102), y[i], f"{pct:.1f}%", va="center", fontsize=7.5)
    ax2.set_yticks(y)
    ax2.set_yticklabels([""] * len(st_names))
    ax2.set_xlim(0, 118)
    ax2.set_xlabel("Mandatory Human Review (%)")
    ax2.set_title("Mandatory Human Review Rate (Locked Policy)")
    ax2.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "phase23_offline_1500_overview.png", dpi=150)
    plt.close(fig)

    print("Generated 4 plots in", PLOTS_DIR)


if __name__ == "__main__":
    main()
