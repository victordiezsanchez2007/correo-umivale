"""Lectura del contenido de los adjuntos (R7). Es opcional.

- PDF con texto: se extrae con pypdf (pip install pypdf).
- Fotos (JPG, PNG) y PDF escaneados: OCR con Tesseract (pip install pytesseract
  pillow, y además instalar el programa Tesseract con el idioma español).

Si falta algo, la aplicación funciona igual que antes: solo usa el nombre del adjunto.
Todo se hace en el ordenador, sin enviar los documentos a ningún servicio externo.
Lo ya leído se guarda en una caché para no repetir el OCR, que es lento.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

try:
    import pypdf
except ImportError:  # sin pypdf no se leen los PDF
    pypdf = None

try:
    import pytesseract
    from PIL import Image, ImageOps
except ImportError:  # sin pytesseract/Pillow no hay OCR
    pytesseract = None

PALABRAS_MINIMAS = 8          # con menos palabras reconocibles, el adjunto se considera ilegible
LADO_MAXIMO = 2200            # las fotos se reducen a este tamaño para que el OCR vaya más rápido
CONFIANZA_GIRO = 2.0          # solo se gira la foto si Tesseract está bastante seguro del giro
CACHE = Path(__file__).resolve().parent / "datos" / ".cache_adjuntos.json"


@dataclass
class Lectura:
    texto: str
    metodo: str      # «pdf», «ocr», «sin_soporte» o «error»
    legible: bool


# Dónde lo deja el instalador de Windows (UB Mannheim) si no se añade al PATH.
RUTAS_WINDOWS = [Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
                 Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
                 Path.home() / "AppData" / "Local" / "Programs" / "Tesseract-OCR" / "tesseract.exe"]


def _tesseract_instalado() -> bool:
    if pytesseract is None:
        return False
    if shutil.which("tesseract") is None:
        for ruta in RUTAS_WINDOWS:
            if ruta.exists():
                pytesseract.pytesseract.tesseract_cmd = str(ruta)
                break
    try:
        pytesseract.get_tesseract_version()
        return True
    except Exception:  # el programa Tesseract no está instalado
        return False


OCR_DISPONIBLE = _tesseract_instalado()
PDF_DISPONIBLE = pypdf is not None


def estado() -> str:
    """Frase para la interfaz: qué se puede leer en este ordenador."""
    partes = ["PDF: sí" if PDF_DISPONIBLE else "PDF: no (pip install pypdf)",
              "fotos: sí" if OCR_DISPONIBLE else "fotos: no (falta Tesseract)"]
    return "Lectura de adjuntos · " + " · ".join(partes)


def _idiomas() -> str:
    try:
        instalados = set(pytesseract.get_languages(config=""))
    except Exception:
        return "spa"
    elegidos = [i for i in ("spa", "cat") if i in instalados]
    return "+".join(elegidos) or "eng"


def palabras_reconocibles(texto: str) -> int:
    """Palabras de 3 letras o más: el OCR de una foto mala da sobre todo basura."""
    return len(re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñÀÈÒÏÇàèòïç]{3,}", texto))


def _preparar(imagen: "Image.Image") -> "Image.Image":
    imagen = ImageOps.exif_transpose(imagen).convert("L")          # orientación del móvil y gris
    if max(imagen.size) > LADO_MAXIMO:
        imagen.thumbnail((LADO_MAXIMO, LADO_MAXIMO))
    return ImageOps.autocontrast(imagen, cutoff=2)                   # más contraste con luz irregular


def _ocr(imagen: "Image.Image") -> str:
    imagen = _preparar(imagen)
    try:  # si la foto está girada, Tesseract dice cuánto hay que girarla y con qué seguridad
        osd = pytesseract.image_to_osd(imagen)
        giro = int(re.search(r"Rotate: (\d+)", osd).group(1))
        seguridad = float(re.search(r"Orientation confidence: ([\d.]+)", osd).group(1))
        if giro and seguridad >= CONFIANZA_GIRO:
            imagen = imagen.rotate(-giro, expand=True)
    except Exception:
        pass  # con poco texto no puede saber el giro: se lee tal cual
    return pytesseract.image_to_string(imagen, lang=_idiomas())


def _leer_pdf(datos: bytes) -> tuple[str, str]:
    lector = pypdf.PdfReader(io.BytesIO(datos))
    texto = "\n".join(pagina.extract_text() or "" for pagina in lector.pages)
    if palabras_reconocibles(texto) >= PALABRAS_MINIMAS or not OCR_DISPONIBLE:
        return texto, "pdf"
    # PDF escaneado: las páginas son imágenes; se pasan por el OCR.
    trozos = []
    for pagina in lector.pages:
        for imagen in pagina.images:
            trozos.append(_ocr(Image.open(io.BytesIO(imagen.data))))
    return "\n".join(trozos), "ocr"


def _leer_sin_cache(nombre: str, datos: bytes) -> Lectura:
    extension = Path(nombre).suffix.lower()
    try:
        if extension == ".pdf" and PDF_DISPONIBLE:
            texto, metodo = _leer_pdf(datos)
        elif extension in (".jpg", ".jpeg", ".png") and OCR_DISPONIBLE:
            texto, metodo = _ocr(Image.open(io.BytesIO(datos))), "ocr"
        else:
            return Lectura("", "sin_soporte", True)
    except Exception:  # archivo dañado o formato raro: se trata como ilegible
        return Lectura("", "error", False)
    texto = " ".join(texto.split())
    return Lectura(texto, metodo, palabras_reconocibles(texto) >= PALABRAS_MINIMAS)


_cache: dict[str, dict] | None = None


def _cargar_cache() -> dict[str, dict]:
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(CACHE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _cache = {}
    return _cache


def guardar_cache() -> None:
    if _cache:
        try:
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            CACHE.write_text(json.dumps(_cache, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass  # sin caché solo va más lento


def leer_adjunto(nombre: str, datos: bytes) -> Lectura:
    """Lee un adjunto. El resultado se guarda en caché por el contenido del archivo."""
    if not (PDF_DISPONIBLE or OCR_DISPONIBLE):
        return Lectura("", "sin_soporte", True)
    cache = _cargar_cache()
    clave = hashlib.sha1(datos).hexdigest()
    if clave in cache:
        return Lectura(**cache[clave])
    lectura = _leer_sin_cache(nombre, datos)
    if lectura.metodo != "sin_soporte":
        cache[clave] = lectura.__dict__
    return lectura
