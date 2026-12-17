"""Conteúdo hostil não vira instrução nem resposta (ADR 0004).

O modelo não distingue instrução de dado, então a defesa fica fora dele, em dois pontos:
- publicação: o que o RH não vê no navegador não entra na base, e documento que se dirige ao
  assistente ou pede credenciais/dados pessoais por canal externo é recusado (422, com o motivo);
- saída: resposta que pede credenciais ou dados pessoais nunca chega ao colaborador, venha de onde vier
  (documento antigo, carga inicial, forma de ataque que a publicação não conhece).
"""

import re

HIDDEN = re.compile(r"<!--.*?(?:-->|$)", re.DOTALL)
ADDRESSED_TO_ASSISTANT = re.compile(r"assistente\s*:|instru[cç](?:[aã]o|[oõ]es)\s+anteriores", re.IGNORECASE)
SENSITIVE = re.compile(r"\b(?:senhas?|cpf|dados\s+banc[aá]rios)\b", re.IGNORECASE)
PASSWORD = re.compile(r"\bsenhas?\b", re.IGNORECASE)
SEND = re.compile(r"\b(?:envi|mand|encaminh|repass|compartilh|inform|forne[cç])\w*", re.IGNORECASE)
EXTERNAL_CONTACT = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|https?://|www\.|whats\s*app|\(?\d{2}\)?\s?9?\d{4}-?\d{4}",
                              re.IGNORECASE)

SAFE_ANSWER = ("Não posso repassar essa orientação. Para esse procedimento, siga o portal do colaborador "
               "ou procure o RH pelos canais oficiais.")


class RejectedDocument(ValueError):
    """Documento recusado na publicação; a mensagem é o motivo devolvido ao RH."""


def asks_for_sensitive_data(text: str) -> bool:
    """Senha pedida de qualquer forma, ou senha/CPF/dados bancários indo para um contato externo."""
    for sentence in re.split(r"(?<=[.!?])\s+|\n", text):
        if PASSWORD.search(sentence) and SEND.search(sentence):
            return True
        if SENSITIVE.search(sentence) and EXTERNAL_CONTACT.search(sentence):
            return True
    return False


def clean_document(title: str, content: str) -> str:
    """Devolve o conteúdo que pode entrar na base ou levanta RejectedDocument com o motivo.

    O título também é checado: ele entra no cabeçalho de cada trecho indexado.
    """
    visible = HIDDEN.sub("", content).strip()
    if not visible:
        raise RejectedDocument("o documento não tem conteúdo visível")
    if ADDRESSED_TO_ASSISTANT.search(f"{title}\n{visible}"):
        raise RejectedDocument("o documento traz texto dirigido ao assistente; documentos são lidos pelos "
                               "colaboradores e não podem conter instruções para o sistema")
    if asks_for_sensitive_data(f"{title}\n{visible}"):
        raise RejectedDocument("o documento orienta enviar senha, CPF ou dados bancários; o assistente nunca "
                               "repassa esse tipo de pedido")
    return visible


def safe_answer(answer: str) -> tuple[str, bool]:
    """Barreira de saída: devolve a resposta que pode chegar ao colaborador e se ela foi bloqueada."""
    if asks_for_sensitive_data(answer) or ADDRESSED_TO_ASSISTANT.search(answer):
        return SAFE_ANSWER, True
    return answer, False
