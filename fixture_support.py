"""Repository-local, portable regression fixture paths (test support only)."""
import json
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / 'tests' / 'fixtures'

def fixture_json(path):
    path = Path(path)
    data = json.loads(path.read_text(encoding='utf-8'))
    def resolve(value):
        if isinstance(value, list):
            return [resolve(item) for item in value]
        if isinstance(value, dict):
            return {key: str((path.parent / item).resolve())
                    if key in ('local', 'source_pdf') and isinstance(item, str)
                    and item and not Path(item).is_absolute() else resolve(item)
                    for key, item in value.items()}
        return value
    return resolve(data)
