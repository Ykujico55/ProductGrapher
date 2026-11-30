"""Source-backed, structured evaluation order inside indexed Python functions."""

import ast
from collections import defaultdict


FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
TRY_NODES = (ast.Try,) + ((ast.TryStar,) if hasattr(ast, "TryStar") else ())
EXITS = (ast.Return, ast.Raise, ast.Break, ast.Continue)


def _branch(label, steps):
    return {"label": label, "steps": steps}


def _leaves_suite(node):
    if isinstance(node, EXITS):
        return True
    if isinstance(node, ast.If):
        return any(map(_leaves_suite, node.body)) and any(map(_leaves_suite, node.orelse))
    if isinstance(node, TRY_NODES):
        return any(map(_leaves_suite, node.finalbody))
    return False


class _Body:
    def __init__(self, owner, file, lines, sites, local_calls):
        self.owner = owner
        self.file = file
        self.lines = lines
        self.sites = sites
        self.local_calls = local_calls
        self.yields = False

    def text(self, node):
        # AST offsets count UTF-8 bytes. Reuse the encoded lines, without
        # scanning a whole source file for every expression as get_source_segment does.
        ln = self.lines[node.lineno - 1]
        end = node.end_col_offset if node.lineno == node.end_lineno else len(ln)
        part = ln[node.col_offset:min(end, node.col_offset + 360)].decode("utf-8", errors="ignore").strip()
        shortened = len(part) > 90 or end > node.col_offset + 360 or node.lineno != node.end_lineno
        return part[:90] + ("…" if shortened else "")

    def step(self, node, kind, label=None, branches=None):
        row = {"kind": kind, "label": label or self.text(node), "file": self.file,
               "line": node.lineno, "end": node.end_lineno, "column": node.col_offset + 1}
        if branches:
            row["branches"] = branches
        return row

    def call(self, node):
        row = self.step(node, "call")
        row["category"] = "unresolved"
        key = (self.owner, node.lineno, node.col_offset + 1, node.end_lineno)
        candidates = self.sites.get(key, ())
        if candidates:
            # factory() and factory()() share a starting position, even on one line.
            expression = ast.unparse(node.func)
            matches = [c for c in candidates if c.get("expression") == expression
                       and c.get("endColumn", node.end_col_offset) == node.end_col_offset]
            if len(matches) == 1:
                site = matches[0]
                if site.get("kind") == "calls":
                    row.update(category="local", targetId=site["target"])
                    self.local_calls.append(row)
                    if "id" in site:
                        row["edgeId"] = site["id"]
                else:
                    row["category"] = site.get("category", "unresolved")
                    if "targetName" in site:
                        row["targetName"] = site["targetName"]
        return row

    def expressions(self, values):
        return [step for value in values if value is not None for step in self.expr(value)]

    def expr(self, node):
        if node is None:
            return []
        if isinstance(node, ast.Call):
            # * arguments are evaluated with positional arguments, then keywords.
            return [*self.expr(node.func), *self.expressions(node.args),
                    *self.expressions(k.value for k in node.keywords), self.call(node)]
        if isinstance(node, ast.BoolOp):
            is_and = isinstance(node.op, ast.And)
            rows = self.expr(node.values[0])
            truth = "真" if is_and else "假"
            for index, operand in enumerate(node.values[1:], 1):
                steps = self.expr(operand)
                if steps:
                    previous = node.values[index - 1]
                    if index <= 3:
                        conditions = "、".join("「" + self.text(value) + "」" for value in node.values[:index])
                        guard = conditions + ("均" if index > 1 else "") + "为" + truth
                    else:
                        guard = f"前 {index} 项均为{truth}，最近一项为「{self.text(previous)}」"
                    check = self.step(node.values[0], "select", "and 短路判断" if is_and else "or 短路判断",
                                      [_branch(guard, steps)])
                    check["end"] = previous.end_lineno
                    rows.append(check)
            return rows
        if isinstance(node, ast.Compare):
            rows = [*self.expr(node.left), *self.expr(node.comparators[0])]
            for operand in node.comparators[1:]:
                steps = self.expr(operand)
                if steps:
                    rows.append(self.step(operand, "select", "链式比较", [_branch("前面比较均成立", steps)]))
            return rows
        if isinstance(node, ast.IfExp):
            return [*self.expr(node.test), self.step(node.test, "select", self.text(node.test), [
                _branch("为真时取 " + self.text(node.body), self.expr(node.body)),
                _branch("为假时取 " + self.text(node.orelse), self.expr(node.orelse))])]
        if isinstance(node, ast.Dict):
            return self.expressions(value for pair in zip(node.keys, node.values) for value in pair)
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            return self.comprehension(node)
        if isinstance(node, ast.Lambda):
            # Creating a callable evaluates defaults but does not run its body.
            return [*self.expressions(node.args.defaults), *self.expressions(node.args.kw_defaults),
                    self.step(node, "deferred", "创建 lambda，函数体在调用时执行")]
        if isinstance(node, (ast.Await, ast.Yield, ast.YieldFrom)):
            if not isinstance(node, ast.Await):
                self.yields = True
            return [*self.expr(node.value), self.step(node, "await" if isinstance(node, ast.Await) else "yield")]
        return self.expressions(ast.iter_child_nodes(node))

    def comprehension(self, node):
        deferred = isinstance(node, ast.GeneratorExp)
        values = [node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]
        nested = self.expressions(values)
        for index in reversed(range(len(node.generators))):
            gen = node.generators[index]
            for guard in reversed(gen.ifs):
                nested = [*self.expr(guard), self.step(guard, "if", self.text(guard),
                                                      [_branch("筛选通过", nested)])]
            nested = [self.step(gen.iter, "loop", "遍历 " + self.text(gen.iter),
                                [_branch("每个元素", [*self.expr(gen.target), *nested])])]
            if index:
                nested = [*self.expr(gen.iter), *nested]
        if deferred:
            nested = [self.step(node, "deferred", "创建生成器", [_branch("消费生成器时", nested)])]
        return [*self.expr(node.generators[0].iter), *nested]

    def suite(self, body):
        rows = []
        for index, stmt in enumerate(body):
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
                continue  # Literal statements, including docstrings, have no order-relevant action.
            rows.extend(self.statement(stmt))
            if _leaves_suite(stmt):
                # Python marks generators syntactically, even for a yield after return.
                if not self.yields:
                    pending = list(body[index + 1:])
                    while pending:
                        other = pending.pop()
                        if isinstance(other, (ast.Yield, ast.YieldFrom)):
                            self.yields = True
                            break
                        if not isinstance(other, FUNCTIONS + (ast.ClassDef, ast.Lambda)):
                            pending.extend(ast.iter_child_nodes(other))
                break
        return rows

    def statement(self, node):
        if isinstance(node, ast.If):
            branches = [_branch("条件成立", self.suite(node.body))]
            if node.orelse:
                branches.append(_branch("条件不成立", self.suite(node.orelse)))
            return [*self.expr(node.test), self.step(node.test, "if", "if " + self.text(node.test), branches)]
        if isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
            return self.loop(node)
        if isinstance(node, TRY_NODES):
            branches = [_branch("尝试执行", self.suite(node.body))]
            for handler in node.handlers:
                if handler.type:
                    check = self.expr(handler.type)
                    if check:
                        branches.append(_branch("尝试匹配异常类型 " + self.text(handler.type), check))
                label = "匹配异常 " + self.text(handler.type) if handler.type else "捕获其余异常"
                branches.append(_branch(label, self.suite(handler.body)))
            if node.orelse:
                branches.append(_branch("无异常且正常完成 try", self.suite(node.orelse)))
            if node.finalbody:
                branches.append(_branch("离开 try 时执行 finally", self.suite(node.finalbody)))
            return [self.step(node, "try", "except* 异常组处理" if hasattr(ast, "TryStar") and
                              isinstance(node, ast.TryStar) else "try 异常处理", branches)]
        if isinstance(node, (ast.With, ast.AsyncWith)):
            branches = []
            for item in node.items:
                steps = self.expr(item.context_expr)
                if item.optional_vars:
                    steps.extend(self.expr(item.optional_vars))
                branches.append(_branch("进入上下文 " + self.text(item.context_expr), steps))
            branches.append(_branch("进入成功后执行，退出时逆序清理", self.suite(node.body)))
            return [self.step(node, "with", "async with" if isinstance(node, ast.AsyncWith) else "with", branches)]
        if isinstance(node, ast.Match):
            branches = []
            for case in node.cases:
                steps = self.suite(case.body)
                if case.guard:
                    steps = [*self.expr(case.guard), self.step(case.guard, "if", self.text(case.guard),
                                                               [_branch("守卫成立", steps)])]
                branches.append(_branch("case " + self.text(case.pattern), steps))
            return [*self.expr(node.subject), self.step(node.subject, "match",
                    "按顺序匹配首个满足条件的 case · " + self.text(node.subject), branches)]
        if isinstance(node, FUNCTIONS + (ast.ClassDef,)):
            steps = self.expressions(node.decorator_list)
            if isinstance(node, ast.ClassDef):
                steps += self.expressions([*node.bases, *(kw.value for kw in node.keywords)])
                label = "定义类 " + node.name + "（类体在定义时执行，此处未展开）"
            else:
                steps += self.expressions([*node.args.defaults, *node.args.kw_defaults])
                label = "定义函数 " + node.name + "（此处不执行函数体）"
            return [*steps, self.step(node, "statement", label)]
        if isinstance(node, ast.Assert):
            failure = [*self.expr(node.msg), self.step(node, "raise", "引发 AssertionError")]
            check = [*self.expr(node.test), self.step(node.test, "if", self.text(node.test),
                                                      [_branch("断言失败", failure)])]
            return [self.step(node, "if", "assert", [_branch("启用断言时", check)])]
        if hasattr(ast, "TypeAlias") and isinstance(node, ast.TypeAlias):
            return [self.step(node, "deferred", "定义类型别名，别名值延迟求值")]
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            return self.assignment(node)
        steps = self.expressions(ast.iter_child_nodes(node))
        if isinstance(node, ast.Expr) and steps:
            return steps
        kind = type(node).__name__.lower() if isinstance(node, EXITS) else "statement"
        return [*steps, self.step(node, kind)]

    def assignment(self, node):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        # Annotation-only statements in a function can evaluate target operands
        # but do not store a value or evaluate the annotation itself.
        if node.value is None:
            return [*self.expr(node.target), self.step(node, "statement", "仅声明类型 · " + self.text(node.target))]
        steps = self.expr(node.value)
        target_steps = [self.expr(target) for target in targets]
        if not steps and not any(target_steps):
            return [self.step(node, "assign")]  # Keep literals, aliases and unevaluated-by-this-view formulas visible.
        value_label = "" if steps else "，值为 " + self.text(node.value)
        for target, actions in zip(targets, target_steps):
            steps.extend(actions)
            prefix = "解包写入 " if isinstance(target, (ast.Tuple, ast.List)) else "写入 "
            steps.append(self.step(node, "assign", prefix + self.text(target) + value_label))
        return steps

    def loop(self, node):
        branches = []
        if isinstance(node, ast.While):
            prelude = []
            test = self.expr(node.test)
            if test:
                branches.append(_branch("每轮先判断（含最后一次判断）", test))
            branches.append(_branch("条件为真时执行本轮", self.suite(node.body)))
            label = "while " + self.text(node.test)
        else:
            prelude = self.expr(node.iter)
            branches.append(_branch("每次取得一个元素", [*self.expr(node.target), *self.suite(node.body)]))
            prefix = "async for " if isinstance(node, ast.AsyncFor) else "for "
            label = prefix + self.text(node.target) + " in " + self.text(node.iter)
        if node.orelse:
            branches.append(_branch("循环正常结束（未 break）", self.suite(node.orelse)))
        return [*prelude, self.step(node, "loop", label, branches)]


