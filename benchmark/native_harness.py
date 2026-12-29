import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, "src")
from eng_verify import check_equation, convert_quantity, verify_calculation

PREAMBLE = "Solve the engineering problem. Final answer only as JSON with value, unit, conclusion, and extra if needed."
TOOLS = {
    "verify_calculation": verify_calculation,
    "check_equation": check_equation,
    "convert_quantity": convert_quantity,
}
QTY={"anyOf":[{"type":"string"},{"type":"number"},{"type":"object","properties":{"value":{"type":"number"},"unit":{"type":"string"},"tol_pct":{"type":"number"},"tol_abs":{"anyOf":[{"type":"number"},{"type":"string"}]}},"required":["value"],"additionalProperties":False}]}
DECLARATIONS=[
 {"name":"verify_calculation","description":"Verify calculation units bounds claimed","parametersJsonSchema":{"type":"object","properties":{"expression":{"type":"string"},"inputs":{"type":"object","additionalProperties":QTY},"output_unit":{"type":"string"},"claimed_result":{"anyOf":[{"type":"string"},{"type":"number"}]},"bounds":{"type":"object","properties":{"min":{"type":"string"},"max":{"type":"string"},"typical":{"type":"string"},"abs_min":{"type":"string"},"abs_max":{"type":"string"},"derating_factor":{"type":"number"},"safety_factor":{"type":"object","properties":{"limit":{"type":"string"},"min_required":{"type":"number"},"warn_below":{"type":"number"},"mode":{"type":"string","enum":["upper_limit","lower_limit"]}},"required":["limit","min_required"],"additionalProperties":False}},"additionalProperties":False}},"required":["expression","inputs"],"additionalProperties":False}},
 {"name":"check_equation","description":"Check equation dimensions solve","parametersJsonSchema":{"type":"object","properties":{"equation":{"type":"string"},"variables":{"type":"object","additionalProperties":QTY},"solve_for":{"type":"string"},"reference_expression":{"type":"string"},"output_unit":{"type":"string"}},"required":["equation","variables"],"additionalProperties":False}},
 {"name":"convert_quantity","description":"Convert units","parametersJsonSchema":{"type":"object","properties":{"value":{"type":"number"},"from_unit":{"type":"string"},"to_unit":{"type":"string"}},"required":["value","from_unit","to_unit"],"additionalProperties":False}},
]
PYTHON_DECLARATION = {
    "name": "python",
    "description": "Run Python code and return stdout",
    "parameters": {
        "type": "OBJECT",
        "properties": {"code": {"type": "STRING"}},
        "required": ["code"],
    },
}


def build_request(case, condition):
    request = {"contents": [{"role": "user", "parts": [{"text": PREAMBLE + "\n" + case["prompt"]}]}]}
    if condition == "B":
        request["tools"]=[{"functionDeclarations":DECLARATIONS}];request["toolConfig"]={"functionCallingConfig":{"mode":"VALIDATED"}}
    elif condition == "C":
        request["tools"]=[{"functionDeclarations":[PYTHON_DECLARATION]}];request["toolConfig"]={"functionCallingConfig":{"mode":"VALIDATED"}}
    return request


def execute_tool(name, args):
    if name == "python":
        done = subprocess.run(
            [sys.executable, "-I", "-c", args["code"]],
            capture_output=True, text=True, timeout=10, check=False,
        )
        return {"stdout": done.stdout, "stderr": done.stderr, "returncode": done.returncode}
    try:
        args={k:(json.loads(v) if k in {"inputs","bounds","variables"} and isinstance(v,str) else v) for k,v in args.items()}
        return TOOLS[name](**args)
    except Exception as exc:  # noqa: BLE001
        return {"status": "ERROR", "diagnostics": [{"code": "TOOL_ARGUMENT_ERROR", "message": str(exc)}]}


def run_case(case, condition, transport):
    request = build_request(case, condition)
    calls = []
    for _ in range(5):
        reply = transport(request)
        parts = reply["candidates"][0]["content"]["parts"]
        call = next((p["functionCall"] for p in parts if "functionCall" in p), None)
        if call is None:
            text = "".join(p.get("text", "") for p in parts)
            return {"case": case["id"], "condition": condition, "final": json.loads(text.strip().removeprefix("```json").removesuffix("```").strip()), "tool_calls": calls}
        output = execute_tool(call["name"], call.get("args", {}))
        calls.append({"name": call["name"], "args": call.get("args", {}), "output": output})
        request["contents"].append({"role": "model", "parts": parts})
        request["contents"].append({
            "role": "user",
            "parts": [{"functionResponse": {"id": call.get("id"), "name": call["name"], "response": {"output": output}}}],
        })
    request["toolConfig"]={"functionCallingConfig":{"mode":"NONE"}}
    reply=transport(request);parts=reply["candidates"][0]["content"]["parts"];text="".join(p.get("text","") for p in parts)
    return {"case":case["id"],"condition":condition,"final":json.loads(text.strip().removeprefix("```json").removesuffix("```").strip()),"tool_calls":calls,"forced_final":True}


def gemini_transport(model):
    helper = os.path.expanduser("~/workspace/custom-connectors/custom.gemini/bin/generate.py")

    def send(payload):
        time.sleep(13)
        done = subprocess.run(
            [sys.executable, helper, model], input=json.dumps(payload),
            capture_output=True, text=True, timeout=180, check=False,
        )
        
        if done.returncode and "429" in done.stderr or "503" in done.stderr:
            time.sleep(20)
            return send(payload)
        if done.returncode: raise RuntimeError(done.stderr)
        return json.loads(done.stdout)

    return send


if __name__ == "__main__":
    model = sys.argv[1]
    cases = json.loads(Path("benchmark/cases.json").read_text())
    if isinstance(cases, dict):
        cases = cases["cases"]
    transport = gemini_transport(model)
    out = Path("benchmark/results/flash-lite-pilot-v2.jsonl")
    done = set()
    if out.exists():
        for line in out.read_text().splitlines():
            r = json.loads(line); done.add((r["case"], r["condition"]))
    with out.open("a") as f:
        for case in cases:
            for condition in "ABC":
                if (case["id"], condition) in done: continue
                try:
                    result = run_case(case, condition, transport)
                except Exception as exc:  # noqa: BLE001
                    result = {"case": case["id"], "condition": condition, "final": None, "error": str(exc), "tool_calls": []}
                f.write(json.dumps(result) + "\n"); f.flush()
                print(case["id"], condition, result["final"], flush=True)
