"""Local EX proposal generation, untrusted input verification, and export."""

import stat
from collections import Counter
from itertools import islice
from pathlib import Path

from . import ex_candidates
from .ex_flow import PASSIVE, Flow
from .ex_gear import Armory
from .ex_report import build_page, measure, resource_check
from .ex_roles import JOBS, parties, profiles
from .ex_search import find
from .ex_turns import decode_move, simulate
from .files import digest, integer, keys, label, load, pretty, write
from .loadout import slots
from .score import encounter

FORMAT = "hbr-ex-actions-v1"


class NoRoute(ValueError):
    """This model had no usable team or actions. Other teams are still candidates."""


class MissingSimulationTables(ValueError):
    """Only absent simulation files qualify. Invalid data and read errors still fail."""

    def __init__(self, files):
        self.files = files
        super().__init__("完整模拟缺少 " + "、".join(files) + "。请补齐同一版本的资料。")


def require_simulation_tables(root, battle):
    names = (
        "accessories", "boosters", "chips", "characters", "support_skills",
        "battle_config", "define_values", *battle["b"],
    )
    missing = []
    for name in names:
        path = root / (label(name) + ".json")
        try:
            mode = path.lstat().st_mode
        except FileNotFoundError:
            missing.append(path.name)
            continue
        if not stat.S_ISREG(mode):
            raise ValueError(f"{path.name} 需要普通 JSON 文件")
    if missing:
        raise MissingSimulationTables(missing)


class Problem:
    """Strict model for an existing single-target burst proposal, not a team filter."""

    @staticmethod
    def applicable(catalog, account, report):
        """Cheap dispatch test. Full skill, passive and loadout checks remain mandatory."""
        weak = report["weaknesses"]
        if len(weak) != 1 or "Dark" not in weak[0]:
            return False
        if report["rule_type"] != "RefParamUp":
            return False
        cards = [
            catalog.styles[sid] for sid, rec in account["styles"].items()
            if rec["owned"] and rec.get("breakthrough") is not None
        ]
        chars = {c["chara_label"] for c in cards if c["tier"] == "SSR" and "Dark" in c["elements"]}
        return len(chars) >= 6 and any(
            part["skill_type"] == "BIYamawakiServant"
            for card in cards for ref in card["skills"]
            for part in catalog.skills[ref["label"]]["parts"]
        )

    def __init__(self, catalog, account, edition, at, rule=None, target=None):
        self.c = catalog
        self.a = account
        self.edition = integer(edition, "期数", 1, 99999)
        self.ev = encounter(catalog.event(edition), "ex", at)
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
            raise ValueError("这份动作提案的模拟规则只适用于单体暗弱点 EX")
        require_simulation_tables(catalog.root, battle)
        self.arm = Armory(catalog, account, self.ev)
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
            raise NoRoute("已实现的伤害模拟未匹配当前库存，尚不能判断其他打法能否达标。")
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
            raise NoRoute(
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


def _teams(out, report, note):
    out.mkdir(mode=0o700, parents=True)
    ex_candidates.save(out, report)
    if report["teams"]:
        note += f"已找到 {len(report['teams'])} 组待排轴候选，未模拟得分。"
    else:
        note += "未找到有直接技能依据的六人组合。"
    return dict(
        simulated=False,
        meets_target=None,
        teams=str(out / "teams.txt"),
        candidates=str(out / "candidates.json"),
        candidate_count=len(report["teams"]),
        note=note + "请按 docs/ex.md 的「换队排轴」继续。",
    )


def check_selection(report, hashes):
    before = report["tables"]
    events = {"event", "score_attack"}
    if (hashes.keys() & events) != (before.keys() & events) or any(
        hashes.get(k) != v for k, v in before.items()
    ):
        raise ValueError("选队期间资料发生变化，请核对原表后重试")


def run_ex(args, catalog, account, *, credit=""):
    from . import general_ex
    out = Path(args.out)
    if out.exists():
        raise ValueError("请选择未使用的输出目录，保留原稿")
    inputs = catalog, account, args.event, args.at, args.rule, args.target
    if args.cmd == "solve-ex":
        integer(args.width, "搜索宽度", 1, 256)
        general = args.strategy == "general" or args.mixed or args.element
        if args.teams_only and general:
            raise ValueError("只选队时不能指定战斗策略、属性或混编")
        if args.teams_only and args.optimize:
            raise ValueError("只选队时不能同时指定模拟冲分")
        report = ex_candidates.propose(catalog, account, args.event, args.at, args.rule, args.target)
        if args.teams_only:
            return _teams(out, report, "")
        models = []
        if not general and Problem.applicable(catalog, account, report):
            models.append((Problem, {}))
        if general_ex.possible(report):
            models.append((general_ex.General, dict(element=args.element, mixed=args.mixed)))
        reasons = []
        for model, options in models:
            try:
                problem = model(*inputs)
                check_selection(report, problem.bind["tables"])
                proposal, output, search = problem.solve(
                    args.width, credit=credit, optimize=args.optimize, **options
                )
                break
            except MissingSimulationTables as exc:
                check_selection(report, catalog.hashes)
                return dict(_teams(out, report, str(exc)), missing_tables=exc.files)
            except NoRoute as exc:
                reasons.append(str(exc))
        else:
            return _teams(out, report, "本次没有适用的完整战斗模拟。" + " ".join(reasons))
        if args.optimize:
            search["objective"] = "maximize_minimum"
    else:
        facts = encounter(catalog.event(args.event), "ex", args.at)
        require_simulation_tables(catalog.root, facts["battle"])
        proposal = load(args.proposal, limit=512 * 1024)
        if not isinstance(proposal, dict) or not isinstance(proposal.get("format"), str):
            raise ValueError("需要 EX 动作提案")
        model = {FORMAT: Problem, general_ex.FORMAT: general_ex.General}.get(proposal["format"])
        if model is None:
            raise ValueError("需要 EX 动作提案，不能使用未排轴的选队候选")
        problem = model(*inputs)
        output = problem.verify(proposal, credit=credit)
        search = None
    ledger, result, page = output
    out.mkdir(mode=0o700, parents=True)
    extra = {}
    if search is not None:
        ex_candidates.save(out, report)
        extra = dict(
            candidates=str(out / "candidates.json"), teams=str(out / "teams.txt"),
            candidate_count=len(report["teams"]),
        )
        write(out / "search.json", pretty(search))
    write(out / "proposal.json", pretty(proposal))
    write(out / "ledger.json", pretty(ledger))
    write(out / "simulation.json", pretty(result))
    write(out / "axis.html", page)
    return dict(
        result["summary"],
        **extra,
        page=str(out / "axis.html"),
        proposal=str(out / "proposal.json"),
        note=("本次中档模拟未击杀。轴只供复盘，不能作为通关方案。"
              if result["summary"].get("killed") is False
              else "养成要求和装备见配队页。模拟分不等于游戏结算分。"),
    )
