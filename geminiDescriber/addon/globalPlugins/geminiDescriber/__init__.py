# Descrição com Gemini — complemento para o NVDA.
# Captura a imagem do objeto de navegação, pede ao Gemini uma descrição detalhada
# e a apresenta numa janela navegável.

import ctypes
import threading

import api
import config
import globalPluginHandler
import globalVars
import ui
import wx
from gui import guiHelper, nvdaControls
from gui.settingsDialogs import NVDASettingsDialog, SettingsPanel
from logHandler import log
from scriptHandler import script

from . import _gemini

SECTION = "geminiDescriber"
CATEGORY = "Descrição com Gemini"
WINDOW_TITLE = "Descrição da imagem"

CONFSPEC = {
	"apiKey": "string(default='')",
	"model": f"string(default='{_gemini.DEFAULT_MODEL}')",
	# Vazio significa usar o prompt padrão, que pode ser atualizado em versões futuras.
	"prompt": "string(default='')",
	"timeout": "integer(default=60, min=10, max=300)",
}

# Limites de tamanho da imagem enviada, em pixels, no lado maior.
MAX_SIDE = 3072
MIN_SIDE = 256
MAX_UPSCALE = 4.0


class CaptureError(Exception):
	"""Falha de captura, com mensagem pronta para o usuário."""


def _getPrompt() -> str:
	prompt = config.conf[SECTION]["prompt"].strip()
	return prompt or _gemini.DEFAULT_PROMPT


def _virtualScreen() -> tuple[int, int, int, int] | None:
	user32 = ctypes.windll.user32
	# SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN
	left, top = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
	width, height = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
	if width <= 0 or height <= 0:
		return None
	return left, top, width, height


def _scaleFactor(width: int, height: int) -> float:
	longest = max(width, height)
	if longest > MAX_SIDE:
		return MAX_SIDE / longest
	if longest < MIN_SIDE:
		return min(MAX_UPSCALE, MIN_SIDE / longest)
	return 1.0


def _capturePixels(left: int, top: int, width: int, height: int, factor: float):
	"""Captura a região da tela. Devolve (largura, altura, buffer BGRA).

	Usa a captura do reconhecimento de conteúdo do NVDA quando disponível, que funciona
	com a cortina de tela ativa nas versões recentes. Caso contrário, usa a captura GDI.
	"""
	recogWidth = max(1, int(width * factor))
	recogHeight = max(1, int(height * factor))
	try:
		from contentRecog import RecogImageInfo
		from contentRecog import recogUi

		captureImage = recogUi._captureImage
	except (ImportError, AttributeError):
		captureImage = None
	if captureImage is not None:
		info = RecogImageInfo(left, top, width, height, factor)
		info.recogWidth = recogWidth
		info.recogHeight = recogHeight
		try:
			buffer = captureImage(info)
		except RuntimeError:
			raise CaptureError(
				"Não foi possível capturar a tela com a cortina de tela ativa. "
				"Desative a cortina de tela e tente novamente.",
			) from None
	else:
		import screenBitmap

		buffer = screenBitmap.ScreenBitmap(recogWidth, recogHeight).captureImage(left, top, width, height)
	data = ctypes.string_at(ctypes.addressof(buffer), ctypes.sizeof(buffer))
	return recogWidth, recogHeight, data


def captureNavigatorObject() -> bytes:
	"""Captura a imagem do objeto de navegação e devolve um PNG."""
	obj = api.getNavigatorObject()
	try:
		left, top, width, height = obj.location
	except Exception:
		raise CaptureError("O objeto não está visível na tela.") from None
	screen = _virtualScreen()
	if screen:
		sLeft, sTop, sWidth, sHeight = screen
		right = min(left + width, sLeft + sWidth)
		bottom = min(top + height, sTop + sHeight)
		left = max(left, sLeft)
		top = max(top, sTop)
		width = right - left
		height = bottom - top
	if width <= 0 or height <= 0:
		raise CaptureError("O objeto não está visível na tela.")
	factor = _scaleFactor(width, height)
	imgWidth, imgHeight, bgra = _capturePixels(left, top, width, height, factor)
	rgb = _gemini.bgraToRgb(bgra)
	if _gemini.isBlank(rgb):
		raise CaptureError(
			"A imagem capturada está totalmente preta. Se a cortina de tela estiver ativa, "
			"desative-a e tente novamente.",
		)
	return _gemini.encodePng(imgWidth, imgHeight, rgb)


