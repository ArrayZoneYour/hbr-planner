"""Ordinary EX strategy. A v2 file contains player decisions only and selects no evaluator."""

from collections import Counter
from copy import deepcopy

from .abilities import require
from .battle import Battle, rules
from .battle_report import measure, page, resources, sensitivity, simulate
from .combat_party import books, build, choose
from .ex_candidates import ELEMENTS, weaknesses
from .ex_gear import Armory
from .files import digest, integer, keys, pretty
from .score import encounter
from .tactics import ReserveSearch, Search, improve, parties

FORMAT = "hbr-ex-actions-v2"


def possible(report):
    return len(report["weaknesses"]) == 1 and (
        report["rule"] == "none" or report["rule_type"] == "RefParamUp"
    )


def quality_key(run, scores, length):
    return (
        scores["meets_target"],
        scores["minimum"],
        scores["nominal"],
        -run["hp"],
        -run["dp"],
        run["dr"],
        run["peak"],
        -length,
    )


class Shortlist:
    """Only save a result that independently passes the public verification path."""

    def __init__(self, problem, credit, width):
        self.width = width
        self.refinement = {}
        self.problem, self.credit = problem, credit
        self.best = self.quality = None
        self.counts, self.failed = Counter(), Counter()

    @property
    def passed(self):
        return self.quality and self.quality[0]

    def consider(self, battle, picks, moves, note):
        try:
            run, _ = simulate(battle, moves)
            scores = measure(battle, moves, self.problem.target, run)["summary"]
            key = quality_key(run, scores, len(moves))
            if self.quality is not None and self.quality >= key:
                return
            proposal = dict(
                format=FORMAT,
                inputs=deepcopy(self.problem.bind),
                party=picks,
                exceed=battle.exceed,
                moves=moves,
            )
            output = self.problem.verify(proposal, credit=self.credit)
        except ValueError as exc:
            self.failed[str(exc)] += 1
            return
        self.quality, self.best = key, (proposal, output)
        note.update(
            minimum=scores["minimum"],
            nominal=scores["nominal"],
            remaining_dp=run["dp"],
            remaining_hp=run["hp"],
        )

    def refine(self, optimize):
        original = self.best[0]
        picks = original["party"]
        b = self.problem.battle(picks, original["exceed"])
        if len(b.pattern.get("dp", [])) < 3:
            return
        # Preserve the first beam. Spend a second, capped beam only on the leader.
        reserve = ReserveSearch(b, min(self.width, 32), self.counts)
        options = reserve.run()
        self.failed.update(reserve.failures)
        self.counts["reserve_parties"] += 1
        paths = [moves for _, moves in options]
        if paths:
            paths.extend(improve(reserve, paths[0]))
        if optimize:
            paths.extend(improve(Search(b, self.width, self.counts), original["moves"]))
        for moves in paths:
            self.consider(b, picks, moves, self.refinement)
        # Re-optimize a losing low roll. The nominal kill may now be earlier.
        # Discard the suffix and repeat on that shorter, legal prefix at most once.
        summary = self.best[1][1]["summary"]
        if not summary["killed"] or summary["all_reached"]:
            return
        path = self.best[0]["moves"]
        for _ in range(2):
            shortened = None
            for variant in improve(reserve, path, low=True):
                try:
                    result, _ = simulate(b, variant, strict=False)
                except ValueError:
                    continue
                end = result["last_row"]
                if result["killed"]:
                    variant = variant[: end - 1] + [variant[end - 1] | dict(enemy=False)]
                    if end < len(path):
                        shortened = variant
                self.consider(b, picks, variant, self.refinement)
            if not shortened:
                break
            path = shortened


