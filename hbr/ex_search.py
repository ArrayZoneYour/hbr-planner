"""A bounded, deterministic search over skill roles, not an exhaustive optimizer."""

from collections import Counter
from dataclasses import replace
from itertools import combinations, permutations, product
from math import inf

from .ex_damage import Combat, Scenario
from .ex_flow import limit
from .ex_roles import JOBS
from .ex_turns import Move, simulate


def available(flow, s, j, tag):
    sk = flow.skills[j].get(tag)
    if not sk or s.used[j, tag] >= limit(sk):
        return False
    if s.turn - s.last.get((j, tag), -999) < sk.get("interval_turn", 0):
        return False
    return s.sp[j] >= flow.fee(j, tag, s.morale[j])[1]


def preparations(flow, s, front, actor, threat, extra):
    """Candidate actions for shielded turns. No free passes or early attacks."""

    def can(tag):
        return available(flow, s, actor, tag)

    picks = []
    if actor == "recruit":
        missing = [j for j in JOBS if j not in s.servants]
        if missing:
            # Pass SP to allies that need it soon. A plain invitation is cheaper.
            if can("dance"):
                for target in sorted(missing, key=lambda j: (j not in ("tempo", "field"), s.sp[j]))[
                    :2
                ]:
                    picks.append(("dance", target))
            if can("invite") and (not can("dance") or extra or len(missing) == 1):
                picks.append(("invite", min(missing, key=lambda j: (j != "rush", s.sp[j]))))
        if can("charge") and s.sp[actor] <= 4:
            picks.append(("charge", None))
        if can("brace") and (not missing or threat.lock):
            picks.append(("brace", None))
        if can("guard") and (extra or not picks or not missing):
            picks.append(("guard", None))
    elif actor == "critical":
        if can("flare") and (s.used[actor, "flare"] < 2 or not can("guard")):
            picks.append(("flare", None))
        if can("guard"):
            picks.append(("guard", None))
    elif actor == "field":
        if threat.single and can("taunt"):
            picks.append(("taunt", None))
        if can("wave") and min(s.morale[j] for j in ("field", "finish", "recruit")) < 10:
            picks.append(("wave", None))
        if can("recover") and (not threat.single or not picks):
            picks.append(("recover", None))
    elif actor == "rush":
        if can("warm"):
            target = min(
                ("field", "finish", "recruit", "tempo", "critical", "rush"),
                key=lambda j: (
                    s.morale[j] >= 10,
                    j not in ("field", "finish", "recruit"),
                    s.morale[j],
                ),
            )
            picks.append(("warm", target))
    elif actor == "tempo":
        if (
            not extra
            and can("cheer")
            and s.used[actor, "cheer"] + 2 < limit(flow.skills[actor]["cheer"])
        ):
            picks.append(("cheer", None))
        if (not threat.single or "field" not in front) and can("guard"):
            picks.append(("guard", None))
        else:
            picks.append(("order", None))
    elif actor == "finish":
        if can("morale") and s.morale[actor] < 10:
            picks.append(("morale", None))
        if can("eye") and (extra or s.morale[actor] >= 10 or s.sp[actor] >= 10 or not picks):
            picks.append(("eye", None))
    return picks


def choices(flow, s, front, threat, extra=False):
    actors = s.pending if extra else front
    slots = [preparations(flow, s, front, j, threat, extra) for j in actors]
    for actions in product(*slots):
        cmds = dict(zip(actors, actions))
        if "rush" in front and not extra and cmds.get("field", (None,))[0] != "taunt":
            continue
        yield Move(front, cmds, "extra" if extra else "natural")


def advance(flow, state, plan, counts):
    danger = flow.enemy[state.turn - 1]
    for front in combinations((j for j in JOBS if j not in state.locked), 3):
        if "rush" in front and (not danger.single or "field" not in front):
            continue
        # A guaranteed hit on the next round cannot select an unprotected rush unit.
        if (
            danger.lock
            and state.turn < len(flow.enemy)
            and flow.enemy[state.turn].single
            and not {"field", "rush"}.isdisjoint(front)
        ):
            continue
        start = state.copy()
        flow.begin(start, front)
        for op in choices(flow, start, front, danger):
            base = start.copy()
            try:
                op.play(flow, base)
            except ValueError:
                # Timing-dependent gates (e.g. half DP) may reject only this choice.
                counts["unsafe"] += 1
                continue
            extras = choices(flow, base, front, danger, True) if base.pending else (None,)
            for sub in extras:
                counts["preparations"] += 1
                node = base.copy()
                try:
                    if sub:
                        sub.play(flow, node)
                    flow.receive(node)
                except ValueError:
                    counts["unsafe"] += 1
                    continue
                if node.dp["rush"] < flow.maxdp["rush"]:
                    continue
                tail = [op, replace(sub, enemy=True)] if sub else [replace(op, enemy=True)]
                yield node, plan + tail


