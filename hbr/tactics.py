"""Bounded team and turn search. Ranking heuristics never supply damage or resources."""

from collections import Counter
from heapq import nlargest
from itertools import combinations, permutations

from .abilities import DEBUFFS, HEALS, element, match_style
from .battle import Roll
from .combat import stat_value
from .ex_candidates import ELEMENTS
from .score import calculator


def attributes(m, panel, focus):
    """Rate reusable capabilities. Team composition is independent of actor IDs."""
    values = Counter()
    for sk in m.skills.values():
        if sk.key.startswith("Accessory"):
            continue
        if (
            sum(
                p["skill_type"] in DEBUFFS and (not element(p) or element(p) == focus)
                for p in sk.raw["parts"]
            )
            > 1
            and sk.extra
        ):
            values["combo"] = 1
        for p in sk.raw["parts"]:
            attr = element(p)
            if attr and focus in ELEMENTS and attr != focus:
                continue
            if focus and not match_style(p, [focus]):
                continue
            kind = p["skill_type"]
            if p is sk.attack:
                if focus and focus not in (attr, p["type"]):
                    continue
                stat = stat_value(panel, p["parameters"])
                strength = (stat / 500) ** 3 * p["power"][0] / 6000
                dr = (
                    p["value"][0]
                    if kind == "DamageRateChangeAttackSkill"
                    else p["multipliers"]["dr"]
                )
                values["power"] = max(values["power"], strength * p["multipliers"]["hp"])
                values["destroy"] = max(values["destroy"], dr / 25 * min(1, strength + 0.3))
                continue
            if kind == "AdditionalTurn":
                values["extra"] = max(values["extra"], 1.2 if sk.extra == "front" else 0.4)
            elif kind in DEBUFFS:
                key = kind if not attr else "element"
                values[key] = max(values[key], p["power"][0] * 1.7)
            elif kind == "Zone":
                values[kind] = max(values[kind], p["power"][0] - 1)
            elif p["target_type"] != "Self":
                area = (
                    1.0
                    if p["target_type"] in ("AllyAll", "AllyFront", "AllyAllWithoutSelf")
                    else 0.45
                )
                if kind in HEALS:
                    values["heal"] = max(values["heal"], p["power"][1] / 2200 * area)
                elif kind == "HealSp":
                    values[kind] = max(values[kind], p["power"][0] / 5 * area)
                elif kind == "Funnel":
                    values[kind] = max(values[kind], p["power"][0] * p["value"][0] * area)
                elif kind in ("AttackUp", "MindEye", "CriticalRateUp", "CriticalDamageUp"):
                    key = ("element_" if attr else "") + kind
                    values[key] = max(values[key], p["power"][0] * area)
                elif kind == "Morale":
                    values[kind] = max(values[kind], p["power"][0] * 0.18 * area)
    if focus and m.gauge == focus:
        values["gauge"] = 3
    if focus and m.mark == focus:
        values["mark"] = 2.5
    return values


def parties(arm, members, focus, mixed, *, optimize=False):
    candidates = {}
    for sid, m in members.items():
        if not mixed and focus in ELEMENTS and focus not in m.card["elements"]:
            continue
        try:
            panel = arm.naked(sid)
        except ValueError:
            continue
        features = attributes(m, panel, focus)
        # A sixth member need not attack the focused weakness.
        candidates[sid] = features
    seen = set()
    # Prefer a combination of useful effects in a single action.
    weights = ((1.5, 1, 1), (2.5, 0.75, 0), (0.85, 1.45, 0), (1.9, 1.2, 1))
    for damage, support, combined in weights[: 4 if optimize else 2]:
        chosen = []
        known = Counter()
        remaining = dict(candidates)
        while len(chosen) < 6 and remaining:

            def utility(k):
                f = remaining[k]
                if not chosen:
                    return f["power"] * (1 + 0.3 * f["Funnel"]) + f["destroy"] if f["power"] else 0
                d = damage * (f["power"] * 0.65 + max(0, f["destroy"] - known["destroy"]))
                d += (
                    f["power"] * 0.8
                    if sum(candidates[m.style]["power"] > 0.4 for m in chosen) < 2
                    else 0
                )
                new = sum(
                    (max(0, v - known[x]) + 0.15 * v)
                    for x, v in f.items()
                    if x not in ("power", "destroy", "gauge", "mark")
                )
                joint = f["combo"] * 1.9 + f["HealSp"] + f["Funnel"] + f["destroy"] * 0.45
                return (
                    d
                    + new * support
                    + joint * combined
                    + f["mark"]
                    + (0 if mixed else f["gauge"])
                    + 0.15 * members[k].flash
                )

            best = max(remaining, key=utility)
            if not chosen and not remaining[best]["power"]:
                break
            m = members[best]
            chosen.append(m)
            known |= remaining[best]
            remaining = {
                k: v
                for k, v in remaining.items()
                if members[k].char != m.char
                and (m.card["role"] != "Admiral" or members[k].card["role"] != "Admiral")
            }
            if len(chosen) == 5 and mixed:
                common = set.intersection(*(set(j.card["elements"]) for j in chosen))
                remaining = {
                    k: v
                    for k, v in remaining.items()
                    if not common.intersection(members[k].card["elements"])
                }
        key = frozenset(m.style for m in chosen)
        if len(chosen) == 6 and key not in seen:
            seen.add(key)
            chosen.sort(key=lambda m: -candidates[m.style]["power"])
            yield chosen


