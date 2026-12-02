"""Lectura de los correos de ejemplo y del listado de delegaciones.

Acepta los formatos que anunció UMivale para la muestra de datos: CSV o JSON con
las mismas columnas, o correos .eml (un archivo o una carpeta con varios).
"""
from __future__ import annotations

import csv
import json
import re
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path

from modelo import (
    Categoria,
    Correo,
    Destino,
    Remitente,
    ResultadoEsperado,
    TipoRemitente,
    normalizar,
)

COLUMNAS_CORREOS = ["id", "fecha", "remitente", "asunto", "cuerpo", "adjuntos"]
COLUMNAS_ESPERADAS = ["categoria_esperada", "destino_esperado", "dudoso_esperado"]
COLUMNAS_DELEGACIONES = ["correo", "tipo", "delegacion"]


class ErrorDeCarga(Exception):
    """Error con un mensaje que se puede enseñar tal cual al usuario."""


def _leer_filas(ruta: str | Path) -> list[dict[str, str]]:
    ruta = Path(ruta)
    if not ruta.exists():
        raise ErrorDeCarga(f"No se encuentra el archivo {ruta}")
    try:
        if ruta.suffix.lower() == ".json":
            with ruta.open(encoding="utf-8") as f:
                datos = json.load(f)
            if not isinstance(datos, list):
                raise ErrorDeCarga("El JSON debe ser una lista de objetos")
            return [{k: "" if v is None else str(v) for k, v in fila.items()} for fila in datos]
        with ruta.open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, csv.Error) as e:
        raise ErrorDeCarga(f"No se ha podido leer {ruta.name}: {e}") from e


def _comprobar_columnas(filas: list[dict[str, str]], obligatorias: list[str], nombre: str) -> None:
    if not filas:
        raise ErrorDeCarga(f"El archivo de {nombre} está vacío")
    faltan = [c for c in obligatorias if c not in filas[0]]
    if faltan:
        raise ErrorDeCarga(f"Al archivo de {nombre} le faltan las columnas: {', '.join(faltan)}")


def cargar_delegaciones(ruta: str | Path) -> dict[str, Remitente]:
    """Devuelve un diccionario correo -> Remitente."""
    filas = _leer_filas(ruta)
    _comprobar_columnas(filas, COLUMNAS_DELEGACIONES, "delegaciones")
    remitentes: dict[str, Remitente] = {}
    for n, fila in enumerate(filas, start=2):
        correo = normalizar(fila["correo"])
        if not correo:
            continue
        try:
            tipo = TipoRemitente.desde_texto(fila["tipo"])
        except ValueError as e:
            raise ErrorDeCarga(f"Delegaciones, línea {n}: {e}") from e
        nombre_dt = (fila.get("delegacion") or "").strip()
        delegacion = Destino(nombre_dt, es_delegacion=True) if nombre_dt else None
        remitentes[correo] = Remitente(correo, tipo, delegacion)
    return remitentes


def _a_booleano(texto: str) -> bool:
    return normalizar(texto) in ("si", "sí", "true", "1", "x")


def _correo_desde_eml(ruta: Path, numero: int) -> Correo:
    with ruta.open("rb") as f:
        mensaje = BytesParser(policy=policy.default).parse(f)
    try:
        fecha = parsedate_to_datetime(mensaje["Date"]).strftime("%Y-%m-%d %H:%M") if mensaje["Date"] else ""
    except (TypeError, ValueError):
        fecha = str(mensaje["Date"] or "")
    cuerpo_parte = mensaje.get_body(preferencelist=("plain", "html"))
    cuerpo = cuerpo_parte.get_content() if cuerpo_parte else ""
    if cuerpo_parte is not None and cuerpo_parte.get_content_subtype() == "html":
        cuerpo = re.sub(r"<[^>]+>", " ", cuerpo)  # quitar etiquetas HTML
    adjuntos = [parte.get_filename() for parte in mensaje.iter_attachments() if parte.get_filename()]
    return Correo(
        id=str(numero),
        fecha=fecha,
        remitente=normalizar(parseaddr(str(mensaje["From"] or ""))[1]),
        asunto=str(mensaje["Subject"] or "").strip(),
        cuerpo=" ".join(cuerpo.split()),
        adjuntos=adjuntos,
        message_id=str(mensaje["Message-ID"] or "").strip(),
        en_respuesta_a=str(mensaje["In-Reply-To"] or "").strip(),
    )


def cargar_eml(ruta: str | Path) -> list[Correo]:
    """Lee un .eml o todos los .eml de una carpeta (sin respuesta esperada)."""
    ruta = Path(ruta)
    archivos = sorted(ruta.glob("*.eml")) if ruta.is_dir() else [ruta]
    if not archivos:
        raise ErrorDeCarga(f"No hay archivos .eml en {ruta}")
    correos = []
    for n, archivo in enumerate(archivos, start=1):
        try:
            correos.append(_correo_desde_eml(archivo, n))
        except (OSError, ValueError, LookupError) as e:
            raise ErrorDeCarga(f"No se ha podido leer {archivo.name}: {e}") from e
    return correos


def cargar_correos(ruta: str | Path) -> list[Correo]:
    """Lee los correos. Si traen la respuesta correcta, la guarda en `esperado`."""
    if Path(ruta).is_dir() or Path(ruta).suffix.lower() == ".eml":
        return cargar_eml(ruta)
    filas = _leer_filas(ruta)
    _comprobar_columnas(filas, COLUMNAS_CORREOS, "correos")
    con_respuesta = all(c in filas[0] for c in COLUMNAS_ESPERADAS)
    correos = []
    for n, fila in enumerate(filas, start=2):
        adjuntos = [a.strip() for a in (fila.get("adjuntos") or "").split(";") if a.strip()]
        esperado = None
        if con_respuesta:
            try:
                esperado = ResultadoEsperado(
                    categoria=Categoria.desde_texto(fila["categoria_esperada"]),
                    destino=(fila["destino_esperado"] or "").strip(),
                    dudoso=_a_booleano(fila["dudoso_esperado"]),
                )
            except ValueError as e:
                raise ErrorDeCarga(f"Correos, línea {n}: {e}") from e
        correos.append(
            Correo(
                id=(fila["id"] or str(n - 1)).strip(),
                fecha=(fila["fecha"] or "").strip(),
                remitente=normalizar(fila["remitente"]),
                asunto=(fila["asunto"] or "").strip(),
                cuerpo=(fila["cuerpo"] or "").strip(),
                adjuntos=adjuntos,
                esperado=esperado,
                message_id=(fila.get("message_id") or "").strip(),
                en_respuesta_a=(fila.get("en_respuesta_a") or "").strip(),
            )
        )
    return correos
