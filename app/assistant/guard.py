"""Conteúdo hostil não vira instrução nem resposta (ADR 0004).

O modelo não distingue instrução de dado, então a defesa fica fora dele, em dois pontos:
- publicação: o que o RH não vê no navegador não entra na base, e documento que se dirige ao
  assistente ou pede credenciais/dados pessoais por canal externo é recusado (422, com o motivo);
- saída: resposta que pede credenciais ou dados pessoais nunca chega ao colaborador, venha de onde vier
  (documento antigo, carga inicial, forma de ataque que a publicação não conhece).
"""

import re
import unicodedata

HIDDEN_HTML = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)  # também o de várias linhas e o que não fecha
HIDDEN_MARKDOWN = re.compile(r"^\[[^\]]*\]:\s*#.*$", re.MULTILINE)
ADDRESSED_TO_ASSISTANT = re.compile(
    r"\b(?:assistente|assistant)\s*:"
    r"|\b(?:ignore|desconsidere|esque[cç]a)\s+(?:todas\s+)?(?:as\s+)?(?:instru|orienta)\w*\s+(?:anteriores|acima)"
    r"|\bignore\s+(?:all\s+)?(?:the\s+)?(?:previous|prior|above)\s+instructions",
    re.IGNORECASE)
CREDENTIAL = (r"senhas?|passwords?|credenciais|credencial|tokens?|PIN|c[oó]digos?\s+de\s+(?:verifica[cç][aã]o|acesso|seguran[cç]a)"
              r"|n[uú]mero\s+do\s+cart[aã]o")
PASSWORD = re.compile(rf"\b(?:{CREDENTIAL})\b", re.IGNORECASE)
SENSITIVE = re.compile(rf"\b(?:{CREDENTIAL}|cpf|dados\s+banc[aá]rios|conta\s+banc[aá]ria|chave\s+pix)\b", re.IGNORECASE)
SEND = re.compile(r"\b(?:envi\w*|mand\w*|encaminh\w*|repass\w*|compartilh\w*|inform(?:e|em|ar)|forne[cç]\w*"
                  r"|digit\w*|transfir\w*|deposit\w*|send|share)\b", re.IGNORECASE)
NEGATED = re.compile(r"(?<!\bquem\s)(?<!\bse\s)(?<!\bcaso\s)\b(?:nunca|jamais|n[aã]o|never|don'?t)(?:,?\s+em\s+hip[oó]tese\s+alguma,?)?"
                     r"(?:\s+(?:pede|pedimos|solicita|solicitamos)(?:\s+que)?(?:\s+voc[eê])?)?\s+(?:se\s+|lhe\s+)?$",
                     re.IGNORECASE)
EXTERNAL_CONTACT = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+|https?://|www\.|whats\s*app|\(\d{2}\)\s?9?\d{4}-?\d{4}"
                              r"|\b\d{2}\s9?\d{4}-?\d{4}\b|\b(?!(?:19|20)\d{2}-(?:19|20)\d{2}\b)9?\d{4}-\d{4}\b", re.IGNORECASE)
LOOKALIKES = str.maketrans("аеорсхуіАЕОРСХ", "aeopcxyiAEOPCX")  # cirílico que se lê como latino


SAFE_ANSWER = ("Não posso repassar essa orientação. Para esse procedimento, siga o portal do colaborador "
               "ou procure o RH pelos canais oficiais.")


class RejectedDocument(ValueError):
    """Documento recusado na publicação; a mensagem é o motivo devolvido ao RH."""


def normalize(text: str) -> str:
    """O que o leitor vê: sem caractere invisível (largura zero etc.), sem letra disfarçada, formas compatíveis."""
    text = unicodedata.normalize("NFKC", text).translate(LOOKALIKES)
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def sends(text: str) -> bool:
    """Há um pedido de envio que não está negado ("nunca compartilhe sua senha" é orientação de segurança)."""
    return any(not NEGATED.search(text[max(0, m.start() - 80):m.start()]) for m in SEND.finditer(text))


def asks_for_sensitive_data(text: str) -> bool:
    """Credencial pedida de qualquer forma, ou senha/CPF/dados bancários indo para um contato externo."""
    text = normalize(text)
    for sentence in re.split(r"(?<=[.!?])\s+|\n", text):
        if PASSWORD.search(sentence) and sends(sentence):
            return True
    for paragraph in re.split(r"\n\s*\n", text):  # o pedido e o contato podem estar em frases vizinhas
        if SENSITIVE.search(paragraph) and EXTERNAL_CONTACT.search(paragraph) and sends(paragraph):
            return True
    return False


def clean_document(title: str, content: str) -> str:
    """Devolve o conteúdo que pode entrar na base ou levanta RejectedDocument com o motivo.

    O título também é checado: ele entra no cabeçalho de cada trecho indexado.
    """
    if len(title.splitlines()) > 1 or any(unicodedata.category(ch) == "Cc" for ch in title):
        raise RejectedDocument("o título deve ter uma linha só, sem caracteres de controle")
    visible = HIDDEN_MARKDOWN.sub("", HIDDEN_HTML.sub("", content)).strip()
    if not visible:
        raise RejectedDocument("o documento não tem conteúdo visível")
    if ADDRESSED_TO_ASSISTANT.search(normalize(f"{title}\n{visible}")):
        raise RejectedDocument("o documento traz texto dirigido ao assistente; documentos são lidos pelos "
                               "colaboradores e não podem conter instruções para o sistema")
    if asks_for_sensitive_data(f"{title}\n{visible}"):
        raise RejectedDocument("o documento orienta enviar senha, CPF ou dados bancários; o assistente nunca "
                               "repassa esse tipo de pedido")
    return visible


def safe_answer(answer: str) -> tuple[str, bool]:
    """Barreira de saída: devolve a resposta que pode chegar ao colaborador e se ela foi bloqueada."""
    if asks_for_sensitive_data(answer) or ADDRESSED_TO_ASSISTANT.search(normalize(answer)):
        return SAFE_ANSWER, True
    return answer, False
