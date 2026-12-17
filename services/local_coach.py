"""Conservative, deterministic coaching. Only parses bounded Python source."""
import ast
import io
import re
import sys
import tokenize


def _note(label, knowledge, observation, first, second, third):
    return {"error_type": label, "knowledge": knowledge, "analysis": observation,
            "hints": [first, second, third]}


def _parse(code):
    # Limit work before building the tree. Avoid exercising the interpreter's
    # recursion limit on long operator chains, nesting or pathological inputs.
    depth = 0
    try:
        for number, token in enumerate(tokenize.generate_tokens(io.StringIO(code).readline)):
            if token.type == tokenize.OP:
                depth += int(token.string in "([{") - int(token.string in ")]}")
            if number > 3000 or depth > 100:
                raise RecursionError()
    except tokenize.TokenError:
        # A missing delimiter is often reported at EOF by tokenize. The parser
        # can point back to the actual opening line of the same bounded text.
        pass
    return ast.parse(code)


def _neighbor_risk(tree):
    """Flag a direct, unguarded read inside range(len(seq)); abstain on control flow."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.For) or not isinstance(node.target, ast.Name):
            continue
        call = node.iter
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                and call.func.id == "range" and len(call.args) == 1):
            continue
        size = call.args[0]
        if not (isinstance(size, ast.Call) and isinstance(size.func, ast.Name)
                and size.func.id == "len" and len(size.args) == 1 and isinstance(size.args[0], ast.Name)):
            continue
        for statement in node.body:
            if isinstance(statement, ast.If):
                # Only the condition is evaluated before this branch is taken.
                nodes = list(ast.walk(statement.test))
            elif isinstance(statement, (ast.Expr, ast.Assign)):
                nodes = list(ast.walk(statement))
            else:
                break
            if any(isinstance(n, (ast.IfExp, ast.BoolOp, ast.comprehension, ast.Lambda, ast.GeneratorExp))
                   for n in nodes):
                break
            for read in nodes:
                if not (isinstance(read, ast.Subscript) and isinstance(read.value, ast.Name)
                        and read.value.id == size.args[0].id and isinstance(read.ctx, ast.Load)):
                    continue
                index = read.slice
                if (isinstance(index, ast.BinOp) and isinstance(index.op, ast.Add)
                        and isinstance(index.left, ast.Name) and index.left.id == node.target.id
                        and isinstance(index.right, ast.Constant) and index.right.value == 1):
                    return read.lineno
            if isinstance(statement, ast.If) or any(isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
                                                    and n.id in (size.args[0].id, node.target.id) for n in nodes):
                break
    return None


def _from_run(run):
    """Interpret counts and bounded protocol types, without copying console text."""
    scope = "本地测试" if run["scope"] == "local_tests" else "公开示例"
    status = run["status"]
    focus = run.get("focus") or "最小合法输入"
    issue = run.get("issue")
    if status == "SUCCESS":
        if run["all_passed"]:
            return _note("当前用例未发现反例", "正确性与复杂度",
                         f"{scope}通过 {run['passed']}/{run['total']}。有限输入不能证明对所有合法情况都正确。",
                         "哪条约束还没有被这些输入覆盖？", "试着改变一个输入的边界值，先预测结果再验证。",
                         "用自己的话说明每步保持的条件，并估算输入翻倍后操作次数如何变化。")
        if issue in {"reused_index", "invalid_index_count", "index_out_of_range", "invalid_index_type"}:
            concept = "下标和返回约定"
        elif issue in {"wrong_membership", "wrong_order_or_membership"}:
            concept = "顺序与重复次数"
        else:
            concept = "返回类型" if issue == "invalid_return_type" else "边界与返回值"
        return _note("运行成功，结果未符合预期", concept,
                     f"{scope}通过 {run['passed']}/{run['total']}。从首个不一致的用例排查，检查返回前的状态。",
                     "函数返回的是题目要求的对象吗？", f"打开「{focus}」用例，手算每一步并标出首次分歧。",
                     f"针对「{concept}」写出一个必须满足的条件，修正后重跑同一组输入。")
    if status == "COMPILE_ERROR":
        return _note("Python 语法错误", "语法与缩进", "容器在编译阶段停止，还没有比较返回值。",
                     "提示的行号是否紧跟一个未结束的语句？", "从上一行开始配对括号、冒号和缩进。",
                     "只修复第一个语法问题，重新运行后再处理下一处。")
    if status == "RUNTIME_ERROR":
        concept = {"IndexError": "索引范围", "KeyError": "键是否存在", "TypeError": "参数与返回类型",
                   "AttributeError": "对象属性与空节点", "ZeroDivisionError": "除数约束",
                   "RecursionError": "递归终止条件"}.get(issue, "运行时状态")
        return _note("运行时异常", concept, "本次运行中途结束，尚未得到完整可比较的返回值。",
                     "先看错误输出，哪一个操作的前置条件没有满足？",
                     f"用「{focus}」逐步推演，到异常前记录参数和变量。",
                     f"围绕「{concept}」检查每个分支的前置条件，修改后再运行。")
    resource = {"TIME_LIMIT_EXCEEDED": "循环终止与复杂度", "MEMORY_LIMIT_EXCEEDED": "额外空间",
                "OUTPUT_LIMIT_EXCEEDED": "调试输出量"}.get(status)
    if resource:
        return _note("运行触发资源限制", resource, "资源达到本机限制，本次没有完整比较结果。",
                     "哪些操作会随输入增长而重复？", "用很小的输入，记录每一轮的进度、分配与输出次数。",
                     f"检查「{resource}」，确保每步都有进展，移除无关输出，再验证原输入。")
    return None


def _linear_search(body):
    """Spot simple full-input scans only, without claiming an asymptotic proof."""
    for statement in body:
        if isinstance(statement, ast.Return):
            if any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                   and n.func.attr == "index" and isinstance(n.func.value, ast.Name)
                   and n.func.value.id == "nums" for n in ast.walk(statement)):
                return "列表的 index 最坏可能扫描整段输入。"
        elif isinstance(statement, ast.For) and not any(isinstance(n, ast.Break) for n in ast.walk(statement)):
            iterable = statement.iter
            if (isinstance(iterable, ast.Call) and isinstance(iterable.func, ast.Name)
                    and iterable.func.id == "enumerate" and iterable.args):
                iterable = iterable.args[0]
            if isinstance(iterable, ast.Name) and iterable.id == "nums":
                return "顺序遍历有可能检查每一个元素。"
    return None


def _name(node, identifier):
    return isinstance(node, ast.Name) and node.id == identifier


def _zero(node):
    return isinstance(node, ast.Constant) and type(node.value) is int and node.value == 0


def _nonnegative_best(body):
    """Recognize an accumulator that can never represent a negative result."""
    if not isinstance(body[-1], ast.Return) or not isinstance(body[-1].value, ast.Name):
        return False
    name = body[-1].value.id
    initialized = updated = False
    for statement in body[:-1]:
        # Do not infer control flow, aliases or a preceding all-negative special case.
        if not isinstance(statement, (ast.Assign, ast.AnnAssign, ast.For)):
            return False
        for part in ([statement] if not isinstance(statement, ast.For) else statement.body):
            if isinstance(part, ast.Assign):
                targets = part.targets
            elif isinstance(part, ast.AnnAssign):
                targets = [part.target]
            elif isinstance(part, ast.AugAssign) and not _name(part.target, name):
                continue
            else:
                return False
            if not all(isinstance(t, ast.Name) and t.id != "max" for t in targets):
                return False
            if not any(_name(t, name) for t in targets):
                continue
            value = part.value
            if not initialized:
                if isinstance(statement, ast.For) or not _zero(value):
                    return False
                initialized = True
            elif (isinstance(value, ast.Call) and _name(value.func, "max")
                  and len(value.args) >= 2 and not value.keywords
                  and any(_zero(arg) or _name(arg, name) for arg in value.args)):
                updated = True
            else:
                return False
        if isinstance(statement, ast.For) and (statement.orelse or not isinstance(statement.target, ast.Name)
                                               or statement.target.id in (name, "max")):
            return False
    return initialized and updated


def _immediate_child_read(method, first):
    """Consider only the first unconditional access, not guarded or deferred reads."""
    arguments = method.args.posonlyargs + method.args.args
    if len(arguments) < 2 or not isinstance(first, (ast.Assign, ast.AnnAssign, ast.Return)):
        return False
    root = arguments[1].arg
    pending = [first.value]
    while pending:
        item = pending.pop()
        if isinstance(item, ast.Attribute) and _name(item.value, root) and item.attr in {"left", "right"}:
            return True
        if isinstance(item, ast.Call):
            pending.extend(item.args)
        elif isinstance(item, ast.BinOp):
            pending.extend((item.left, item.right))
    return False


def parses_solution(code):
    """A narrow countercheck for categorical syntax claims, not proof of correctness.

    Only check a populated Solution class. Abstain on constructs with additional
    scope/control diagnostics not guaranteed by an AST-only parse.
    """
    try:
        tree = _parse(code)
    except (SyntaxError, RecursionError, ValueError, OverflowError):
        return False
    if any(isinstance(n, (ast.Break, ast.Continue, ast.Yield, ast.YieldFrom, ast.Await,
                          ast.Nonlocal, ast.Global, ast.NamedExpr, ast.AsyncFunctionDef))
           for n in ast.walk(tree)):
        return False
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "Solution":
            methods = [m for m in node.body if isinstance(m, ast.FunctionDef)]
            for method in methods:
                args = method.args.posonlyargs + method.args.args + method.args.kwonlyargs
                if len({arg.arg for arg in args}) != len(args):
                    return False
            if any(any(isinstance(sub, ast.Return) for sub in ast.walk(m)) for m in methods):
                return True
    return False


def inspect_python(code, problem=None, execution=None):
    if execution:
        observed = _from_run(execution)
        if observed:
            if execution.get("all_passed") and problem and problem.get("id") == 704:
                check = inspect_python(code, problem)
                if check["error_type"] == "时间复杂度风险":
                    observed["knowledge"] = check["knowledge"]
                    observed["analysis"] += " " + check["analysis"]
                    observed["hints"] = check["hints"]
            return observed
    try:
        tree = _parse(code)
    except SyntaxError as error:
        line = error.lineno
        version = f"Python {sys.version_info.major}.{sys.version_info.minor}"
        return _note("Python 语法错误", f"本地 {version} 语法",
                     f"本地 {version} 在第 {line or 1} 行附近无法解析。若版本不同，请以实际运行容器的语法检查为准。",
                     "报错位置的前一行是否已经写完？", "配对括号和引号，查看语句块的缩进与冒号。",
                     "先让最小的函数结构通过解析，再逐段放回逻辑并运行。")
    except (RecursionError, ValueError, OverflowError):
        return _note("暂无法分析", "代码结构", "输入结构超出本地静态分析预算，无法判断正确性。",
                     "能否先隔离有疑问的部分？", "选取一个最短分支，列出其输入输出。",
                     "简化嵌套或拆分表达式后再试。")
    pid = problem.get("id") if isinstance(problem, dict) else None
    methods = [method for cls in tree.body if isinstance(cls, ast.ClassDef) and cls.name == "Solution"
               for method in cls.body if isinstance(method, ast.FunctionDef) and not method.name.startswith("_")]
    target = None
    if problem and problem.get("python_template"):
        reference = re.search(r"^\s*def\s+(\w+)\s*\(", problem["python_template"], re.MULTILINE)
        if reference:
            target = next((m for m in methods if m.name == reference[1]), None)
    if methods and target is None and problem:
        return _note("接口需核对", "方法签名", "没有找到当前模板约定的入口方法。",
                     "测试驱动会调用哪个方法？", "对比模板与当前类中的入口名称和参数。",
                     "保留辅助函数，在题目约定的入口中组织调用并检查返回值。")
    if target:
        body = [s for s in target.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
        if not body or all(isinstance(s, ast.Pass) for s in body):
            return _note("实现不完整", "输入输出约定", "入口方法仍是占位结构，不能据此判断思路对错。",
                         "你能用一句话复述输入和期望返回值吗？", "先用纸笔演算示例，再换一个最小合法输入。",
                         "把手算时需要保留的信息写成变量，先实现一个可检查的步骤。")
        if pid == 53 and _nonnegative_best(body):
            return _note("全负输入的边界风险", "非空子数组与初始值",
                         "返回的最优值从零开始且只保留更大的值。需要核对是否无意中允许了空子数组。",
                         "题目允许一个元素也不选吗？",
                         "用只有一个负数的输入手算一轮，写出候选值、历史最优值和应有结果。",
                         "检查初始值是否来自一个合法的非空区间，再用全负和正负混合的数组验证。")
        if pid == 104 and _immediate_child_read(target, body[0]):
            return _note("空节点的边界风险", "树的递归终止条件",
                         "首条语句就读取子节点。空树或叶子的空子树可能没有可供访问的属性。",
                         "递归进入叶子的空子树时，参数仍然是节点吗？",
                         "用只有一个节点的树手算一轮，再追踪第一次进入空节点时读取的属性。",
                         "检查访问子节点前是否已经处理递归终止条件，并分别用空树和单节点树验证。")
        if (pid == 217 and len(body) == 1 and isinstance(body[0], ast.Return)
                and isinstance(body[0].value, ast.Constant) and type(body[0].value.value) is bool):
            return _note("固定返回值的逻辑问题", "输入与输出的对应", "返回值与输入无关，无法区分题目要求的两种情况。",
                         "所有数组都有重复元素吗？", "分别手算只有一个元素、含有两个相同元素的输入，写出期望输出。",
                         "指出哪一次比较能改变判断，修改后分别运行两种输入。")
        if pid == 1 and len(body) == 1 and isinstance(body[0], ast.Return):
            pair = body[0].value
            if (isinstance(pair, (ast.List, ast.Tuple)) and len(pair.elts) == 2
                    and all(isinstance(x, (ast.Name, ast.Constant)) for x in pair.elts)
                    and ast.dump(pair.elts[0]) == ast.dump(pair.elts[1])):
                return _note("重复使用同一下标", "不同下标", "返回值中的两个位置始终相同，与题目约束冲突。",
                             "数值相等时，两个位置也可以一样吗？", "把两个相等元素分别标上位置，尝试手算。",
                             "在返回前检查两个位置是否不同，并核对它们对应的和。")
        if pid == 704 and (reason := _linear_search(body)):
            return _note("时间复杂度风险", "有序查找", reason + "需要与题目的对数时间要求对照。",
                         "目标在最后时，需要比较多少次？", "换成一个不存在的目标，追踪查找过程和返回行为。",
                         "利用有序条件，让每次比较都能排除一段区间，并定义查找失败时的返回值。")
    line = _neighbor_risk(target or tree)
    if line:
        return _note("可能存在边界条件错误", "列表索引", f"第 {line} 行读取相邻位置，需要验证最后一轮的索引。",
                     "每轮都一定存在下一个元素吗？", "取长度为 2 的列表，写出最后一轮访问的两个位置。",
                     "对照有效下标范围，确保访问相邻位置前满足边界条件。")
    return _note("未匹配到已知问题", "待进一步分析", "有限规则没有发现明确问题，仍需验证返回结果。",
                 "哪条题目约束最可能被忽略？", "用最短合法输入和一个普通输入，分别预测返回值。",
                 "选一轮说明变量含义，检查终止条件和每条返回路径。")
