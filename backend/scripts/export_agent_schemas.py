"""Export the Agent DTO JSON Schemas from the locked backend environment."""

import argparse
import json
from pathlib import Path

from app.application.schemas import agent

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "contracts" / "agent" / "1.0"


def export_schemas(destination: Path, *, check: bool) -> list[Path]:
    """Generate the schemas or identify missing and outdated files in read-only mode."""
    if not check:
        destination.mkdir(parents=True, exist_ok=True)

    outdated = []
    for name in agent.__all__:
        model = getattr(agent, name)
        path = destination / f"{name}.schema.json"
        expected = json.dumps(
            model.model_json_schema(), ensure_ascii=False, indent=2, sort_keys=True
        )
        expected += "\n"
        if check:
            if not path.is_file() or path.read_text(encoding="utf-8") != expected:
                outdated.append(path)
        else:
            path.write_text(expected, encoding="utf-8", newline="\n")
    return outdated


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check schema files without writing")
    args = parser.parse_args()

    outdated = export_schemas(SCHEMA_DIR, check=args.check)
    for path in outdated:
        print(f"Missing or outdated Agent schema: {path}")
    return int(bool(outdated))


if __name__ == "__main__":
    raise SystemExit(main())
