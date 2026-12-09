import ast
import re
from pathlib import Path

GRAPH = ast.parse(Path("app/agent/graph.py").read_text())
MAP = Path("frontend/trail-map.js").read_text()
ON_THE_MAP = {"START": "message", "END": "reply", "sanitize": "guard", "context": "guard"}


def name_of(node: ast.expr) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and node.id in ("START", "END"):
        return node.id
    raise AssertionError(f"unexpected graph node {ast.dump(node)}")


def returned(value: ast.expr) -> set[str]:
    if isinstance(value, ast.IfExp):
        return returned(value.body) | returned(value.orelse)
    return {name_of(value)}


def graph_edges() -> set[tuple[str, str]]:
    routers = {
        fn.name: {dst for ret in ast.walk(fn) if isinstance(ret, ast.Return) and ret.value is not None for dst in returned(ret.value)}
        for fn in GRAPH.body
        if isinstance(fn, ast.FunctionDef) and fn.name.startswith("_after_")
    }
    edges = set()
    for call in ast.walk(GRAPH):
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)):
            continue
        if call.func.attr == "add_edge":
            edges.add((name_of(call.args[0]), name_of(call.args[1])))
        elif call.func.attr == "add_conditional_edges":
            src, router = name_of(call.args[0]), call.args[1].id
            edges |= {(src, dst) for dst in routers[router]}
    return edges


def test_the_map_draws_every_edge_of_the_agent_graph_and_nothing_else() -> None:
    expected = set()
    for src, dst in graph_edges():
        a, b = ON_THE_MAP.get(src, src), ON_THE_MAP.get(dst, dst)
        if a != b:
            expected.add(f"{a}>{b}")
    drawn = set(re.findall(r'"([a-z_]+>[a-z_]+)": "M', MAP))
    assert expected and drawn == expected, (sorted(expected - drawn), sorted(drawn - expected))


def test_every_graph_node_has_a_sign_on_the_map() -> None:
    nodes = {name_of(call.args[0]) for call in ast.walk(GRAPH) if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "add_node"}
    signs = set(re.findall(r"^    ([a-z_]+): \{ label:", MAP, re.M))
    assert {ON_THE_MAP.get(n, n) for n in nodes} | {"message", "reply"} == signs
