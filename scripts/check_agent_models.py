#!/usr/bin/env python3
"""check_agent_models.py <agent-models.json> <agent-models-1.schema.json> — PiEv's table of external agents'
own models and thinking levels (T-0366), checked before it is committed: it fits the schema (jsonschema if
installed), every default_level is one of that model's thinking_levels, and no agent lists a model twice."""

import json
import sys


def problems(table, schema):
    out = []
    try:
        import jsonschema  # noqa: PLC0415
        out += [f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}"
                for e in jsonschema.Draft202012Validator(schema).iter_errors(table)][:20]
    except ImportError:
        pass
    for aid, a in (table.get("agents") or {}).items():
        seen = set()
        for m in a.get("models", []):
            v = m.get("value")
            if v in seen:
                out.append(f"agents/{aid}: model {v!r} twice")
            seen.add(v)
            d = m.get("default_level")
            if d and d not in m.get("thinking_levels", []):
                out.append(f"agents/{aid}/{v}: default_level {d!r} not in thinking_levels")
    return out


def main(argv):
    if len(argv) != 3:
        sys.exit(__doc__)
    with open(argv[1], encoding="utf-8") as f:
        table = json.load(f)
    with open(argv[2], encoding="utf-8") as f:
        schema = json.load(f)
    found = problems(table, schema)
    for p in found:
        print(f"check_agent_models: {p}", file=sys.stderr)
    if found:
        return 1
    count = sum(len(a["models"]) for a in table["agents"].values())
    print(f"check_agent_models: OK ({len(table['agents'])} agents, {count} models, updated {table['updated']})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
