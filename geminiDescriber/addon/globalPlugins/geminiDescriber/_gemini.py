# Descrição com Gemini — complemento para o NVDA.
# Funções independentes do NVDA: conversão de imagem, chamada à API do Gemini
# e preparação do texto para a janela navegável.
# Usa somente a biblioteca padrão do Python.

import base64
import html
import json
import re
import socket
import ssl
import struct
import urllib.error
import urllib.parse
import urllib.request
import zlib

API_BASE = "https://generativelanguage.googleapis.com/v1beta"

DEFAULT_MODEL = "gemini-3.1-flash-lite"

DEFAULT_PROMPT = (
	"Você descreve imagens para uma pessoa cega que usa leitor de tela. "
	"A imagem anexada é um recorte da tela do computador dela.\n"
	"\n"
	"Comece com uma frase curta que diga o que é a imagem. Depois, descreva em detalhes "
	"tudo o que for relevante: elementos, disposição, cores, pessoas, expressões, objetos, "
	"gráficos, ícones e o estado de controles, quando houver.\n"
	"\n"
	"Se houver texto visível, transcreva-o integral e literalmente, na ordem natural de leitura, "
	"sem resumir, traduzir nem corrigir, depois de uma linha contendo apenas: Texto na imagem:\n"
	"Se não houver texto, omita essa parte.\n"
	"\n"
	"Escreva em português do Brasil, em texto simples, sem markdown, sem asteriscos, "
	"sem cerquilhas e sem qualquer formatação. Não invente nada que não esteja visível; "
	"se algo estiver ilegível ou incerto, diga isso."
)


class GeminiError(Exception):
	"""Erro com mensagem já pronta, em português, para ser falada ao usuário."""


# ---------------------------------------------------------------------------
# Imagem
# ---------------------------------------------------------------------------


def bgraToRgb(bgra: bytes) -> bytes:
	"""Converte pixels BGRA (formato do Windows) em RGB."""
	count = len(bgra) // 4
	rgb = bytearray(count * 3)
	rgb[0::3] = bgra[2 : count * 4 : 4]
	rgb[1::3] = bgra[1 : count * 4 : 4]
	rgb[2::3] = bgra[0 : count * 4 : 4]
	return bytes(rgb)


def isBlank(rgb: bytes) -> bool:
	"""Indica se a imagem é inteiramente preta (por exemplo, captura bloqueada pela cortina de tela)."""
	return not rgb.strip(b"\x00")


def encodePng(width: int, height: int, rgb: bytes) -> bytes:
	"""Gera um PNG de 24 bits a partir de pixels RGB."""
	if width <= 0 or height <= 0 or len(rgb) != width * height * 3:
		raise ValueError("Dimensões de imagem inválidas")
	stride = width * 3
	view = memoryview(rgb)
	raw = b"".join(b"\x00" + view[y * stride : (y + 1) * stride].tobytes() for y in range(height))

	def chunk(kind: bytes, data: bytes) -> bytes:
		crc = zlib.crc32(kind + data) & 0xFFFFFFFF
		return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

	header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
	return (
		b"\x89PNG\r\n\x1a\n"
		+ chunk(b"IHDR", header)
		+ chunk(b"IDAT", zlib.compress(raw, 6))
		+ chunk(b"IEND", b"")
	)


# ---------------------------------------------------------------------------
# API do Gemini
# ---------------------------------------------------------------------------


def normalizeModel(model: str) -> str:
	model = (model or "").strip()
	if model.startswith("models/"):
		model = model[len("models/") :]
	return model or DEFAULT_MODEL


def buildRequest(apiKey: str, model: str, prompt: str, png: bytes, apiBase: str = API_BASE) -> urllib.request.Request:
	model = normalizeModel(model)
	url = f"{apiBase}/models/{urllib.parse.quote(model, safe='-._')}:generateContent"
	body = {
		"contents": [
			{
				"role": "user",
				"parts": [
					{"text": prompt},
					{
						"inline_data": {
							"mime_type": "image/png",
							"data": base64.b64encode(png).decode("ascii"),
						},
					},
				],
			},
		],
	}
	return urllib.request.Request(
		url,
		data=json.dumps(body).encode("utf-8"),
		headers={
			"Content-Type": "application/json; charset=utf-8",
			"x-goog-api-key": apiKey,
		},
		method="POST",
	)


def _apiErrorDetails(body: bytes) -> tuple[str, str]:
	"""Extrai status e mensagem do corpo de erro da API, se houver."""
	try:
		error = json.loads(body.decode("utf-8", "replace")).get("error", {})
		return str(error.get("status", "")), str(error.get("message", ""))
	except Exception:
		return "", ""


def errorForHttpStatus(code: int, body: bytes, model: str) -> GeminiError:
	status, message = _apiErrorDetails(body)
	detail = f" Detalhe do servidor: {message}" if message else ""
	lowered = message.lower()
	if code == 400 and ("api key" in lowered or "api_key" in lowered):
		return GeminiError("A chave da API do Gemini é inválida. Verifique-a nas configurações do complemento.")
	if code == 400 and status == "FAILED_PRECONDITION":
		return GeminiError(
			"O Gemini recusou a requisição: a API gratuita pode não estar disponível na sua região "
			"ou a conta exige faturamento ativo." + detail,
		)
	if code in (401, 403):
		return GeminiError(
			"A chave da API foi recusada: é inválida, foi revogada ou não tem permissão para usar a API do Gemini."
			+ detail,
		)
	if code == 404:
		return GeminiError(
			f"O modelo {normalizeModel(model)} não foi encontrado. Ele pode ter sido desativado pela Google. "
			"Corrija o nome do modelo nas configurações do complemento.",
		)
	if code == 413:
		return GeminiError("A imagem é grande demais para o Gemini.")
	if code == 429:
		return GeminiError(
			"Limite de uso da API atingido: cota esgotada ou excesso de pedidos por minuto. Tente mais tarde."
			+ detail,
		)
	if code >= 500:
		return GeminiError(f"O serviço do Gemini está indisponível no momento, erro {code}. Tente novamente.")
	return GeminiError(f"O Gemini recusou a requisição, erro {code}." + detail)


