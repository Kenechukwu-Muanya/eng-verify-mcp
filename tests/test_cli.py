import io
import json

from eng_verify.cli import main


def run_cli(capsys, argv, stdin=""):
    import sys

    old_stdin = sys.stdin
    sys.stdin = io.StringIO(stdin)
    try:
        code = main(argv)
    finally:
        sys.stdin = old_stdin
    captured = capsys.readouterr()
    return code, json.loads(captured.out), captured.err


def test_cli_check_pass_and_fail_exit_codes(capsys):
    code, payload, _ = run_cli(capsys, [
        "check", "--expression", "F*L*c/I",
        "--input", "F=500 N", "--input", "L=600 mm",
        "--input", "c=15 mm", "--input", "I=45000 mm^4",
        "--output-unit", "MPa", "--claimed", "100 MPa",
    ])
    assert code == 0
    assert payload["status"] == "PASS"

    code, payload, _ = run_cli(capsys, [
        "check", "--expression", "F*L*c/I",
        "--input", "F=500 N", "--input", "L=600 mm",
        "--input", "c=15 mm", "--input", "I=45000 mm^4",
        "--output-unit", "MPa", "--claimed", "0.1 MPa",
    ])
    assert code == 1
    assert payload["status"] == "FAIL"


def test_cli_solve_and_convert(capsys):
    code, payload, _ = run_cli(capsys, [
        "solve", "--equation", "R_tot = R1 + R2",
        "--var", "R_tot=10 kohm", "--var", "R1=3.3 kohm",
        "--solve-for", "R2", "--output-unit", "kohm",
    ])
    assert code == 0, payload
    assert payload["numeric_solutions"][0]["value"] == 6.7

    code, payload, _ = run_cli(capsys, ["convert", "45", "degC", "K"])
    assert code == 0
    assert payload["value"] == 318.15


def test_cli_error_exit_code(capsys):
    code, payload, _ = run_cli(capsys, ["convert", "1", "m", "s"])
    assert code == 2
    assert payload["status"] == "ERROR"


def test_cli_bad_json_is_structured_error(capsys):
    code, payload, err = run_cli(capsys, ["check", "--json", "-"], stdin="{not json")
    assert code == 2
    assert payload["status"] == "ERROR"
    assert "Traceback" not in err


def test_cli_non_object_json_is_structured_error(capsys):
    code, payload, err = run_cli(capsys, ["check", "--json", "-"], stdin="[1, 2]")
    assert code == 2
    assert payload["status"] == "ERROR"
    assert "Traceback" not in err


def test_cli_unknown_json_keys_are_structured_error(capsys):
    code, payload, err = run_cli(
        capsys, ["check", "--json", "-"],
        stdin=json.dumps({"expression": "x", "inputs": {"x": "1 m"}, "bogus": 1}),
    )
    assert code == 2
    assert payload["status"] == "ERROR"
    assert "Traceback" not in err


def test_cli_bad_bounds_json_is_structured_error(capsys):
    code, payload, err = run_cli(capsys, [
        "check", "--expression", "x", "--input", "x=1 m", "--bounds-json", "{bad",
    ])
    assert code == 2
    assert payload["status"] == "ERROR"
    assert "Traceback" not in err