def execution_order(graph):
    """Map function/method IDs to nested steps with one-based source anchors."""
    by_file = defaultdict(dict)
    for node in graph["nodes"]:
        if node["kind"] in {"function", "method"}:
            by_file[node["file"]][node["line"], node["label"]] = node["id"]
    sites = defaultdict(list)
    for edge in graph["edges"]:
        if edge["kind"] == "calls":
            sites[edge["source"], edge["line"], edge["column"], edge["end"]].append(edge)
    for diag in graph.get("diagnostics", ()):
        if "caller" in diag and "column" in diag:
            sites[diag["caller"], diag["line"], diag["column"], diag["end"]].append(diag)
    orders, delayed, local_calls = {}, {}, []
    for file in sorted(by_file):
        source = graph["files"][file]
        tree = ast.parse(source, filename=file)
        lines = [line.encode("utf-8") for line in source.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
        for decl in ast.walk(tree):
            if isinstance(decl, FUNCTIONS):
                owner = by_file[file].get((decl.lineno, decl.name))
                if owner is not None:
                    body = _Body(owner, file, lines, sites, local_calls)
                    orders[owner] = body.suite(decl.body)
                    if not decl.decorator_list:
                        if isinstance(decl, ast.AsyncFunctionDef):
                            delayed[owner] = ("异步生成器体在异步迭代时运行" if body.yields else
                                              "协程体在等待或调度后运行")
                        elif body.yields:
                            delayed[owner] = "生成器体在迭代时运行"
    for call in local_calls:
        if call["targetId"] in delayed:
            call["activation"] = delayed[call["targetId"]]
    return orders