_BLOCK_REASONS = {
	"SAFETY": "filtros de segurança",
	"PROHIBITED_CONTENT": "conteúdo proibido",
	"BLOCKLIST": "termos bloqueados",
	"IMAGE_SAFETY": "filtros de segurança de imagem",
	"RECITATION": "possível reprodução de conteúdo protegido",
	"SPII": "dados pessoais sensíveis",
	"OTHER": "motivo não especificado",
}


def extractText(response: dict) -> str:
	"""Extrai o texto da resposta do Gemini ou lança GeminiError explicando a falha."""
	candidates = response.get("candidates") or []
	if not candidates:
		reason = (response.get("promptFeedback") or {}).get("blockReason")
		if reason:
			label = _BLOCK_REASONS.get(reason, reason)
			raise GeminiError(f"O Gemini se recusou a analisar a imagem. Motivo: {label}.")
		raise GeminiError("O Gemini não retornou nenhuma resposta.")
	candidate = candidates[0]
	parts = (candidate.get("content") or {}).get("parts") or []
	text = "".join(part.get("text", "") for part in parts if not part.get("thought")).strip()
	finish = candidate.get("finishReason", "")
	if not text:
		if finish and finish not in ("STOP", "FINISH_REASON_UNSPECIFIED"):
			label = _BLOCK_REASONS.get(finish, finish)
			raise GeminiError(f"O Gemini interrompeu a resposta sem texto. Motivo: {label}.")
		raise GeminiError("O Gemini não retornou texto.")
	if finish == "MAX_TOKENS":
		text += "\n\n(Resposta interrompida: o limite de tamanho da resposta foi atingido.)"
	return text


def describeImage(
	apiKey: str,
	model: str,
	prompt: str,
	png: bytes,
	timeout: float,
	apiBase: str = API_BASE,
	opener=urllib.request.urlopen,
) -> str:
	"""Envia a imagem ao Gemini e devolve a descrição. Lança GeminiError em caso de falha."""
	request = buildRequest(apiKey, model, prompt, png, apiBase)
	try:
		with opener(request, timeout=timeout) as response:
			payload = response.read()
	except urllib.error.HTTPError as e:
		try:
			body = e.read()
		except Exception:
			body = b""
		raise errorForHttpStatus(e.code, body, model) from None
	except (TimeoutError, socket.timeout):
		raise GeminiError("O Gemini demorou demais para responder. Tente novamente ou aumente o tempo limite.") from None
	except urllib.error.URLError as e:
		reason = e.reason
		if isinstance(reason, (TimeoutError, socket.timeout)):
			raise GeminiError(
				"O Gemini demorou demais para responder. Tente novamente ou aumente o tempo limite.",
			) from None
		if isinstance(reason, ssl.SSLError):
			raise GeminiError(
				"Falha na conexão segura com o Gemini. Verifique a data e a hora do Windows "
				"e se algum antivírus ou proxy está interceptando a conexão.",
			) from None
		raise GeminiError("Não foi possível conectar ao Gemini. Verifique sua conexão com a internet.") from None
	except ssl.SSLError:
		raise GeminiError(
			"Falha na conexão segura com o Gemini. Verifique a data e a hora do Windows "
			"e se algum antivírus ou proxy está interceptando a conexão.",
		) from None
	except (ConnectionError, OSError):
		raise GeminiError("A conexão com o Gemini foi interrompida. Tente novamente.") from None
	try:
		data = json.loads(payload.decode("utf-8"))
	except ValueError:
		data = None
	if not isinstance(data, dict):
		raise GeminiError("O Gemini enviou uma resposta em formato inesperado.")
	return extractText(data)


# ---------------------------------------------------------------------------
# Texto para a janela navegável
# ---------------------------------------------------------------------------

_HEADING_MD = re.compile(r"^#{1,6}\s+(.+)$")
_BULLET = re.compile(r"^[-*•+]\s+(.+)$")
_BOLD = re.compile(r"(\*\*|__)(.+?)\1")
_CODE = re.compile(r"`([^`]+)`")
_SECTION_TITLES = {"texto na imagem"}


def _cleanInline(line: str) -> str:
	line = _BOLD.sub(r"\2", line)
	return _CODE.sub(r"\1", line)


def textToHtml(text: str) -> str:
	"""Converte a resposta em HTML simples: parágrafos, títulos e listas, navegáveis pelo NVDA."""
	out: list[str] = []
	inList = False

	def closeList():
		nonlocal inList
		if inList:
			out.append("</ul>")
			inList = False

	for raw in text.splitlines():
		line = _cleanInline(raw).strip()
		if not line:
			closeList()
			continue
		match = _HEADING_MD.match(line)
		if match:
			closeList()
			out.append(f"<h2>{html.escape(match.group(1).strip())}</h2>")
			continue
		if line.rstrip(":").strip().lower() in _SECTION_TITLES:
			closeList()
			out.append(f"<h2>{html.escape(line.rstrip(':').strip())}</h2>")
			continue
		match = _BULLET.match(line)
		if match:
			if not inList:
				out.append("<ul>")
				inList = True
			out.append(f"<li>{html.escape(match.group(1))}</li>")
			continue
		closeList()
		out.append(f"<p>{html.escape(line)}</p>")
	closeList()
	return "\n".join(out)
