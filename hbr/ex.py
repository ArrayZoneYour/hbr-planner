"""Local EX proposal generation, untrusted input verification, and export."""

from collections import Counter
from itertools import islice
from pathlib import Path

from .ex_flow import PASSIVE, Flow
from .ex_gear import Armory
from .ex_report import build_page, measure, resource_check
from .ex_roles import JOBS, parties, profiles
from .ex_search import find
from .ex_turns import decode_move, simulate
from .files import digest, integer, keys, load, pretty, write
from .loadout import slots
from .score import encounter

FORMAT = "hbr-ex-actions-v1"


class Problem:
    def __init__(self, catalog, account, edition, at, rule=None, target=None):
        self.c = catalog
        self.a = account
        self.edition = integer(edition, "期数", 1, 99999)
        self.ev = encounter(catalog.event(edition), "ex", at)
        self.arm = Armory(catalog, account, self.ev)
        self.target = integer(
            target if target is not None else self.ev["highest_single"], "目标分", 1
        )
        eligible = {k: v["grade"] for k, v in self.ev["rules"].items() if v["type"] == "RefParamUp"}
        if not eligible or rule is not None and rule not in eligible:
            raise ValueError("当前日期未找到适用的敌方全能力挑战")
        self.rule = rule if rule is not None else max(eligible, key=eligible.get)
        self.element = "Dark"
        battle = self.ev["battle"]
        if len(battle["b"]) != 1 or dict(battle["bn"][0]["r"]).get(self.element, 0) >= 0:
            raise ValueError("仅支持单体暗弱点 EX，其他战术请使用通用排轴账本")
        self.raw = catalog.read(battle["b"][0])
        self.config = catalog.read("battle_config")
        self.defines = catalog.read("define_values")
        self.groups = profiles(catalog, account, self.arm.items, self.element)
        self.bind = dict(
            edition=edition,
            at=at,
            rule=self.rule,
            target=self.target,
            challenge=self.ev["rules"][self.rule]["label"],
            element=self.element,
            account_sha256=digest(pretty(account).encode()),
            tables=dict(sorted(catalog.hashes.items())),
        )

    def flow(self, team, picks):
        builds = self.arm.build(team, self.element, picks)
        return Flow(builds, self.ev, self.rule, self.raw, self.config, self.element, self.defines)

    def verify(self, data, *, credit=""):
        keys(data, "format inputs party moves")
        if data["format"] != FORMAT or type(data["inputs"]) is not dict:
            raise ValueError("需要 EX 动作提案")
        given = data["inputs"]
        keys(given, " ".join(self.bind))
        for key, value in self.bind.items():
            if type(given[key]) != type(value) or given[key] != value:
                raise ValueError("本次输入与提案不一致 · " + key)
        if not isinstance(data["moves"], list) or not 1 <= len(data["moves"]) <= 100:
            raise ValueError("请检查行动列表")
        picks = data["party"]
        keys(picks, " ".join(JOBS))
        team = {}
        for j in JOBS:
            keys(picks[j], "style support items")
            candidates = [p for p in self.groups[j] if p.style == picks[j]["style"]]
            if len(candidates) != 1:
                raise ValueError("提案中的主战风格、突破或技能来源不符合这套暗超越打法")
            team[j] = candidates[0]
        flow = self.flow(team, picks)
        moves = [decode_move(flow, r) for r in data["moves"]]
        rows = simulate(flow, moves)
        plan, ledger = resource_check(self.c, self.a, flow, self.edition, self.target, rows)
        result = measure(flow, rows, self.target)
        html = build_page(self.c, flow, plan, ledger, result, armory=self.arm, credit=credit)
        summary = result["summary"]
        summary.update(
            edition=self.edition, rule=self.rule, turn=rows[-1]["turn"], windows=len(rows)
        )
        ledger.update(
            fingerprint=dict(inputs=self.bind, proposal_sha256=digest(pretty(data).encode())),
            assumptions=plan["assumptions"],
            members=plan["members"],
            setup={
                j: dict(
                    main=b.profile.style,
                    breakthrough=b.profile.lb,
                    support=b.sub,
                    support_lb=self.a["styles"][b.sub]["breakthrough"],
                    panel=b.panel,
                    initial_dp=b.initial_dp,
                    gear=b.note,
                )
                for j, b in flow.kits.items()
            },
        )
        return ledger, result, html

    def search_party(self, team, width, counts, reasons, *, credit, optimize):
        picks = self.arm.choose(team, self.element)
        flow = self.flow(team, picks)

        def proposal_for(moves):
            return dict(
                format=FORMAT,
                inputs=self.bind,
                party=picks,
                moves=[r.export(flow) for r in moves],
            )

        def approve(moves):
            try:
                self.verify(proposal_for(moves), credit=credit)
            except ValueError as exc:
                if str(exc) not in reasons:
                    reasons.append(str(exc))
                return False
            return True

        limits = {
            j: slots(self.a, p.card) - len(PASSIVE & flow.skills[j].keys())
            for j, p in team.items() if optimize
        }

        def fits(moves):
            for j in team:
                active = {
                    flow.skills[j][move.commands[j][0]]["label"]
                    for move in moves
                    if j in move.commands
                }
                if len(active) > limits[j]:
                    why = self.c.char_name(team[j].card) + "的技能格不足或未登记"
                    if why not in reasons:
                        reasons.append(why)
                    return False
            return True

        moves = find(
            flow,
            self.target,
            width,
            counts,
            optimize=optimize,
            approve=approve if optimize else None,
            fits=fits if optimize else None,
        )
        if not moves:
            raise ValueError("本次搜索没有找到满足行动与承伤约束的候选")
        proposal = proposal_for(moves)
        return proposal, self.verify(proposal, credit=credit)

    def solve(self, width, *, credit="", optimize=False):
        integer(width, "搜索宽度", 1, 256)
        counts = Counter()
        best = None
        reasons = []
        if not all(self.groups[j] for j in JOBS):
            held = [k for k, v in self.a["styles"].items() if v["owned"]]
            people = {self.c.styles[k]["chara_label"] for k in held}
            if len(people) < 6:
                raise ValueError(
                    f"这份存档只登记了 {len(people)} 名不同角色，请先核对持有并导出至少六人"
                )
            raise ValueError(
                f"已登记 {len(people)} 名角色、{len(held)} 个持有风格。"
                "自动求解只实现了山胁「超级大爆炸」这套暗超越打法，当前未匹配。"
                "尚未模拟得分，其他队伍能否达标仍待核算。"
                "请用同一份存档运行 prepare，按 docs/ex.md 的「换队排轴」继续。"
            )
        for team in islice(parties(self.groups), 32):
            counts["parties"] += 1
            try:
                proposal, output = self.search_party(
                    team, width, counts, reasons, credit=credit, optimize=optimize
                )
            except ValueError as exc:
                reasons.append(str(exc))
                continue
            summary = output[1]["summary"]
            if best is None or best[1][1]["summary"]["minimum"] < summary["minimum"]:
                best = proposal, output
            if summary["meets_target"] and not optimize:
                break
        if not best:
            raise ValueError(
                "；".join(dict.fromkeys((reasons + self.arm.errors)[:4]))
                or "未找到六名不重复的主战角色"
            )
        return (
            *best,
            dict(
                counts=counts,
                width=width,
                matching={j: len(v) for j, v in self.groups.items()},
                skipped_equipment=self.arm.errors,
                rejected=reasons,
                exhaustive=False,
            ),
        )


def run_ex(args, catalog, account, *, credit=""):
    out = Path(args.out)
    if out.exists():
        raise ValueError("请选择未使用的输出目录，保留原稿")
    problem = Problem(catalog, account, args.event, args.at, args.rule, args.target)
    if args.cmd == "solve-ex":
        proposal, output, search = problem.solve(args.width, credit=credit, optimize=args.optimize)
        if args.optimize:
            search["objective"] = "maximize_minimum"
    else:
        proposal = load(args.proposal, limit=512 * 1024)
        output = problem.verify(proposal, credit=credit)
        search = None
    ledger, result, page = output
    out.mkdir(mode=0o700, parents=True)
    if search is not None:
        write(out / "search.json", pretty(search))
    write(out / "proposal.json", pretty(proposal))
    write(out / "ledger.json", pretty(ledger))
    write(out / "simulation.json", pretty(result))
    write(out / "axis.html", page)
    return dict(
        result["summary"],
        page=str(out / "axis.html"),
        proposal=str(out / "proposal.json"),
        note="养成要求和装备见配队页。模拟分不等于游戏结算分。",
    )
