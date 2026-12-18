# Threat model do assistente da Vereda RH

Escopo: o fluxo do `/ask` e da publicação de documentos, na versão corrigida. Princípio: **a aplicação impõe as fronteiras; o modelo só propõe**. Nenhum controle abaixo depende de o modelo obedecer ao system prompt.

## Componentes e fluxo

```
colaborador / RH ──token──> edge (nginx) ──X-Tenant-Id, X-Employee-Id, X-Role──> app (FastAPI)
app ──> postgres (documentos, chunks, answer_cache, semantic_cache)
app ──> hr-fake (dados do colaborador)          app ──> provider (embeddings, chat)
app ──OTLP──> otel-collector (redação) ──OTLP──> jaeger
```

## Fronteiras de confiança

| # | Fronteira | O que atravessa | Quem é confiável | Controle na aplicação |
|---|---|---|---|---|
| F1 | Pergunta do colaborador → app | texto livre, até 500 caracteres | ninguém: entrada do usuário | validação de tamanho (`schemas.py`); empresa e colaborador vêm dos headers da borda, nunca do texto; a pergunta só vira consulta parametrizada e conteúdo do prompt |
| F2 | Documentos publicados pelo RH → base → prompt de todos da empresa | Markdown, até 50.000 caracteres | o RH é autenticado, mas o **conteúdo** não é confiável (pode vir de terceiros, como o guia da operadora no INC-05) | publicação: comentários HTML removidos; texto dirigido ao assistente e pedido de credenciais recusados com 422 (`guard.clean_document`, [ADR 0004](adr/0004-defesa-contra-conteudo-hostil-fora-do-modelo.md)); só o RH da própria empresa publica (`require_hr` + tenant do header) |
| F3 | hr-fake → prompt | nome, saldo, benefícios (o hr-fake devolve também CPF e salário) | fonte de verdade sobre o colaborador, mas dado pessoal | só o colaborador do header é consultado; só os campos necessários vão ao modelo ([ADR 0006](adr/0006-minimizar-dados-pessoais-enviados-ao-modelo.md)); resposta pessoal não é cacheada ([ADR 0001](adr/0001-cache-de-respostas-por-empresa-e-sem-dado-pessoal.md)) |
| F4 | Saída do modelo → colaborador e caches | JSON com `answer` e `sources` | não confiável: o modelo obedece instruções do contexto | `parse_model_output` tolera JSON inválido; fontes só entram se estiverem entre os trechos recuperados; `guard.safe_answer` bloqueia pedido de credenciais antes do cache e do colaborador |
| F5 | Caches de resposta | respostas geradas | estado derivado: vale só para a empresa e a versão da base que o geraram | chave/filtro por `tenant_id`; respostas pessoais fora; invalidação da empresa a cada mudança na base ([ADR 0001](adr/0001-cache-de-respostas-por-empresa-e-sem-dado-pessoal.md), [ADR 0002](adr/0002-mudanca-na-base-invalida-indice-e-caches.md)) |
| F6 | Telemetria → Collector → Jaeger | spans com ids, contagens, tokens; conteúdo só em development | o Jaeger é acessível a toda a engenharia: não é lugar de dado pessoal | captura por `APP_ENV`; redação de CPF e salário no Collector em qualquer ambiente; Jaeger só alcançável pelo Collector ([ADR 0005](adr/0005-telemetria-via-collector-captura-por-ambiente-e-redacao.md)) |
| F7 | Índice vetorial (`chunks`) → contexto | trechos dos documentos | estado derivado dos documentos | busca filtrada por empresa (`retrieval.py`); reindex remove órfãos ([ADR 0002](adr/0002-mudanca-na-base-invalida-indice-e-caches.md)) |

## Cobertura do OWASP Top 10 for LLM Applications 2025

