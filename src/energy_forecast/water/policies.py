from itertools import product
from zoneinfo import ZoneInfo

from .contracts import Action, Interval, ObservedState, WaterScenario
from .simulation import advance

ACTIONS = tuple(product((0, 1), repeat=2))


def propose(c: WaterScenario, state: ObservedState, row: Interval, policy: str) -> Action:
    if policy == "fixed":
        local = row.time.astimezone(ZoneInfo(c.timezone))
        h, m = local.hour, local.minute
        if c.fixed_actions_by_local_slot:
            return c.fixed_actions_by_local_slot[(60 * h + m) // c.step_minutes]
        return (
            int((h < 6 and m < 30) or 6 <= h < 18 or (h >= 18 and m < 45)),
            int(12 <= h < 18 and h % 2 == 0 and m < 30),
        )
    if policy not in ("level", "tariff"):
        raise ValueError(f"Política desconocida: {policy}")
    band = c.p1_level_band_m3
    if policy == "tariff":
        band = c.p1_cheap_band_m3 if row.price_usd_kwh <= c.cheap_usd_kwh else c.p1_other_band_m3
    return tuple(
        1 if state.volume_m3 < low else 0 if state.volume_m3 > high else old
        for (low, high), old in zip((band, c.p2_level_band_m3), state.on, strict=True)
    )


def supervise(
    c: WaterScenario, s: ObservedState, row: Interval, proposal: Action
) -> tuple[Action | None, str]:
    candidates = []
    reason = ""
    for action in ACTIONS:
        nxt, flow = advance(c, s, row, action)
        issues = list(flow.events)
        if any(on and not ok for on, ok in zip(action, row.available, strict=True)):
            issues.append("unavailable")
        # An already tripped pump must stop even with a residual run obligation.
        for i, ok in enumerate(row.available):
            if not ok and action[i] == 0 and s.on[i]:
                issues = [
                    x
                    for x in issues
                    if x not in (f"trip:{c.pumps[i].id}", f"minimum_duration:{c.pumps[i].id}")
                ]
        if flow.unmet_m3 or flow.overflow_m3:
            issues.append("physical_volume")
        if not issues and action == proposal:
            return action, "accepted"
        if issues and action == proposal:
            reason = ",".join(issues)
        if not issues:
            changes = sum(a != b for a, b in zip(action, s.on, strict=True))
            candidates.append((abs(nxt.volume_m3 - c.target_m3), changes, action))
    return (min(candidates)[-1], reason) if candidates else (None, "no_admissible_action:" + reason)
