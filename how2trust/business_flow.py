"""Project source-ordered call sites onto the production collaboration modules."""

from collections import Counter, defaultdict, deque


def _walk(steps):
    for step in steps:
        yield step
        for branch in step.get("branches", ()):
            yield from _walk(branch["steps"])


def _project(steps, owner_module, owners, participating, calls):
    result = []
    for step in steps:
        branches = step.get("branches")
        if branches:
            projected = [{"label": b["label"], "steps": _project(b["steps"], owner_module, owners,
                                                                participating, calls)} for b in branches]
            if any(b["steps"] for b in projected):
                result.append({**step, "branches": projected})
        elif step["kind"] == "call" and step.get("edgeId") in calls:
            target = step["targetId"]
            same_module = owner_module == owners[target]
            if not same_module or target in participating:
                result.append({**step, "moduleId": owners[target], "internal": same_module})
        elif step["kind"] == "call" and step.get("targetName") == "sys.exit":
            result.append({**step, "kind": "raise", "label": step["label"] + " · 引发 SystemExit"})
        elif step["kind"] in {"return", "raise", "break", "continue", "await", "yield"}:
            # Even without a crossing inside this branch, an early exit or
            # suspended computation changes how the next crossing is reached.
            result.append(step)
    return result


def business_flow(graph, collaboration):
    """Return entry/implementation starts and one ordered outline per participating function.

    References to other outlines are kept as calls. A repeated or recursive
    invocation is a distinct site, without copying all downstream executions.
    """
    owners = {key: module["id"] for module in collaboration["modules"] for key in module["nodeIds"]}
    orders = graph.get("executionOrder", {})
    calls = {e["id"] for e in graph["edges"] if e["kind"] == "calls"
             and e["source"] in owners and e["target"] in owners}
    participating = set()
    callers = defaultdict(set)
    unresolved = Counter()
    for key, steps in orders.items():
        if key not in owners:
            continue
        for step in _walk(steps):
            if step["kind"] != "call":
                continue
            if step.get("category") == "unresolved":
                unresolved[key] += 1
            if step.get("edgeId") not in calls:
                continue
            target = step["targetId"]
            if owners[key] == owners[target]:
                callers[target].add(key)
            else:
                participating.add(key)

    # Keep a same-group wrapper precisely when it may lead to a crossing.
    # Mark against the actual ordered call sites, avoiding phantom flow from
    # unreachable edges that still exist in a general static call graph.
    pending = deque(participating)
    while pending:
        for caller in callers[pending.popleft()]:
            if caller not in participating:
                participating.add(caller)
                pending.append(caller)

    outlines = {key: _project(orders[key], owners[key], owners, participating, calls)
                for key in sorted(participating)}
    entries = {n["id"] for n in graph["nodes"] if n["kind"] == "entry" and n["id"] in owners}
    starts = []
    for edge in sorted((e for e in graph["edges"] if e["source"] in entries and e["kind"] in {"handles", "calls"}),
                       key=lambda e: (e["source"], e["file"], e["line"], e["column"], e["id"])):
        entry, target = edge["source"], edge["target"]
        if target in orders and target in owners and (target in participating or owners[entry] != owners[target]):
            starts.append({"entryId": entry, "entryModuleId": owners[entry], "edgeId": edge["id"],
                           "nodeId": target, "moduleId": owners[target]})
    starts.extend({"nodeId": key, "moduleId": owners[key]} for key in outlines)
    visible_starts = {s["nodeId"] for s in starts}
    return {"starts": starts, "steps": outlines,
            "unresolved": {key: unresolved[key] for key in sorted(unresolved)
                           if key in visible_starts}}
