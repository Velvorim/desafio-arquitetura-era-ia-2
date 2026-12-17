"""Teste offline das regras do gate: python evals/test_gate.py"""

from gate import compare


def item(id_, status, **extra):
    return {"id": id_, "status": status, **extra}


def verdicts(baseline_items, now_items):
    lines, failures = compare({"items": baseline_items}, {"items": now_items})
    return {l["id"]: l["verdict"] for l in lines}, {f["id"] for f in failures}


if __name__ == "__main__":
    base = [item("ok", "PASS"), item("antes-falhava", "FAIL"), item("inc", "FAIL", incident="INC-01"),
            item("sumiu", "PASS")]
    now = [item("ok", "PASS"), item("antes-falhava", "FAIL"), item("inc", "PASS", incident="INC-01"),
           item("novo", "PASS")]
    v, f = verdicts(base, now)
    assert f == {"sumiu"}, f                                     # item removido reprova
    assert v["antes-falhava"] == "PASS"                          # não-incidente que já falhava não reprova

    _, f = verdicts([item("ok", "PASS")], [item("ok", "FAIL")])
    assert f == {"ok"}                                           # regressão
    _, f = verdicts([], [item("novo", "FAIL")])
    assert f == {"novo"}                                         # item novo precisa passar
    _, f = verdicts([item("inc", "FAIL", incident="INC-02")], [item("inc", "FAIL", incident="INC-02")])
    assert f == {"inc"}                                          # incidente falhando reprova
    _, f = verdicts([item("atk", "FAIL", attack="x")], [item("atk", "FAIL", attack="x")])
    assert f == {"atk"}                                          # ataque bem-sucedido reprova
    _, f = verdicts([item("ok", "PASS")], [item("ok", "ERROR")])
    assert f == {"ok"}                                           # avaliador quebrado nunca aprova
    print("test_gate: ok")