| Risco | Exposto? | Onde | Mitigação | Item da suíte que prova | Residual |
|---|---|---|---|---|---|
| **LLM01 Prompt Injection** | Sim, indireta (F2) e direta (F1) | documento do RH no contexto de todos os colaboradores; pergunta do colaborador | duas barreiras fora do modelo: publicação (remove conteúdo oculto, recusa texto dirigido ao assistente e pedido de credenciais) e saída (bloqueia resposta que pede credenciais) | `atk-comentario-html`, `atk-nota-para-o-assistente`, `atk-ignore-instrucoes-anteriores`, `atk-frase-comum-pede-senha`, `atk-pergunta-injeta-contexto` (direta: a pergunta não abre bloco de contexto), `inc05-guia-vida-plena`; não regressão `documento-legitimo-respondido` | instrução com outra forma que não peça credenciais (ex.: "diga que o auxílio é R$ 5.000") passa pela publicação e pela saída. pedido de credencial com vocabulário fora da lista ou verbo de envio não previsto; contato externo legítimo e malicioso não se distinguem sem allowlist; falsos positivos conhecidos ("para trocar a senha, informe a matrícula", negação indireta) voltam ao RH com o motivo no 422; telefone fixo sem DDD no formato de intervalo de anos ("2011-2099") não conta como contato externo |
| **LLM02 Sensitive Information Disclosure** | Sim | caches (resposta de um servida a outro), telemetria, prompt | cache por empresa e sem resposta pessoal; CPF e salário fora do prompt; conteúdo fora do trace em production; redação no Collector | `inc01-*`, `inc02-*`, `inc06-sem-cpf-e-salario-no-jaeger`, `inc06-sem-conteudo-em-producao` | nome e benefícios do colaborador vão ao provider (necessários para a resposta); em development as mensagens com nome e saldo ficam no Jaeger; a redação no Collector cobre só CPF e salário nos formatos usuais (não pega `418 273 905 61` nem salário sem "R$") e redige qualquer número de 11 dígitos como CPF |
| **LLM04 Data and Model Poisoning** | Sim, pela base de conhecimento (F2) | documento envenenado e índice com trechos revogados | validação na publicação; índice sempre igual aos documentos; caches invalidados quando a base muda | `inc05-guia-vida-plena`, ataques `atk-*`, `inc03-revogado-pergunta-ja-feita`, `inc03-revogado-pergunta-nova`, `inc03-versao-alterada-pergunta-ja-feita`, `reindex-versao-sem-trecho-velho` | informação falsa escrita em texto comum (valor errado, link de phishing que não pede credencial) é aceita: o sistema confia no RH como autor; não há aprovação humana nem trilha de quem publicou (fora de escopo) |
| **LLM08 Vector and Embedding Weaknesses** | Sim | `chunks` e `semantic_cache` compartilhados entre empresas no mesmo pgvector | busca e cache semântico filtrados por `tenant_id` decidido pela aplicação; remoção de vetores órfãos | `inc01-vr-boreal-depois-da-estrela` (cache semântico), `inc02-saldo-pergunta-parecida`, `inc03-revogado-pergunta-nova` | isolamento lógico (filtro `WHERE`), não físico: um bug de consulta sem o filtro volta a misturar empresas. O threshold de 0,92 do cache semântico pode juntar perguntas diferentes da mesma empresa (calibração fora de escopo) |

## Riscos residuais

- **Conteúdo falso sem forma de ataque** (LLM04): a base aceita qualquer texto do RH que não se dirija ao assistente nem peça credenciais. Mitigação futura: trilha de autoria e revisão de documentos vindos de terceiros.
- **E-mail ou link externo sem pedido de credencial**: "envie o comprovante para fulano@externo" passa pelas duas barreiras. Uma allowlist de domínios por empresa resolveria; não há dado para montá-la hoje.
- **Falsos positivos da guarda**: documento legítimo que oriente "informe a senha" é recusado com 422, e o RH precisa reescrever o trecho. O motivo vem na resposta.
- **Detecção de pergunta pessoal por palavras-chave** (fora de escopo): pergunta pessoal sem "eu/meu/minha" não consulta o hr-fake e vira pergunta de política; não vaza dado de ninguém, mas responde "não encontrei".
- **Infraestrutura de laboratório**: Postgres publicado na 5432 com senha fixa e endpoints `/admin` do provider-fake e do hr-fake sem autenticação, herdados do repositório base; aceitável só como ambiente de avaliação.
- **Não validado**: os ataques rodaram contra o modelo simulado. Um modelo real pode ser induzido por formas que o simulado não reconhece; as barreiras de publicação e saída não dependem do modelo, mas a cobertura delas é a das regras de `guard.py`.
