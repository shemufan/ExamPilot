import json

from app.application.schemas.agent import KnowledgeInput
from scripts.export_agent_schemas import export_schemas


def test_export_generates_eight_versioned_dto_schemas_and_detects_drift(tmp_path):
    target = tmp_path / "1.0"
    assert not export_schemas(target, check=False)
    schemas = {path.name for path in target.glob("*.schema.json")}
    assert schemas == {
        f"{name}{direction}.schema.json"
        for name in ("Assessment", "Knowledge", "Planning", "Question")
        for direction in ("Input", "Output")
    }

    knowledge = target / "KnowledgeInput.schema.json"
    assert json.loads(knowledge.read_text(encoding="utf-8")) == KnowledgeInput.model_json_schema()
    assert not export_schemas(target, check=True)

    planning = target / "PlanningInput.schema.json"
    planning.unlink()
    knowledge.write_text("{}\n", encoding="utf-8")
    assert set(export_schemas(target, check=True)) == {knowledge, planning}
    assert knowledge.read_text(encoding="utf-8") == "{}\n"
    assert not planning.exists()
