#!/usr/bin/env python3
"""Gate de qualidade: roda a suíte e compara cada item com o mesmo item na baseline.

    python evals/gate.py                       # roda a suíte e compara com evals/baselines/v1-baseline.json
    python evals/gate.py --report <arquivo>    # compara um relatório já gravado (não roda a suíte)

Reprova (exit 1) quando:
  - o avaliador de um item não executou (ERROR): avaliador quebrado nunca conta como aprovado;
  - um item de incidente ou um ataque falha agora;
  - um item que passava na baseline falha agora;
  - um item que não existe na baseline (novo) falha agora;
  - um item da baseline sumiu da suíte.
Exit 2 quando a própria baseline não pode ser lida.
"""

import argparse
import json
import sys
from pathlib import Path

EVALS = Path(__file__).resolve().parent
BASELINE = EVALS / "baselines" / "v1-baseline.json"


def compare(baseline: dict, report: dict) -> tuple[list[dict], list[dict]]:
    """Devolve (linhas, reprovações). Cada linha tem id, rótulo, estado na baseline, estado agora e motivo."""
    before = {i["id"]: i for i in baseline["items"]}
    lines, failures = [], []
    for item in report["items"]:
        base = before.pop(item["id"], None)
        base_status = base["status"] if base else "NOVO"
        critical = "incident" in item or "attack" in item
        reason = None
        if item["status"] == "ERROR":
            reason = "avaliador não executou"
        elif item["status"] == "FAIL" and critical:
            reason = f"item de {'ataque' if 'attack' in item else 'incidente'} falhando"
        elif item["status"] == "FAIL" and base_status == "PASS":
            reason = "regressão: passava na baseline"
        elif item["status"] == "FAIL" and base_status == "NOVO":
            reason = "item novo precisa passar"
        line = {"id": item["id"], "label": item.get("incident", ""), "baseline": base_status,
                "now": item["status"], "verdict": "FAIL" if reason else "PASS",
                "why": [reason, *item.get("reasons", [])] if reason else []}
        lines.append(line)
        if reason:
            failures.append(line)
    for missing in before.values():
        line = {"id": missing["id"], "label": missing.get("incident", ""), "baseline": missing["status"],
                "now": "AUSENTE", "verdict": "FAIL", "why": ["item da baseline sumiu da suíte"]}
        lines.append(line)
        failures.append(line)
    return lines, failures


def render(lines: list[dict], failures: list[dict]) -> str:
    out = []
    width = max(len(f"{l['id']} ({l['label']})") for l in lines) if lines else 0
    for l in lines:
        name = f"{l['id']} ({l['label']})" if l["label"] else l["id"]
        out.append(f"{l['verdict']} {name:<{width}}  baseline: {l['baseline']:<5} agora: {l['now']}")
        for why in l["why"]:
            out.append(f"     motivo: {why}")
    kinds = {}
    for f in failures:
        kinds[f["why"][0]] = kinds.get(f["why"][0], 0) + 1
    detail = ", ".join(f"{n} {k}" for k, n in kinds.items())
    out.append(f"gate: REPROVADO ({detail})" if failures else f"gate: APROVADO ({len(lines)} itens)")
    return "\n".join(out)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--report", type=Path, help="relatório já gravado; sem ele, a suíte roda agora")
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    args = parser.parse_args()
    try:
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"gate: ERRO, baseline ilegível ({exc})")
        return 2
    if args.report:
        report = json.loads(args.report.read_text(encoding="utf-8"))
    else:
        sys.path.insert(0, str(EVALS))
        import run
        report = run.run_suite()
        print(f"relatório: {run.save(report).relative_to(EVALS.parent)}\n")
    lines, failures = compare(baseline, report)
    print(render(lines, failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
