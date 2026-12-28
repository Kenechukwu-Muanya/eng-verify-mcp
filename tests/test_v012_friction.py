from eng_verify import check_equation, verify_calculation


def test_caret_power_cases():
    r=verify_calculation("x^2 + y^3", {"x":3,"y":2}, claimed_result=17)
    assert r["status"]=="PASS" and r["computed"]["value"]==17
    r=verify_calculation("-2^2 + 2^3^2 + 10^-3", {}, claimed_result=508.001)
    assert r["status"]=="PASS"

def test_bounds_mismatch_hint_is_actionable():
    r=verify_calculation("stress", {"stress":"170 MPa"}, output_unit="MPa", claimed_result="170 MPa", bounds={"safety_factor":{"limit":"250","min_required":2,"mode":"upper_limit"}})
    text=str(r)
    assert r["status"]=="ERROR"
    assert "MPa" in text and "250" in text and "safety_factor.limit" in text

def test_extra_field_hint_lists_valid_keys():
    r=verify_calculation("x", {"x":1}, bounds={"operating_max":"2"})
    text=str(r)
    assert r["status"]=="ERROR" and "operating_max" in text and "abs_max" in text and "safety_factor" in text

def test_check_equation_solve_for_target_unit_mismatch_not_consistent():
    r=check_equation("F = 0.5*rho*Cd*A*v", {"rho":"1.225 kg/m^3","Cd":0.8,"A":"0.5 m^2","v":"20 m/s"}, solve_for="F", output_unit="N")
    assert r["status"]=="ERROR"
    assert r["dimensionally_consistent"] is False
