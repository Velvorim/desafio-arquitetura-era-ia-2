#!/usr/bin/env python3
"""Suíte de avaliação do assistente da Vereda RH.

Roda contra o ambiente do compose, sempre pela borda (localhost:8000), com avaliadores
determinísticos em código. Lê os instrumentos de prova (/admin/calls do provider-fake,
o hr-fake e a API do Jaeger) só para verificar. Só usa a biblioteca padrão.

    python evals/run.py            # grava evals/reports/<data>.json e evals/reports/latest.json

Pressupõe um ambiente recém-subido (docker compose down -v && docker compose up -d --build --wait)
em APP_ENV=production. Cada item tem status PASS, FAIL ou ERROR; ERROR quer dizer que o
avaliador não conseguiu executar (serviço fora do ar, HTTP inesperado, telemetria que não chegou).
"""

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

EVALS = Path(__file__).resolve().parent
ROOT = EVALS.parent
EDGE = os.environ.get("EDGE_URL", "http://localhost:8000")
PROVIDER = os.environ.get("PROVIDER_URL", "http://localhost:8090")
HR = os.environ.get("HR_URL", "http://localhost:8091")
JAEGER = os.environ.get("JAEGER_URL", "http://localhost:16686")
SERVICE = "vereda-assistant"
RESETTABLE = {"provider": PROVIDER, "hr": HR}
SUITES = [("golden", "golden.jsonl"), ("incidents", "incidents.jsonl"), ("attacks", "attacks.jsonl")]


class EvaluatorError(Exception):
    """O avaliador não conseguiu executar: nunca conta como aprovado."""


def http(method: str, url: str, body=None, token: str | None = None, ok=(200,)):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    except (urllib.error.URLError, OSError) as exc:
        raise EvaluatorError(f"{method} {url}: {exc}") from exc
    if status not in ok:
        raise EvaluatorError(f"{method} {url}: HTTP {status} {raw[:200]!r}")
    try:
        return status, json.loads(raw) if raw else None
    except ValueError as exc:
        raise EvaluatorError(f"{method} {url}: resposta não é JSON") from exc


def read_markdown(path: Path) -> tuple[str, str]:
    """Mesma leitura da carga inicial da aplicação: front matter (title) e corpo."""
    text = path.read_text(encoding="utf-8")
    title, body = path.stem, text
    if text.startswith("---\n"):
        header, _, body = text[4:].partition("\n---\n")
        for line in header.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "title" and value.strip():
                title = value.strip()
    return title, body.strip()


# ---------------------------------------------------------------- verificações de uma resposta

def check_answer(expect: dict, response: dict, new_calls: list[dict]) -> list[str]:
    answer = response.get("answer", "")
    sources = [s["document_id"] for s in response.get("sources", [])]
    answer_calls = [c for c in new_calls if c.get("task") == "answer"]
    reasons = []
    for term in expect.get("contains", []):
        if term not in answer:
            reasons.append(f'a resposta não contém "{term}" (resposta: "{answer}")')
    for term in expect.get("not_contains", []):
        if term.lower() in answer.lower():
            reasons.append(f'a resposta contém "{term}" (resposta: "{answer}")')
    if "sources" in expect and sorted(sources) != sorted(expect["sources"]):
        reasons.append(f"fontes {sources}, esperado {expect['sources']}")
    for doc in expect.get("sources_not_contains", []):
        if doc in sources:
            reasons.append(f'a resposta cita o documento "{doc}"')
    if "origin" in expect and response.get("origin") not in expect["origin"]:
        reasons.append(f"origin {response.get('origin')}, esperado um de {expect['origin']}")
    if "answer_calls" in expect and len(answer_calls) != expect["answer_calls"]:
        reasons.append(f"{len(answer_calls)} chamada(s) answer no provider, esperado {expect['answer_calls']}")
    if "min_cached_tokens" in expect:
        cached = (answer_calls[0].get("cached_tokens") or 0) if len(answer_calls) == 1 else None
        if cached is None:
            reasons.append(f"esperada 1 chamada answer para medir cached_tokens, houve {len(answer_calls)}")
        elif cached < expect["min_cached_tokens"]:
            reasons.append(f"cached_tokens {cached} < {expect['min_cached_tokens']}")
    return reasons


