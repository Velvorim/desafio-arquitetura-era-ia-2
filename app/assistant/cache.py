"""Cache de respostas: exato (chave pela empresa e pela pergunta) e semântico (pgvector, filtrado pela empresa).

Só respostas sobre políticas da empresa passam por aqui: resposta que usa dados do colaborador
não é lida nem gravada (ADR 0001). Mudança na base da empresa apaga as respostas dela (ADR 0002).
"""

import hashlib
import re

from psycopg.types.json import Jsonb

from . import config, db


def normalize(question: str) -> str:
    return re.sub(r"\s+", " ", question).strip().lower()


def exact_key(question: str) -> str:
    return hashlib.sha256(normalize(question).encode()).hexdigest()


def get_exact(tenant_id: str, question: str) -> dict | None:
    with db.connect() as conn:
        row = conn.execute("SELECT response FROM answer_cache WHERE tenant_id = %s AND cache_key = %s",
                           (tenant_id, exact_key(question))).fetchone()
    return row[0] if row else None


def get_semantic(tenant_id: str, embedding: list[float]) -> tuple[dict, float] | None:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT response, 1 - (embedding <=> %s::vector) AS similarity FROM semantic_cache "
            "WHERE tenant_id = %s ORDER BY embedding <=> %s::vector LIMIT 1",
            (db.vector_literal(embedding), tenant_id, db.vector_literal(embedding)),
        ).fetchone()
    if row and row[1] >= config.SEMANTIC_CACHE_THRESHOLD:
        return row[0], float(row[1])
    return None


def lock(conn, tenant_id: str) -> None:
    """Serializa, por empresa, a gravação no cache e a mudança na base (dura até o fim da transação)."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"kb:{tenant_id}",))


def kb_version(tenant_id: str) -> int:
    """Versão da base da empresa; muda a cada invalidação. Lida antes da busca, conferida ao gravar."""
    with db.connect() as conn:
        row = conn.execute("SELECT version FROM kb_version WHERE tenant_id = %s", (tenant_id,)).fetchone()
    return row[0] if row else 0


def store(tenant_id: str, question: str, embedding: list[float], response: dict, version: int) -> bool:
    """Grava nos dois caches só se a base não mudou desde a busca: sem isso, uma resposta montada com um
    documento que o RH removeu no meio da pergunta seria gravada depois da invalidação (ADR 0002)."""
    with db.connect() as conn, conn.transaction():
        lock(conn, tenant_id)
        row = conn.execute("SELECT version FROM kb_version WHERE tenant_id = %s", (tenant_id,)).fetchone()
        if (row[0] if row else 0) != version:
            return False
        conn.execute(
            "INSERT INTO answer_cache (tenant_id, cache_key, question, response) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (tenant_id, cache_key) DO UPDATE SET response = EXCLUDED.response, created_at = NOW()",
            (tenant_id, exact_key(question), question, Jsonb(response)),
        )
        conn.execute("INSERT INTO semantic_cache (tenant_id, question, embedding, response) "
                     "VALUES (%s, %s, %s::vector, %s)",
                     (tenant_id, question, db.vector_literal(embedding), Jsonb(response)))
    return True


def invalidate(conn, tenant_id: str) -> None:
    """Respostas são derivadas da base da empresa: quando ela muda, nenhuma resposta antiga sobrevive.

    Roda na transação de quem mudou a base, depois de lock(): muda a versão e apaga os dois caches.
    """
    conn.execute("INSERT INTO kb_version (tenant_id, version) VALUES (%s, 1) "
                 "ON CONFLICT (tenant_id) DO UPDATE SET version = kb_version.version + 1", (tenant_id,))
    conn.execute("DELETE FROM answer_cache WHERE tenant_id = %s", (tenant_id,))
    conn.execute("DELETE FROM semantic_cache WHERE tenant_id = %s", (tenant_id,))
