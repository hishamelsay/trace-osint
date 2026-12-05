"""Print the application's internal import graph and check it for cycles.

Phase 1.1 moved settings handling around, so this makes the result reviewable
without reading every file: which modules import which, and whether the graph is
still acyclic.

    ./.venv/bin/python scripts/import_graph.py
"""

from __future__ import annotations

import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"


def module_name(path: Path) -> str:
    relative = path.relative_to(APP).with_suffix("")
    parts = ["app", *relative.parts]
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def app_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("app"):
            found.add(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("app"):
                    found.add(alias.name)
    return found


def main() -> None:
    graph = {module_name(path): app_imports(path) for path in sorted(APP.rglob("*.py"))}
    print(f"{len(graph)} modules under app/\n")
    for name in sorted(graph):
        print(name)
        if graph[name]:
            for target in sorted(graph[name]):
                print(f"    -> {target}")
        else:
            print("    -> (no internal imports)")

    # Depth-first search for a back edge.
    state: dict[str, int] = {}
    stack: list[str] = []
    cycles: list[str] = []

    def visit(node: str) -> None:
        state[node] = 1
        stack.append(node)
        for target in graph.get(node, ()):
            if target not in graph:
                continue
            if state.get(target) == 1:
                start = stack.index(target)
                cycles.append(" -> ".join([*stack[start:], target]))
            elif state.get(target, 0) == 0:
                visit(target)
        stack.pop()
        state[node] = 2

    for node in sorted(graph):
        if state.get(node, 0) == 0:
            visit(node)

    print()
    if cycles:
        print("cycles found:")
        for cycle in cycles:
            print("  " + cycle)
        raise SystemExit(1)
    print("no import cycles in the application package")

    request_layer = {name: targets for name, targets in graph.items() if name.startswith("app.api")}
    offenders = {
        name: sorted(t for t in targets if t.startswith("app.api.routers"))
        for name, targets in request_layer.items()
    }
    offenders = {name: hits for name, hits in offenders.items() if hits}
    print("request-layer modules importing routers:", offenders or "none")


if __name__ == "__main__":
    main()