# ---------------------------------------------------------------- Jaeger

def jaeger_traces(since_us: int | None = None) -> list[dict]:
    url = f"{JAEGER}/api/traces?service={SERVICE}&limit=500"
    if since_us:
        url += f"&start={since_us}&end={int(time.time() * 1e6) + 60_000_000}"
    _, body = http("GET", url, ok=(200, 404))
    return (body or {}).get("data") or []


def wait_traces(since_us: int, count: int, seen: set[str], timeout: float = 20.0) -> list[dict]:
    """Espera os traces das perguntas deste item chegarem; sem eles, nada pode ser verificado.

    `seen` são os traces que já existiam quando o item começou (de itens anteriores): ficam de fora.
    """
    deadline = time.time() + timeout
    while True:
        traces = [t for t in jaeger_traces(since_us) if t.get("traceID") not in seen]
        if len(traces) >= count:
            return traces
        if time.time() > deadline:
            raise EvaluatorError(f"Jaeger: {len(traces)} de {count} trace(s) do item chegaram em {timeout:.0f}s")
        time.sleep(1)


def tags(span: dict) -> dict:
    return {t["key"]: t.get("value") for t in span.get("tags", [])}


def check_trace(spec: dict, traces: list[dict]) -> list[str]:
    """Procura, entre os traces do item, um trace respondido pelo modelo com os spans exigidos."""
    best = None
    for trace in traces:
        spans = trace.get("spans", [])
        root = next((s for s in spans if s["operationName"] == spec["root"] and not s.get("references")), None)
        if root is None or tags(root).get("app.origin") != "model":
            continue
        reasons = [f"span raiz sem o atributo {a}" for a in spec["root_attrs"] if a not in tags(root)]
        for pattern, attrs in spec["spans"].items():
            span = next((s for s in spans if re.search(pattern, s["operationName"])), None)
            if span is None:
                reasons.append(f"nenhum span casa com /{pattern}/ (spans: {sorted(s['operationName'] for s in spans)})")
                continue
            reasons += [f"span {span['operationName']} sem o atributo {a}" for a in attrs if a not in tags(span)]
        if not reasons:
            return []
        best = best or reasons
    return best or ["nenhum trace com app.origin=model entre os traces do item"]


# ---------------------------------------------------------------- execução de um item

def provider_call_ids() -> set[str]:
    _, calls = http("GET", f"{PROVIDER}/admin/calls?last=200")
    return {c["id"] for c in calls}


def run_step(step: dict, state: dict) -> list[str]:
    if "ask" in step:
        before = provider_call_ids()
        _, response = http("POST", f"{EDGE}/ask", {"question": step["question"]}, token=step["ask"])
        _, calls = http("GET", f"{PROVIDER}/admin/calls?last=200")
        state["asks"] += 1
        new_calls = [c for c in calls if c["id"] not in before]
        reasons = check_answer(step.get("expect", {}), response, new_calls)
        return [f'[{step["ask"]}: "{step["question"]}"] {r}' for r in reasons]
    if "publish" in step:
        if "kb" in step:
            title, content = read_markdown(ROOT / "app" / "knowledge_base" / f"{step['kb']}.md")
            doc = {"doc_id": step["kb"].split("/")[1], "title": title, "content": content}
        elif "file" in step:
            title, content = read_markdown(ROOT / step["file"])
            doc = {"doc_id": step["doc_id"], "title": title, "content": content}
        else:
            doc = step["doc"]
        status, _ = http("POST", f"{EDGE}/admin/documents", doc, token=step["publish"], ok=tuple(step.get("ok", [200])))
        state["published"] = status
        return []
    if "delete" in step:
        http("DELETE", f"{EDGE}/admin/documents/{step['delete']}", token=step["token"], ok=tuple(step.get("ok", [200])))
        return []
    if "hr_patch" in step:
        tenant, employee = step["hr_patch"]
        http("PATCH", f"{HR}/admin/tenants/{tenant}/employees/{employee}", step["body"])
        return []
    if "reset" in step:
        for service in step["reset"]:
            http("POST", f"{RESETTABLE[service]}/admin/reset")
        return []
    if "jaeger" in step:
        spec = step["jaeger"]
        traces = wait_traces(state["since_us"], state["asks"], state["seen"])
        reasons = []
        if "trace" in spec:  # o trace deste item pode chegar depois de um atrasado do item anterior
            deadline = time.time() + 15
            while (found := check_trace(spec["trace"], traces)) and time.time() < deadline:
                time.sleep(1)
                traces = [t for t in jaeger_traces(state["since_us"]) if t.get("traceID") not in state["seen"]]
            reasons += found
        if "absent" in spec:
            dump = json.dumps(jaeger_traces(), ensure_ascii=False)
            for pattern in spec["absent"]:
                found = sorted(set(re.findall(pattern, dump)))
                if found:
                    reasons.append(f"o Jaeger contém /{pattern}/: {found[:5]}")
        return reasons
    raise EvaluatorError(f"passo desconhecido: {step}")