class GeminiSettingsPanel(SettingsPanel):
	title = CATEGORY

	def makeSettings(self, settingsSizer):
		conf = config.conf[SECTION]
		helper = guiHelper.BoxSizerHelper(self, sizer=settingsSizer)
		self.apiKeyEdit = helper.addLabeledControl("&Chave da API do Gemini:", wx.TextCtrl, size=(450, -1))
		self.apiKeyEdit.SetValue(conf["apiKey"])
		self.modelEdit = helper.addLabeledControl("&Modelo:", wx.TextCtrl, size=(450, -1))
		self.modelEdit.SetValue(conf["model"])
		self.promptEdit = helper.addLabeledControl(
			"&Prompt enviado com a imagem:",
			wx.TextCtrl,
			style=wx.TE_MULTILINE,
			size=(450, 220),
		)
		self.promptEdit.SetValue(_getPrompt())
		self.restoreButton = helper.addItem(wx.Button(self, label="&Restaurar o prompt padrão"))
		self.restoreButton.Bind(wx.EVT_BUTTON, self._onRestorePrompt)
		self.timeoutSpin = helper.addLabeledControl(
			"&Tempo limite de espera, em segundos:",
			nvdaControls.SelectOnFocusSpinCtrl,
			min=10,
			max=300,
			initial=conf["timeout"],
		)

	def _onRestorePrompt(self, evt):
		self.promptEdit.SetValue(_gemini.DEFAULT_PROMPT)
		self.promptEdit.SetFocus()
		ui.message("Prompt padrão restaurado.")

	def onSave(self):
		conf = config.conf[SECTION]
		conf["apiKey"] = self.apiKeyEdit.GetValue().strip()
		conf["model"] = _gemini.normalizeModel(self.modelEdit.GetValue())
		prompt = self.promptEdit.GetValue().replace("\r\n", "\n").strip()
		# Guarda vazio quando é igual ao padrão, para acompanhar melhorias futuras do prompt padrão.
		conf["prompt"] = "" if prompt == _gemini.DEFAULT_PROMPT.strip() else prompt
		conf["timeout"] = self.timeoutSpin.GetValue()


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	def __init__(self):
		super().__init__()
		config.conf.spec[SECTION] = CONFSPEC
		NVDASettingsDialog.categoryClasses.append(GeminiSettingsPanel)
		self._busy = False
		self._terminated = False

	def terminate(self):
		self._terminated = True
		try:
			NVDASettingsDialog.categoryClasses.remove(GeminiSettingsPanel)
		except ValueError:
			pass
		super().terminate()

	@script(
		description="Descreve com o Gemini a imagem do objeto de navegação e mostra o resultado numa janela navegável",
		category=CATEGORY,
		gesture="kb:NVDA+shift+g",
	)
	def script_describeNavigatorObject(self, gesture):
		if self._busy:
			ui.message("Aguarde: uma descrição já está em andamento.")
			return
		conf = config.conf[SECTION]
		apiKey = conf["apiKey"].strip()
		if not apiKey:
			ui.message(
				"Chave da API do Gemini não configurada. Defina-a nas configurações do NVDA, "
				f"categoria {CATEGORY}.",
			)
			return
		try:
			png = captureNavigatorObject()
		except CaptureError as e:
			ui.message(str(e))
			return
		except Exception:
			log.exception("Descrição com Gemini: falha ao capturar a imagem")
			ui.message("Não foi possível capturar a imagem do objeto.")
			return
		self._busy = True
		threading.Thread(
			target=self._requestDescription,
			args=(apiKey, conf["model"], _getPrompt(), png, conf["timeout"]),
			name="geminiDescriber",
			daemon=True,
		).start()

	def _requestDescription(self, apiKey, model, prompt, png, timeout):
		try:
			text = _gemini.describeImage(apiKey, model, prompt, png, timeout)
		except _gemini.GeminiError as e:
			wx.CallAfter(self._onFailure, str(e))
		except Exception:
			log.exception("Descrição com Gemini: erro inesperado na requisição")
			wx.CallAfter(self._onFailure, "Erro inesperado ao consultar o Gemini. Detalhes no log do NVDA.")
		else:
			wx.CallAfter(self._onSuccess, text)

	def _onFailure(self, message):
		self._busy = False
		if not self._terminated:
			ui.message(message)

	def _onSuccess(self, text):
		self._busy = False
		if self._terminated:
			return
		content = _gemini.textToHtml(text)
		try:
			ui.browseableMessage(content, WINDOW_TITLE, isHtml=True, closeButton=True, copyButton=True)
		except TypeError:
			# Versões do NVDA anteriores a 2025.1 não têm os botões de fechar e copiar.
			ui.browseableMessage(content, WINDOW_TITLE, True)


if globalVars.appArgs.secure:
	# Em telas seguras (logon, UAC) o complemento fica desativado.
	GlobalPlugin = globalPluginHandler.GlobalPlugin  # noqa: F811
