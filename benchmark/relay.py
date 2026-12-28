import json
import sys
from pathlib import Path

try:
    from eng_verify import check_equation, convert_quantity, verify_calculation
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from eng_verify import check_equation, convert_quantity, verify_calculation

TOOLS = {
    "verify_calculation": verify_calculation,
    "check_equation": check_equation,
    "convert_quantity": convert_quantity,
}


def main():
    payload = json.load(sys.stdin)
    tool = payload.get("tool")
    if tool not in TOOLS:
        print(f"unknown tool: {tool!r}", file=sys.stderr)
        return 2
    arguments = payload.get("arguments")
    if not isinstance(arguments, dict):
        print("arguments must be a JSON object", file=sys.stderr)
        return 2
    result = TOOLS[tool](**arguments)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
