import ast
import importlib
from graphlib import TopologicalSorter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "backend/app"


def module_name(path):
    parts = list(path.relative_to(APP.parent).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def import_graph():
    modules = {module_name(path): path for path in APP.rglob("*.py")}
    graph = {name: set() for name in modules}
    for name, path in modules.items():
        package = name if path.name == "__init__.py" else name.rpartition(".")[0]
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                imported = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                prefix = node.module or ""
                if node.level:
                    prefix = importlib.util.resolve_name("." * node.level + prefix, package)
                imported = [prefix, *(prefix + "." + alias.name for alias in node.names)]
            else:
                continue
            graph[name].update(target for target in imported if target in modules)
    return graph


def test_application_import_graph_has_no_cycles_or_inverted_dependencies():
    graph = import_graph()
    assert len(tuple(TopologicalSorter(graph).static_order())) == len(graph)
    for source, targets in graph.items():
        if source.startswith("app.domain"):
            assert all(target.startswith("app.domain") for target in targets), source
        if source.startswith("app.application"):
            assert all(
                target.startswith(("app.application", "app.domain")) for target in targets
            ), source
        assert not any(target.startswith("tests") for target in targets)


def test_production_sources_do_not_import_test_fakes_or_forbidden_backends():
    forbidden = {"redis", "celery", "chromadb", "qdrant_client", "pymilvus", "tests"}
    for path in APP.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                roots = {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                roots = {(node.module or "").split(".")[0]}
            else:
                continue
            assert not roots & forbidden, path