def rank(flow, s):
    # Project resources at the next selection, not a later round's SP.
    m = s.copy()
    flow.begin(m, m.front)
    vigor = sum(m.morale[j] for j in ("field", "finish", "recruit"))
    reserves = sum(min(m.sp[j], n) for j, n in zip(JOBS, (6, 14, 8, 14, 17, 19)))
    floors = sorted(m.dp[j] / flow.maxdp[j] for j in JOBS)
    return (
        len(m.servants) * 18
        + min(m.od, 50000) / 550
        + vigor * 2.3
        + min(2, m.used["critical", "flare"]) * 6
        + reserves * 0.76
        + 8 * floors[0]
        + 3 * sum(floors)
        - max(0, 0.5 - floors[0]) * 5
        - 12 * int(m.dp["tempo"] * 2 < flow.maxdp["tempo"])
    )


def varied(pool, width):
    # Preserve different front lines and recruit targets even if their scores tie.
    seen = set()
    counts = Counter()
    keep = []
    more = []
    for _, s, path in sorted(pool, key=lambda x: -x[0]):
        key = (
            s.front,
            s.servants,
            tuple(s.morale.values()),
            tuple(s.sp.values()),
            tuple(s.dp.values()),
            s.od,
            tuple(sorted(s.used.items())),
            s.last.get(("field", "recover")),
        )
        if key in seen:
            continue
        seen.add(key)
        family = (s.front, s.servants, s.used["tempo", "cheer"])
        counts[family] += 1
        if counts[family] <= max(2, width // 8):
            keep.append((s, path))
            if len(keep) == width:
                break
        else:
            more.append((s, path))
    return (keep + more)[:width]


def layers(flow, width, counts):
    nodes = [(flow.initial(), [])]
    for _ in flow.enemy:
        pool = []
        for state, plan in nodes:
            for s, p in advance(flow, state, plan, counts):
                pool.append((rank(flow, s), s, p))
        if not pool:
            break
        nodes = varied(pool, width)
        counts["turns"] += 1
        yield nodes


def ready(flow, state):
    if len(state.servants) < len(JOBS) or state.locked:
        return None
    s = state.copy()
    flow.begin(s, s.front)
    if s.od < 40000 or s.morale["field"] < 8 or s.used["critical", "flare"] < 1:
        return None
    return s


def action_orders(front, commands):
    """Only permute damage dealers. The game resolves support actions first."""
    from .ex_flow import ATTACK

    first = tuple(j for j in front if commands[j][0] not in ATTACK)
    for order in permutations(j for j in front if j not in first):
        yield first + order


def entry_choices(job, full, state):
    # A front-wide extra allows two debuffs by the rush role. A personal extra
    # must be performed by the caster. Consider both action orders when possible.
    if job == "rush":
        if full:
            for a, b in permutations(("expose", "shred")):
                yield (a, None), (b, None)
    elif job == "field":
        if full:
            for utility in ("recover", "wave", "taunt"):
                for a, b in permutations(("zone", utility)):
                    yield (a, None), (b, None)
        else:
            yield ("zone", None), None
    elif job == "tempo":
        if full:
            yield ("cheer", None), ("focus", None)
        else:
            yield ("focus", None), None
    elif job == "recruit":
        for j in ("finish", "tempo", "rush"):
            if state.sp[j] < 20:
                yield ("dance", j), ("blast", None)
        yield ("blast", None), ("blast", None) if full else None
    elif job == "critical":
        yield ("flare", None), ("guard", None) if full else None
    elif job == "finish":
        yield ("execute", None), ("execute", None) if full else None
        if not full:
            yield ("eye", None), ("execute", None)


def stage(flow, state, front, phase, opening, counts):
    full = "tempo" in front and "rush" in front
    for pairs in product(*(entry_choices(j, full, state) for j in front)):
        main = {j: a for j, (a, b) in zip(front, pairs)}
        extra = {j: b for j, (a, b) in zip(front, pairs) if b}
        for order in action_orders(front, main):
            first = Move(order, main, phase, opening, bool(opening))
            s = state.copy()
            counts["setups"] += 1
            try:
                first.play(flow, s)
                ops = [first]
                if extra:
                    sub = Move(order, extra, "extra")
                    sub.play(flow, s)
                    ops.append(sub)
            except ValueError:
                continue
            yield s, ops


def setups(flow, state, counts):
    # Cover all roles before the peak. Test both possible placements of a
    # one-window OD relative to the natural action. Every arrangement must pay.
    for front in combinations(JOBS, 3):
        if ("rush" in front) != ("tempo" in front):
            continue
        other = tuple(j for j in JOBS if j not in front)
        for level, n in enumerate(flow.actions, 1):
            if n != 1 or state.budget < level + len(flow.actions):
                continue
            for before in (True, False):
                pa, pb = (
                    (("od", level), ("natural", 0)) if before else (("natural", 0), ("od", level))
                )
                for half, op in stage(flow, state, front, *pa, counts):
                    for s, tail in stage(flow, half, other, *pb, counts):
                        # Inserting OD after a natural action must not rely on a
                        # just-landed final hit. Leave a real animation to react to.
                        complete = 10000 * len(flow.actions)
                        seq = op + tail
                        if s.od < complete or s.pending or seq[-1].phase != "extra":
                            continue
                        if not any(
                            t in ("blast", "execute", "focus", "shred", "expose", "zone")
                            for t, _ in seq[-1].commands.values()
                        ):
                            continue
                        pre = half.copy()
                        tail[0].play(flow, pre)
                        if pre.od == complete:
                            yield s, seq


def middle(flow):
    # Enumerate sources that can stack destruction, debuff, or refresh
    # timed effects. Distribute them over the available OD windows.
    actions = dict(
        recruit="blast", critical="flare", finish="execute", tempo="focus", rush="barrage"
    )
    windows = flow.actions[-1] - 1
    for assignment in product(combinations(actions, 3), repeat=windows):
        roster = Counter(j for group in assignment for j in group)
        if not actions.keys() <= roster.keys() or roster["rush"] != windows:
            continue
        choices = []
        for group in assignment:
            cmds = {j: (actions[j], None) for j in group}
            choices.append([(f, cmds) for f in action_orders(group, cmds)])
        for order in product(*choices):
            yield [
                Move(f, cmds, "od", len(flow.actions) if i == 0 else 0)
                for i, (f, cmds) in enumerate(order)
            ]


def closers():
    # Preserve both attack orders. A premature kill must not be credited
    # with an attack from a member who has yet to act.
    for a, b in permutations(("recruit", "finish")):
        yield Move(
            ("tempo", a, b),
            {"tempo": ("cheer", None), "recruit": ("blast", None), "finish": ("execute", None)},
            "od",
        )


def scenario_grid(flow):
    r = flow.config["asset"]["random_revision"]
    rolls = (1 - r, 1.0, 1 + r)
    bits = (False, True)
    return [
        Scenario(early, last, late, mastery=master, setup_crits=crits, high_training=trained)
        for early, last, late, master, crits, trained in product(
            rolls, rolls, (True, False), bits, bits, bits
        )
    ]


def candidates(flow, width, counts):
    """Branch on trigger and formation within the existing search limits."""
    variants = list(middle(flow))
    for nodes in layers(flow, width, counts):
        examined = set()
        for base, plan in nodes:
            start = ready(flow, base)
            if start is None:
                continue

            # Prioritize early field deployment and weak points. Still try
            # different debuff orders and SP destinations if one fails.
            def priority(pair):
                end, seq = pair
                windows = [[t for t, _ in op.commands.values()] for op in seq]

                def first(tag):
                    return next(i for i, w in enumerate(windows) if tag in w)

                return (
                    first("zone") + first("expose"),
                    first("focus") > first("execute"),
                    -end.sp["finish"],
                    -sum(end.sp.values()),
                )

            for stage_end, setup in sorted(setups(flow, start, counts), key=priority):
                # Distinct timings, attack order and paid resources matter, even
                # if two proposals happen to have the same total number of hits.
                key = (
                    tuple((m.front, tuple(m.commands.items()), m.phase) for m in setup),
                    tuple(stage_end.sp.values()),
                    tuple(stage_end.morale.values()),
                    min(3, stage_end.used["critical", "flare"]),
                    bool(stage_end.used["finish", "eye"]),
                    bool(stage_end.used["recruit", "brace"]),
                )
                if key in examined:
                    continue
                examined.add(key)
                for sequence in variants:
                    resource = stage_end.copy()
                    try:
                        for op in sequence:
                            op.play(flow, resource)
                    except ValueError:
                        continue
                    for close in closers():
                        try:
                            close.play(flow, resource.copy())
                        except ValueError:
                            continue
                        counts["candidates"] += 1
                        path = plan + setup + sequence + [close]
                        try:
                            rows = simulate(flow, path)
                        except ValueError:
                            # Validate cross-window insertions before scoring this branch.
                            counts["unsafe"] += 1
                            continue
                        yield path, rows
                if len(examined) >= 16:
                    break
            if len(examined) >= 16:
                break


def find(flow, target, width, counts, *, optimize=False, approve=None, fits=None):
    """Prune on the worst simulated score of an accepted candidate only."""
    best = None
    best_score = -1
    grid = scenario_grid(flow)
    for path, rows in candidates(flow, width, counts):
        if fits is not None and not fits(path):
            counts["insufficient_slots"] += 1
            continue
        worst = inf
        for sc in grid:
            counts["simulations"] += 1
            try:
                result = Combat(flow, sc).run(rows)
            except ValueError:
                if not optimize:
                    raise
                counts["unsafe"] += 1
                worst = -1
                break
            if result["last_row"] != len(rows) or len(result["windows"][-1]["casts"]) < 2:
                worst = -1
                break
            worst = min(worst, result["score"])
            if worst <= best_score:
                break
        if worst <= best_score:
            continue
        if approve is not None and not approve(path):
            counts["rejected_proposals"] += 1
            continue
        best_score, best = worst, path
        if not optimize and worst >= target:
            break
    return best
