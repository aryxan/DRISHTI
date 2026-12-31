"""Pre-adjudication inter-rater agreement evaluator for two independent reviewers.

Computes:
- Exact agreement on `operational_priority_0_to_3_or_insufficient`
- Binary agreement & Cohen's kappa on `insufficient_information` flagging
- Linear & quadratic weighted Cohen's kappa on ordinal tiers (0..3) where both rated numerically
- Binary Cohen's kappa on `immediate_assessment_warranted` & `mandatory_review_opinion`
- Full list of disagreement rows (preserved BEFORE adjudication!)

Usage:
    python -m ai_service.experiments.phase24c.evaluate_agreement --rev1 rev01.csv --rev2 rev02.csv --out agreement.json
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

import numpy as np


def _cohen_kappa_binary(a: list[bool], b: list[bool]) -> float | None:
    if len(a) == 0:
        return None
    n = len(a)
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    pa = sum(a) / n
    pb = sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    if abs(1.0 - pe) < 1e-12:
        return 1.0 if po == 1.0 else 0.0
    return round((po - pe) / (1.0 - pe), 4)


def _weighted_kappa(a: list[int], b: list[int], *, k: int = 4, power: int = 2) -> float | None:
    if len(a) == 0:
        return None
    obs = np.zeros((k, k), dtype=np.float64)
    for x, y in zip(a, b):
        if 0 <= x < k and 0 <= y < k:
            obs[x, y] += 1.0
    n = float(obs.sum())
    if n <= 0:
        return None
    h1 = obs.sum(axis=1)
    h2 = obs.sum(axis=0)
    exp = np.outer(h1, h2) / n
    w = np.zeros((k, k), dtype=np.float64)
    for i in range(k):
        for j in range(k):
            w[i, j] = (abs(i - j) / float(k - 1)) ** power
    denom = float((w * exp).sum())
    if denom <= 1e-12:
        return 1.0 if float((w * obs).sum()) == 0.0 else 0.0
    return round(1.0 - float((w * obs).sum()) / denom, 4)


def _parse_bool(val: str) -> bool | None:
    s = val.strip().lower()
    if s in ("true", "yes", "1"):
        return True
    if s in ("false", "no", "0"):
        return False
    return None


def compute_agreement(rows1: list[dict[str, str]], rows2: list[dict[str, str]]) -> dict[str, Any]:
    m1 = {r["case_id"]: r for r in rows1}
    m2 = {r["case_id"]: r for r in rows2}
    shared_ids = sorted(set(m1) & set(m2))
    if not shared_ids:
        raise ValueError("No overlapping case_id rows between reviewer files.")

    exact_prio = 0
    insuff_a: list[bool] = []
    insuff_b: list[bool] = []
    ord_a: list[int] = []
    ord_b: list[int] = []
    imm_a: list[bool] = []
    imm_b: list[bool] = []
    mand_a: list[bool] = []
    mand_b: list[bool] = []
    disagreements: list[dict[str, Any]] = []
    conf_mat = np.zeros((4, 4), dtype=int)

    for cid in shared_ids:
        r1, r2 = m1[cid], m2[cid]
        p1 = r1.get("operational_priority_0_to_3_or_insufficient", "").strip().lower()
        p2 = r2.get("operational_priority_0_to_3_or_insufficient", "").strip().lower()
        if not p1 or not p2:
            raise ValueError(f"Blank priority rating for case_id='{cid}'. Complete both reviewer CSVs before evaluation.")
        if p1 == p2:
            exact_prio += 1
        i1 = (p1 == "insufficient_information")
        i2 = (p2 == "insufficient_information")
        insuff_a.append(i1)
        insuff_b.append(i2)
        if (not i1) and (not i2):
            v1, v2 = int(p1), int(p2)
            ord_a.append(v1)
            ord_b.append(v2)
            if 0 <= v1 < 4 and 0 <= v2 < 4:
                conf_mat[v1, v2] += 1

        b1, b2 = _parse_bool(r1.get("immediate_assessment_warranted", "")), _parse_bool(r2.get("immediate_assessment_warranted", ""))
        if b1 is not None and b2 is not None:
            imm_a.append(b1)
            imm_b.append(b2)
        mb1, mb2 = _parse_bool(r1.get("mandatory_review_opinion", "")), _parse_bool(r2.get("mandatory_review_opinion", ""))
        if mb1 is not None and mb2 is not None:
            mand_a.append(mb1)
            mand_b.append(mb2)

        if p1 != p2 or b1 != b2 or mb1 != mb2:
            disagreements.append({
                "case_id": cid,
                "rev1_priority": p1,
                "rev2_priority": p2,
                "rev1_immediate": r1.get("immediate_assessment_warranted", ""),
                "rev2_immediate": r2.get("immediate_assessment_warranted", ""),
                "rev1_mandatory_opinion": r1.get("mandatory_review_opinion", ""),
                "rev2_mandatory_opinion": r2.get("mandatory_review_opinion", ""),
                "rev1_reasoning": r1.get("brief_reasoning", ""),
                "rev2_reasoning": r2.get("brief_reasoning", ""),
            })

    return {
        "shared_cases": len(shared_ids),
        "exact_priority_agreement_pct": round(100.0 * exact_prio / len(shared_ids), 2),
        "insufficient_info_agreement_kappa": _cohen_kappa_binary(insuff_a, insuff_b),
        "ordinal_paired_count": len(ord_a),
        "ordinal_linear_weighted_kappa": _weighted_kappa(ord_a, ord_b, power=1),
        "ordinal_quadratic_weighted_kappa": _weighted_kappa(ord_a, ord_b, power=2),
        "ordinal_confusion_matrix_0_to_3": conf_mat.tolist(),
        "immediate_assessment_kappa": _cohen_kappa_binary(imm_a, imm_b),
        "mandatory_review_opinion_kappa": _cohen_kappa_binary(mand_a, mand_b),
        "disagreement_count": len(disagreements),
        "disagreements_pre_adjudication": disagreements,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rev1", type=Path, required=True)
    ap.add_argument("--rev2", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    with args.rev1.open(encoding="utf-8") as f1, args.rev2.open(encoding="utf-8") as f2:
        res = compute_agreement(list(csv.DictReader(f1)), list(csv.DictReader(f2)))
    txt = json.dumps(res, indent=2)
    if args.out:
        args.out.write_text(txt, encoding="utf-8")
    print(txt)


if __name__ == "__main__":
    main()