class General:
    def __init__(self, catalog, account, edition, at, rule=None, target=None):
        from .ex import require_simulation_tables

        self.c, self.a = catalog, account
        self.edition = integer(edition, "期数", 1, 99999)
        self.ev = encounter(catalog.event(edition), "ex", at)
        self.target = integer(
            target if target is not None else self.ev["highest_single"], "目标分", 1
        )
        eligible = {k: v["grade"] for k, v in self.ev["rules"].items() if v["type"] == "RefParamUp"}
        self.rule = rule if rule is not None else max(eligible, key=eligible.get, default="none")
        b = self.ev["battle"]
        require(len(b["b"]) == 1, "当前只支持单体 EX")
        require_simulation_tables(catalog.root, b)
        self.arm = Armory(catalog, account, self.ev)
        self.raw = catalog.read(b["b"][0])
        self.config = catalog.read("battle_config")
        self.defines = catalog.read("define_values")
        self.members, self.skipped = books(self.arm)
        self.bind = dict(
            edition=edition,
            at=at,
            rule=self.rule,
            target=self.target,
            account_sha256=digest(pretty(account).encode()),
            tables=dict(sorted(catalog.hashes.items())),
        )

    def battle(self, picks, exceed):
        require(
            exceed is None or (isinstance(exceed, str) and exceed in ELEMENTS), "请核对所选量表"
        )
        kits = build(self.arm, self.members, picks, exceed)
        return Battle(self.ev, self.rule, self.raw, self.config, self.defines, kits, exceed, self.a)

    def verify(self, data, *, credit=""):
        keys(data, "format inputs party exceed moves")
        require(data["format"] == FORMAT, "需要通用 EX 提案")
        given = data["inputs"]
        keys(given, " ".join(self.bind))
        for key, value in self.bind.items():
            require(
                type(given[key]) is type(value) and given[key] == value,
                "本次输入与提案不一致 · " + key,
            )
        b = self.battle(data["party"], data["exceed"])
        moves = data["moves"]
        nominal, recs = simulate(b, moves)
        plan, ledger = resources(self.c, self.a, b, self.edition, self.target, moves, recs)
        require(self.c.hashes == self.bind["tables"], "复算期间资料发生变化")
        ledger["fingerprint"] = dict(
            inputs=self.bind, proposal_sha256=digest(pretty(data).encode())
        )
        result = measure(b, moves, self.target, nominal)
        result["summary"]["edition"] = self.edition
        result["sensitivity"] = sensitivity(b, moves)
        html = page(self.c, b, self.arm, plan, ledger, result, credit=credit)
        self.c.check_snapshot(self.bind["tables"])
        return ledger, result, html

    def solve(self, width, *, credit="", optimize=False, element=None, mixed=False):
        from .ex import NoRoute

        integer(width, "搜索宽度", 1, 256)
        try:
            rules(self.ev, self.rule, self.raw, self.config, self.defines)
        except ValueError as exc:
            raise NoRoute(str(exc)) from exc
        weak = weaknesses(self.ev["battle"])[0]
        # A matching style need not have a usable matching attack. Only broaden
        # an implicit focus when every attempt at the enemy's weaknesses failed.
        require(element is None or element in ELEMENTS, "请选择支持的属性")
        focuses = [element] if element else list(weak)
        supported = {e for m in self.members.values() for e in m.card["elements"]}
        fallback = (
            [] if element else [e for e in ELEMENTS if e in supported and e not in weak] + [None]
        )
        shortlist = Shortlist(self, credit, width)
        counts, failed = shortlist.counts, shortlist.failed
        tested, seen = [], set()
        for focus in focuses + fallback:
            if focus in fallback and shortlist.best is not None:
                break
            modes = [True] if mixed else [False] if element else [False, True]
            for free in modes:
                for group in parties(self.arm, self.members, focus, free, optimize=optimize):
                    exceed = (
                        focus
                        if not free and focus and any(m.gauge == focus for m in group)
                        else None
                    )
                    unique = (focus, exceed, tuple(m.style for m in group))
                    if unique in seen:
                        continue
                    seen.add(unique)
                    counts["parties"] += 1
                    note = dict(focus=focus, mixed=free, exceed=exceed, styles=list(unique[2]))
                    tested.append(note)
                    try:
                        picks = choose(self.arm, group, focus)
                        battle = self.battle(picks, exceed)
                    except ValueError as exc:
                        failed[str(exc)] += 1
                        continue
                    search = Search(battle, width, counts)
                    finalists = search.run()
                    failed.update(search.failures)
                    for _, moves in finalists:
                        shortlist.consider(battle, picks, moves, note)
                        if shortlist.passed and not optimize:
                            break
                    if shortlist.passed and not optimize:
                        break
                if shortlist.passed and not optimize:
                    break
            if shortlist.passed and not optimize:
                break
        if shortlist.best and (optimize or not shortlist.passed):
            shortlist.refine(optimize)
        self.c.check_snapshot(self.bind["tables"])
        if shortlist.best is None:
            reason = "、".join(k for k, _ in failed.most_common(3))
            raise NoRoute("在可确认的技能和行动中没有找到可复算的攻击。" + reason)
        return (
            *shortlist.best,
            dict(
                refinement=shortlist.refinement,
                strategy="general",
                counts=counts,
                width=width,
                attempts=tested,
                skipped=self.skipped,
                skipped_equipment=self.arm.errors,
                rejected=failed,
                exhaustive=False,
            ),
        )