def openings(s):
    if s.pending:
        yield "extra", 0
    elif s.left:
        yield "od", 0
    else:
        if not s.natural:
            yield "natural", 0
        n = min(s.od // 10000, s.budget, s.insert // 10000 if s.natural else 5)
        for j in sorted({1, min(n, 3), n}, reverse=True):
            if 0 < j <= n:
                yield "od", j


def attacks(b, a, sk):
    if not sk.attack or (a, sk.key) not in b.damage.attacks:
        return 0
    raw, attr, resist, factor = b.damage.attacks[a, sk.key]
    p = raw["parts"][0]
    stat = stat_value(b.kits[a].panel, p["parameters"])
    return (
        p["power"][0]
        / 6000
        * p["multipliers"]["hp"]
        * factor
        * resist
        / 2.5
        * max(0.12, 1 + (stat - b.border + 50) / p["diff_for_max"])
    )


class Search:
    def __init__(self, b, width, counts):
        self.b, self.width, self.counts = b, width, counts
        self.strength = {}
        self.skills = {}
        self.power = {}
        for a, kit in b.kits.items():
            self.skills[a] = [
                k for k in kit.skills.values() if not k.attack or (a, k.key) in b.damage.attacks
            ]
            for sk in self.skills[a]:
                self.power[a, sk.key] = attacks(b, a, sk)
            self.strength[a] = max((self.power[a, k.key] for k in self.skills[a]), default=0)
        self.total = b.fight["battle"]["hl"][0]
        self.shield = b.fight["battle"]["dl"][0]
        self.limit = min(b.fight["calc"]["rtl"][-1], sum(map(len, b.pattern.values())) + 1)
        self.closings = {}
        self.failures = Counter()

    def choices(self, s, a, phase):
        b = self.b
        # Rate individual orders, then vary the strongest affordable one.
        rows = []
        for k in self.skills[a]:
            try:
                b.ready(s, a, k, phase)
            except ValueError:
                continue
            meter = k.od / 1000 + k.effect * b.status / 1000
            safe = 0
            burst = self.power[a, k.key] * 3
            if k.ep_gain and s.ep.get(a, 0) < 7:
                burst += 1.5
            if k.extra and phase != "extra":
                burst += 2 if k.extra == "front" else 1
            if k.refund:
                burst += k.refund["value"] * (0.45 if k.refund["to"] in ("all", "others") else 0.1)
            if k.attack:
                p = b.damage.attacks[a, k.key][0]["parts"][0]
                if not s.target.dp and s.target.dr < 500:
                    burst += min(4, p["multipliers"]["dr"] / 6)
            for p in k.before + k.after:
                attr, kind = element(p), p["skill_type"]
                if attr and b.exceed and attr != b.exceed:
                    continue
                if b.exceed and not match_style(p, [b.exceed]):
                    continue
                area = 1.5 if p["target_type"] in ("AllyFront", "AllyAll") else 1
                active = [e for e in s.buff[a] if e.kind == kind and e.attr == attr]
                if p["effect"]["limitType"] == "Only" and any(e.turns >= 2 for e in active):
                    continue
                if kind in DEBUFFS:
                    burst += (
                        2.3
                        * max(0, 2 - sum(e.kind == kind and e.attr == attr for e in s.debuff))
                        * p["power"][0]
                    )
                elif kind == "Zone" and not s.field:
                    burst += 0.95
                elif kind in ("AttackUp", "MindEye", "CriticalDamageUp", "CriticalRateUp"):
                    if not (b.exceed and kind.startswith("Critical") and not attr):
                        burst += p["power"][0] * area * (1.6 if area > 1 else 1)
                elif kind == "Funnel":
                    burst += area * p["power"][0] * p["value"][0]
                elif kind == "DefenseUp":
                    safe += 1.1
                elif kind in HEALS:
                    if p is k.charged_heal and not any(e.kind == "BuffCharge" for e in s.buff[a]):
                        continue
                    safe += (
                        2.1 * area * max(0, min(1, sum(1 - s.dp[x] / b.maxdp[x] for x in b.actors)))
                    )
                elif kind == "Morale":
                    burst += 0.4 * area
            cmd = dict(skill=k.key)
            if k.target in ("ally", "other"):
                eligible = [x for x in b.actors if k.target == "ally" or x != a]
                cmd["target"] = max(
                    eligible,
                    key=(lambda x: 1 - s.dp[x] / b.maxdp[x]) if safe else self.strength.get,
                )
            rows.append((cmd, k, burst, meter, safe))
        return rows

    def groups(self, origin, phase, opening):
        b = self.b
        eligible = [a for a in b.actors if a not in origin.locked]
        if origin.pending:
            fronts = [origin.front]
        else:
            fronts = list(combinations(eligible, 3))
        if not fronts:
            return
        sample = origin.fork()
        b.start(sample, fronts[0], phase, opening)
        if origin.fresh and not origin.front:
            for a in b.actors:
                sample.sp[a] = origin.sp[a] + b.kits[a].member.flash + b.marks[a]["sp"]
        choices = {a: self.choices(sample, a, phase) for a in origin.pending or eligible}
        plans = []
        for front in fronts:
            actors = sample.pending or front
            if not all(choices[a] for a in actors):
                continue
            danger = sum(max(0, 0.75 - sample.dp[a] / b.maxdp[a]) for a in front)
            for attack in ("boost", "reserve", "attack"):
                orders = {}
                scores = []
                for a in actors:
                    rankings = []
                    for cmd, sk, burst, meter, safe in choices[a]:
                        if attack == "reserve":
                            rank = (
                                meter * 1.25
                                + safe * (0.5 + danger / 2)
                                - sk.cost * 0.08
                                + burst * 0.08
                            )
                            if sk.extra and phase != "extra":
                                rank += 1.6 if sk.extra == "front" else 0.6
                        elif attack == "attack":
                            rank = (
                                self.power[a, sk.key] * 5 + burst * 0.4 + safe * 0.1 + meter * 0.1
                            )
                        else:
                            rank = burst + safe * (0.5 + danger / 2) + meter * 0.3 - sk.cost * 0.018
                        rankings.append((rank, cmd, sk))
                    rankings.sort(key=lambda q: -q[0])
                    scores.append(rankings[0][0])
                    orders[a] = rankings
                priority = sum(scores) - danger * (1 if sample.level else 2)
                plans.append((priority, attack, orders))
        for attack in ("boost", "reserve", "attack"):
            ranked = nlargest(
                2 if attack == "attack" else 5,
                (p for p in plans if p[1] == attack),
                key=lambda p: p[0],
            )
            for j, (_, _, orders) in enumerate(ranked):
                variants = [None]
                if j < 2 and attack != "attack":
                    variants.extend(a for a in orders if len(orders[a]) > 1)
                for other in variants:
                    moves = {a: r[int(a == other)] for a, r in orders.items()}

                    def priority(a):
                        sk = moves[a][2]
                        return (
                            sk.attack is not None,
                            -sum(
                                p["skill_type"] in DEBUFFS | {"Funnel", "Zone", "AttackUp"}
                                for p in sk.before
                            ),
                            self.power[a, sk.key],
                        )

                    front = origin.front if origin.pending else tuple(sorted(moves, key=priority))
                    yield front, {a: m[1] for a, m in moves.items()}

    def consider(self, state, path):
        """Keep kill candidates and a useful damage prefix if no kill was found."""
        if state.target.hp <= 0:
            score = calculator(self.b.fight, state.turn, self.b.rule).evaluate(state.peak)["score"]
            rating = 1, score, -len(path)
        else:
            rating = 0, -state.target.hp, -state.target.dp, state.target.dr, state.peak, -len(path)
        key = state.turn, bool(state.target.hp <= 0)
        if key not in self.closings or rating > self.closings[key][0]:
            self.closings[key] = (rating, path)

    def available(self, s):
        return openings(s)

    def advance(self, s, path):
        for phase, opening in self.available(s):
            seen = set()
            for front, commands in self.groups(s, phase, opening):
                key = front, tuple((a, m["skill"], m.get("target")) for a, m in commands.items())
                if key in seen:
                    continue
                seen.add(key)
                move = dict(
                    front=list(front), actions=commands, phase=phase, open=opening, enemy=False
                )
                child = s.fork()
                self.counts["attempts"] += 1
                try:
                    self.b.start(child, front, phase, opening)
                    rec = self.b.act(child, phase, commands)
                except ValueError as err:
                    self.failures[str(err)] += 1
                    continue
                self.counts["windows"] += 1
                if rec["window"]["casts"]:
                    self.consider(child, path + [move])
                if child.target.hp <= 0:
                    continue
                if child.left or child.pending or not child.natural:
                    yield child, path + [move]
                    continue
                if min(child.insert, child.od) >= 10000 and child.budget:
                    yield child.fork(), path + [move]
                if child.turn < self.limit:
                    try:
                        self.b.receive(child)
                    except ValueError as exc:
                        self.failures[str(exc)] += 1
                    else:
                        yield child, path + [move | {"enemy": True}]

    def ranks(self, s):
        hurt = 1 - s.target.hp / self.total
        chipped = 1 - s.target.dp / self.shield
        power = (s.target.dr - 100) / 500 + hurt * 8 + chipped * 2
        stock = min(s.od / 10000, s.budget)
        shield = sum(s.dp[a] / self.b.maxdp[a] for a in s.dp)
        savings = sum(min(30, n) for n in s.sp.values()) / 90
        available = stock + s.left * 0.8 + 0.22 * len(s.pending) + 0.18 * s.level
        prep = len(s.debuff) * 0.13 + sum(len(v) for v in s.buff.values()) * 0.025
        cash = available + savings + 0.2 * s.budget
        return (
            power * 10 + cash + shield * 0.75 + prep,
            stock * 2 + shield + savings + s.budget + 0.15 * len(s.pending),
            power * 2 + cash + prep * 3 + shield * 0.55,
            power * 4
            + shield * 0.45
            + prep
            + s.left * 0.8
            + 0.15 * len(s.pending)
            + 0.7 * stock
            + 0.6 * s.budget
            + 0.8 * savings,
        )

    def run(self):
        beam = [(self.b.initial(), [])]
        for _ in range(min(100, self.limit * 2 + 18)):
            pool = {}
            for s, path in beam:
                for child, actions in self.advance(s, path):
                    key = (
                        child.turn,
                        child.left,
                        child.pending,
                        child.level,
                        child.front,
                        child.budget,
                        child.od // 500,
                        child.target.dp // 1000000,
                    )
                    grade = self.ranks(child)
                    if key not in pool or pool[key][0][0] < grade[0]:
                        pool[key] = grade, child, actions
            if not pool:
                break
            beam = []
            remaining = dict(pool)
            for n, count in [
                (0, (self.width + 2) // 3),
                (1, self.width // 4),
                (2, self.width // 5),
                (3, self.width),
            ]:
                for key in nlargest(
                    min(count, self.width - len(beam)), remaining, key=lambda k: remaining[k][0][n]
                ):
                    _, s, actions = remaining.pop(key)
                    beam.append((s, actions))
        return sorted(self.closings.values(), key=lambda item: item[0], reverse=True)


class ReserveSearch(Search):
    """Spend a second beam on accumulating OD and keeping extra turns for a burst."""

    def __init__(self, battle, width, counts):
        super().__init__(battle, width, counts)
        self.leading = sorted(self.strength, key=self.strength.get, reverse=True)[:3]
        self.efficient = battle.actions.index(max(battle.actions)) + 1
        # Aim for the cheapest longest OD and an extra bar at the start of the chain.
        self.reserve = min(5, self.efficient + 1) * 10000
        self.initial_budget = battle.initial().budget

    def saving(self, s):
        return s.budget == self.initial_budget and s.target.dp and s.od < self.reserve

    def available(self, s):
        for phase, level in openings(s):
            if level and (
                self.saving(s)
                or (
                    s.budget >= 2 * self.efficient
                    and s.od >= self.efficient * 10000
                    and level != self.efficient
                )
            ):
                continue
            yield phase, level

    def choices(self, s, a, phase):
        rows = []
        for cmd, sk, burst, meter, safe in super().choices(s, a, phase):
            kinds = {p["skill_type"] for p in sk.before}
            if self.saving(s):
                if sk.attack and sk.cost > 9:
                    burst *= 0.35
                if kinds & {"MindEye", "Funnel"}:
                    burst *= 0.35
                if sk.extra and s.used[a, sk.key] >= max(1, sk.uses - 2):
                    continue
            elif s.budget != self.initial_budget or not s.target.dp:
                if sk.extra:
                    burst += 3
                if sk.attack and self.power[a, sk.key] > 0.4:
                    burst *= 1.5
                if "Funnel" in kinds and not any(
                    v.kind == "Funnel" and v.turns >= 2 for v in s.buff[a]
                ):
                    burst += 4
                if sk.ep and "AttackUp" in kinds:
                    if not any(v.kind == "AttackUp" and v.turns >= 2 for v in s.buff[a]):
                        burst += 4
                    else:
                        burst *= 0.25
            rows.append((cmd, sk, burst, meter, safe))
        return rows

    def ranks(self, s):
        # These estimates only order branches. The battle engine alone awards damage.
        vulnerable = sum(d.value for d in s.debuff) * 0.35
        buffs = (
            sum(
                e.value * min(1, e.turns / 2)
                for a in self.leading
                for e in s.buff[a]
                if e.kind in ("AttackUp", "MindEye", "Funnel", "CriticalDamageUp")
            )
            * 0.05
        )
        sp = sum(min(32, s.sp[a]) for a in self.leading) / 50
        meter = min(s.od / 10000, s.budget)
        backup = sum(min(8, v) for v in s.ep.values()) / 8
        free = len(s.pending) * 0.28
        hit = (
            1
            - s.target.dp / self.shield
            + (s.target.dr - 100) / 400
            + (1 - s.target.hp / self.total) * 10
        )
        life = sum(s.dp[a] / self.b.maxdp[a] for a in s.dp) * 0.12
        left = s.left + 0.4 * s.level
        carry = (sp + backup * 0.35 + meter + free + life) * 1.1 + left
        prep = buffs + vulnerable
        safety = meter * 2 + 0.5 * sp + backup * 0.6 + free + life * 3 + 0.3 * s.budget
        return (
            hit * 5 + carry * 1.4 + prep,
            safety,
            hit * 1.8 + carry + 2.8 * prep,
            hit * 3 + meter * 1.8 + free + sp * 1.5 + 0.6 * left + 0.8 * prep,
        )


def alternatives(engine, s, move, whole):
    """Change order, a single choice, or a whole front without borrowing a turn."""
    b, phase = engine.b, move["phase"]
    front = tuple(move["front"])
    start = s.fork()
    b.start(start, front, phase, move["open"])
    candidates = list(s.pending or front)
    if not s.pending:
        for order in permutations(front):
            yield move | dict(front=list(order))
        candidates.extend(a for a in b.actors if a not in front and a not in s.locked)
    choices = {a: engine.choices(start, a, phase) for a in candidates}
    if whole:
        for alternate, commands in engine.groups(s, phase, move["open"]):
            yield move | dict(front=list(alternate), actions=commands)
    bench = [k for k in candidates if k not in front]
    for a in move["actions"]:
        for peer in [a, *bench]:
            for cmd, *_ in choices[peer]:
                actions = move["actions"].copy()
                del actions[a]
                actions[peer] = cmd
                yield move | dict(front=[peer if k == a else k for k in front], actions=actions)


def improve(engine, path, *, low=False):
    """Refine a short suffix and re-simulate every affected window, including enemy turns."""
    b = engine.b
    scenario = Roll(1 - b.cfg["random_revision"]) if low else Roll()

    def rank(state):
        if low:
            # Use the margin for ranking only. Scores always come from complete simulations.
            return -state.target.hp, -state.target.dp, state.peak
        if state.target.hp <= 0:
            score = calculator(b.fight, state.turn, b.rule).evaluate(state.peak)["score"]
            return 1, score, 0, state.peak
        return 0, -state.target.hp, -state.target.dp, state.peak

    for round_id in range(6 if low else 4):
        state, starts = b.initial(), []
        for i, move in enumerate(path):
            starts.append(state.fork())
            try:
                b.play(state, move, scenario)
            except ValueError:
                return
            if state.target.hp <= 0:
                path = path[:i] + [move | dict(enemy=False)]
                break
        winner, top = path, rank(state)
        for j in range(len(path) - 1, max(-1, len(path) - 17), -1):
            for attempt in alternatives(engine, starts[j], path[j], round_id <= int(low)):
                if attempt == path[j]:
                    continue
                state = starts[j].fork()
                engine.counts["refinements"] += 1
                try:
                    rec = b.play(state, attempt, scenario)
                    k = j
                    while k + 1 < len(path) and state.target.hp > 0:
                        k += 1
                        rec = b.play(state, path[k], scenario)
                except ValueError:
                    continue
                if not rec["window"]["casts"] or rank(state) <= top:
                    continue
                top = rank(state)
                winner = path[:j] + [attempt] + path[j + 1 : k + 1]
                if state.target.hp <= 0:
                    winner[-1] = winner[-1] | dict(enemy=False)
        if winner is path:
            return
        yield winner
        path = winner
