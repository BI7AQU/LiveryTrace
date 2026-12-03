"""Livery prediction: turn a timetable into a ranked "worth shooting" list.

Three confidence tiers, because a timetable row often has no registration:
  confirmed - registration known and present in the livery registry
  likely    - no registration in the feed, but this flight number recently
              carried a liveried airframe (local history table) -> a forecast
  watch     - rare type / cargo operator, no livery evidence yet
"""
from __future__ import annotations

from typing import Any

from .. import config, db
from ..data import type_scores

TIER_RANK = {"confirmed": 3, "likely": 2, "watch": 1, "normal": 0}


def build(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cfg = config.load()["score"]
    regs = [r.get("reg") for r in rows if r.get("reg")]
    liveries = db.livery_map(regs)

    missing = [r["flight_no"] for r in rows if not r.get("reg")]
    forecasts = db.predict_regs(list({f for f in missing if f}))
    forecast_regs = [f["reg"] for f in forecasts.values()]
    forecast_liveries = db.livery_map(forecast_regs)

    seen: set[tuple] = set()
    out: list[dict[str, Any]] = []
    for row in rows:
        key = (row.get("flight_no"), row.get("mode"), row.get("time_utc"))
        if key in seen:
            continue
        seen.add(key)
        out.append(_score(row, liveries, forecasts, forecast_liveries, cfg))

    out.sort(key=lambda f: (-TIER_RANK[f["tier"]], -f["score"],
                            f["time_utc"] or 0))
    return out


def _score(
    row: dict[str, Any],
    liveries: dict[str, dict],
    forecasts: dict[str, dict],
    forecast_liveries: dict[str, dict],
    cfg: dict[str, Any],
) -> dict[str, Any]:
    reg = (row.get("reg") or "").upper()
    fno = (row.get("flight_no") or "").upper()
    typecode = row.get("type") or ""
    airline = row.get("airline") or ""

    score = type_scores.type_score(typecode)
    reasons: list[str] = []
    tier = "normal"
    livery: dict | None = None
    predicted_reg = ""

    if score >= 70:
        reasons.append(f"珍稀机型 {typecode}")
    elif score >= 40:
        reasons.append(f"少见机型 {typecode}")

    if type_scores.is_cargo(airline):
        score += 10
        reasons.append("货机")

    if reg and reg in liveries:
        livery = liveries[reg]
        score += cfg["livery_weight"]
        tier = "confirmed"
        reasons.insert(0, f"涂装库命中：{livery['livery']}")
    elif not reg:
        fc = forecasts.get(fno)
        if fc and fc["reg"] in forecast_liveries:
            predicted_reg = fc["reg"]
            livery = forecast_liveries[predicted_reg]
            score += cfg["predicted_livery_weight"]
            tier = "likely"
            reasons.insert(0, f"预测涂装：{livery['livery']}（该航班近期常用 {predicted_reg}）")
        elif score >= cfg["watch_threshold"]:
            tier = "watch"
        if not reg:
            reasons.append("时刻表未给注册号")
    elif score >= cfg["watch_threshold"]:
        tier = "watch"

    return {
        **row,
        "reg": reg,
        "predicted_reg": predicted_reg,
        "tier": tier,
        "score": score,
        "reasons": reasons,
        "livery": livery,
        "photo_reg": reg or predicted_reg,
    }
