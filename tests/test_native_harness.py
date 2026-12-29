import json

from benchmark.native_harness import build_request, run_case


def test_build_request_conditions():
    case = {"id": 1, "prompt": "2+2?"}
    assert "tools" not in build_request(case, "A")
    assert build_request(case, "B")["tools"][0]["functionDeclarations"][0]["name"] == "verify_calculation"
    assert build_request(case, "C")["tools"][0]["functionDeclarations"][0]["name"] == "python"


def test_run_case_executes_tool_and_returns_final():
    replies = [
        {"candidates": [{"content": {"parts": [{"functionCall": {"name": "python", "args": {"code": "print(4)"}}}]}}]},
        {"candidates": [{"content": {"parts": [{"text": json.dumps({"value": 4, "unit": "1", "conclusion": "na"})}]}}]},
    ]
    result = run_case({"id": 1, "prompt": "2+2?"}, "C", lambda payload: replies.pop(0))
    assert result["final"]["value"] == 4
    assert result["tool_calls"][0]["output"]["stdout"].strip() == "4"

def test_b_schema_uses_native_objects():
    decl=build_request({"id":1,"prompt":"x"},"B")["tools"][0]["functionDeclarations"][0]
    schema=decl.get("parametersJsonSchema") or decl.get("parameters_json_schema")
    assert schema["properties"]["inputs"]["type"]=="object"
    assert schema["properties"]["bounds"]["type"]=="object"

def test_tool_limit_forces_final():
    replies=[{"candidates":[{"content":{"parts":[{"functionCall":{"name":"python","args":{"code":"print(4)"}}}]}}]} for _ in range(5)]+[{"candidates":[{"content":{"parts":[{"text":json.dumps({"value":4,"unit":"1","conclusion":"na"})}]}}]}]
    seen=[]
    def transport(payload):
        seen.append(json.loads(json.dumps(payload))); return replies.pop(0)
    result=run_case({"id":1,"prompt":"2+2?"},"C",transport)
    assert result["final"]["value"]==4
    assert seen[-1]["toolConfig"]["functionCallingConfig"]["mode"]=="NONE"