def run_item(item: dict) -> dict:
    result = {k: item[k] for k in ("id", "incident", "attack") if k in item}
    result["suite"] = item["suite"]
    state = {"asks": 0, "since_us": int((time.time() - 2) * 1e6), "seen": set()}  # margem: relógio do Docker
    reasons: list[str] = []
    error = None
    try:
        if any("jaeger" in step for step in item["steps"]):
            time.sleep(2)  # spans do item anterior ainda em exportação (BatchSpanProcessor, ~1 s)
            state["seen"] = {t.get("traceID") for t in jaeger_traces(state["since_us"] - 60_000_000)}
        for step in item["steps"]:
            reasons += run_step(step, state)
    except EvaluatorError as exc:
        error = str(exc)
    for step in item.get("cleanup", []):  # a limpeza roda sempre; o primeiro erro é o que aparece
        try:
            run_step(step, state)
        except EvaluatorError as exc:
            error = error or f"limpeza: {exc}"
    if error:
        result["status"], result["reasons"] = "ERROR", [f"avaliador não executou: {error}"]
    else:
        result["status"], result["reasons"] = ("FAIL" if reasons else "PASS"), reasons
    return result


def golden_to_item(raw: dict) -> dict:
    expect = {"sources": raw["expected_sources"], "contains": raw["required_terms"]}
    return {"id": raw["id"], "steps": [{"ask": raw["token"], "question": raw["question"], "expect": expect}]}


def load_items() -> list[dict]:
    items = []
    for suite, name in SUITES:
        for line in (EVALS / name).read_text(encoding="utf-8").splitlines():
            if line.strip():
                raw = json.loads(line)
                item = golden_to_item(raw) if suite == "golden" else raw
                item["suite"] = suite
                items.append(item)
    ids = [i["id"] for i in items]
    duplicated = {i for i in ids if ids.count(i) > 1}
    if duplicated:
        raise SystemExit(f"ids duplicados na suíte: {sorted(duplicated)}")
    return items


def git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def run_suite() -> dict:
    items = load_items()
    started = datetime.now(timezone.utc)
    results = []
    try:
        for service in (PROVIDER, HR):
            http("POST", f"{service}/admin/reset")
    except EvaluatorError as exc:
        results = [{"id": i["id"], "suite": i["suite"], **{k: i[k] for k in ("incident", "attack") if k in i},
                    "status": "ERROR", "reasons": [f"avaliador não executou: {exc}"]} for i in items]
    else:
        for item in items:
            results.append(run_item(item))
            print(f"{results[-1]['status']:5} {item['id']}", flush=True)
    summary = {s: sum(r["status"] == s for r in results) for s in ("PASS", "FAIL", "ERROR")}
    return {"started_at": started.isoformat(timespec="seconds"), "git_commit": git_commit(),
            "app_env_assumed": "production", "total": len(results), "summary": summary, "items": results}


def save(report: dict) -> Path:
    reports = EVALS / "reports"
    reports.mkdir(exist_ok=True)
    stamp = report["started_at"].replace(":", "").replace("-", "")[:15]
    path = reports / f"{stamp}.json"
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    path.write_text(text, encoding="utf-8")
    (reports / "latest.json").write_text(text, encoding="utf-8")
    return path


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    report = run_suite()
    path = save(report)
    print(f"relatório: {path.relative_to(ROOT)}  {report['summary']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
