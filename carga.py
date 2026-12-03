"""Lectura de los correos, del listado de remitentes y de las respuestas correctas.

Formatos que acepta:
- La muestra de UMivale tal cual llega: el .zip, la carpeta descomprimida, la
  carpeta `correos/` o algunos .eml sueltos. Si junto a los correos están
  `remitentes_dt.csv`, `etiquetas.csv` y `catalogo_destinos.csv`, se usan solos.
- CSV (separado por «,» o por «;») o JSON con columnas propias, como los datos de
  prueba de `datos/`.
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from dataclasses import dataclass, field
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path

import adjuntos as lector_adjuntos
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
COLUMNAS_DELEGACIONES = ["correo", "tipo", "delegacion"]          # nuestro formato
COLUMNAS_REMITENTES_UMIVALE = ["email", "tipo_remitente", "dt"]   # remitentes_dt.csv

# Nombres de los archivos que acompañan a los correos en la muestra de UMivale.
ARCHIVO_REMITENTES = "remitentes_dt.csv"
ARCHIVO_ETIQUETAS = "etiquetas.csv"
ARCHIVO_CATALOGO = "catalogo_destinos.csv"


class ErrorDeCarga(Exception):
    """Error con un mensaje que se puede enseñar tal cual al usuario."""


# ---------- lectura de tablas ----------

def _filas_de_texto(texto: str) -> list[dict[str, str]]:
    """Lee un CSV separado por «,» o por «;» (UMivale usa «;»)."""
    texto = texto.lstrip("﻿")
    cabecera = texto.split("\n", 1)[0]
    separador = ";" if cabecera.count(";") > cabecera.count(",") else ","
    return list(csv.DictReader(io.StringIO(texto), delimiter=separador))


def _leer_filas(ruta: str | Path) -> list[dict[str, str]]:
    ruta = Path(ruta)
    if not ruta.exists():
        raise ErrorDeCarga(f"No se encuentra el archivo {ruta}")
    try:
        texto = ruta.read_text(encoding="utf-8-sig")
        if ruta.suffix.lower() == ".json":
            datos = json.loads(texto)
            if not isinstance(datos, list):
                raise ErrorDeCarga("El JSON debe ser una lista de objetos")
            return [{k: "" if v is None else str(v) for k, v in fila.items()} for fila in datos]
        return _filas_de_texto(texto)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, csv.Error) as e:
        raise ErrorDeCarga(f"No se ha podido leer {ruta.name}: {e}") from e


def _comprobar_columnas(filas: list[dict[str, str]], obligatorias: list[str], nombre: str) -> None:
    if not filas:
        raise ErrorDeCarga(f"El archivo de {nombre} está vacío")
    faltan = [c for c in obligatorias if c not in filas[0]]
    if faltan:
        raise ErrorDeCarga(f"Al archivo de {nombre} le faltan las columnas: {', '.join(faltan)}")


def _a_booleano(texto: str) -> bool:
    return normalizar(texto) in ("si", "sí", "true", "1", "x")


# ---------- catálogo, remitentes y respuestas ----------

def catalogo_desde_filas(filas: list[dict[str, str]]) -> dict[str, str]:
    """codigo -> nombre del destino (catalogo_destinos.csv)."""
    return {f["codigo"].strip(): f["destino"].strip() for f in filas if f.get("codigo")}


def remitentes_desde_filas(filas: list[dict[str, str]], catalogo: dict[str, str] | None = None) -> dict[str, Remitente]:
    """Acepta nuestro formato (correo, tipo, delegacion) y el de UMivale (email, tipo_remitente, dt)."""
    catalogo = catalogo or {}
    de_umivale = bool(filas) and "email" in filas[0]
    _comprobar_columnas(filas, COLUMNAS_REMITENTES_UMIVALE if de_umivale else COLUMNAS_DELEGACIONES,
                        "remitentes")
    remitentes: dict[str, Remitente] = {}
    for n, fila in enumerate(filas, start=2):
        correo = normalizar(fila["email" if de_umivale else "correo"])
        if not correo:
            continue
        try:
            tipo = TipoRemitente.desde_texto(fila["tipo_remitente" if de_umivale else "tipo"])
        except ValueError as e:
            raise ErrorDeCarga(f"Remitentes, línea {n}: {e}") from e
        dt = (fila.get("dt" if de_umivale else "delegacion") or "").strip()
        dt = catalogo.get(dt, dt)  # DT_Z05 -> «Z05 - Catalunya Centro»
        remitentes[correo] = Remitente(correo, tipo, Destino(dt, es_delegacion=True) if dt else None)
    return remitentes


def etiquetas_desde_filas(filas: list[dict[str, str]], catalogo: dict[str, str] | None = None) -> dict[str, ResultadoEsperado]:
    """id_correo -> respuesta correcta de su primera solicitud (etiquetas.csv)."""
    catalogo = catalogo or {}
    _comprobar_columnas(filas, ["id_correo", "categoria", "destino_principal", "dudoso"], "etiquetas")
    respuestas: dict[str, ResultadoEsperado] = {}
    for n, fila in enumerate(filas, start=2):
        id_correo = fila["id_correo"].strip()
        if id_correo in respuestas:
            continue  # nos quedamos con la primera solicitud de cada correo
        try:
            categoria = Categoria.desde_codigo(fila["categoria"])
        except ValueError as e:
            raise ErrorDeCarga(f"Etiquetas, línea {n}: {e}") from e
        destino = fila["destino_principal"].strip()
        respuestas[id_correo] = ResultadoEsperado(categoria, catalogo.get(destino, destino),
                                                  _a_booleano(fila["dudoso"]))
    return respuestas


def cargar_delegaciones(ruta: str | Path) -> dict[str, Remitente]:
    """Lee el listado de remitentes. Si al lado está el catálogo de UMivale, traduce los códigos de DT."""
    ruta = Path(ruta)
    catalogo_ruta = ruta.with_name(ARCHIVO_CATALOGO)
    catalogo = catalogo_desde_filas(_leer_filas(catalogo_ruta)) if catalogo_ruta.exists() else {}
    return remitentes_desde_filas(_leer_filas(ruta), catalogo)


# ---------- correos .eml ----------

def correo_desde_eml(datos: bytes, nombre: str, leer_adjuntos: bool = True) -> Correo:
    """Convierte un .eml en un Correo. El id es el nombre del archivo (C001.eml -> C001)."""
    mensaje = BytesParser(policy=policy.default).parsebytes(datos)
    try:
        fecha = parsedate_to_datetime(mensaje["Date"]).strftime("%Y-%m-%d %H:%M") if mensaje["Date"] else ""
    except (TypeError, ValueError):
        fecha = str(mensaje["Date"] or "")
    cuerpo_parte = mensaje.get_body(preferencelist=("plain", "html"))
    cuerpo = cuerpo_parte.get_content() if cuerpo_parte else ""
    if cuerpo_parte is not None and cuerpo_parte.get_content_subtype() == "html":
        cuerpo = re.sub(r"<[^>]+>", " ", cuerpo)  # quitar etiquetas HTML
    partes = [p for p in mensaje.iter_attachments() if p.get_filename()]
    adjuntos = [p.get_filename() for p in partes]
    textos, ilegibles = [], []
    if leer_adjuntos:
        for parte in partes:
            lectura = lector_adjuntos.leer_adjunto(parte.get_filename(), parte.get_payload(decode=True) or b"")
            if lectura.texto:
                textos.append(lectura.texto)
            if not lectura.legible:
                ilegibles.append(parte.get_filename())
    return Correo(
        id=Path(nombre).stem,
        fecha=fecha,
        remitente=normalizar(parseaddr(str(mensaje["From"] or ""))[1]),
        asunto=str(mensaje["Subject"] or "").strip(),
        cuerpo=" ".join(cuerpo.split()),
        adjuntos=adjuntos,
        message_id=str(mensaje["Message-ID"] or "").strip(),
        en_respuesta_a=str(mensaje["In-Reply-To"] or "").strip(),
        texto_adjuntos=" ".join(textos),
        adjuntos_ilegibles=ilegibles,
    )


@dataclass
class Muestra:
    """Lo que se ha cargado: correos y, si estaban, remitentes y respuestas correctas."""

    correos: list[Correo] = field(default_factory=list)
    remitentes: dict[str, Remitente] | None = None
    con_respuestas: bool = False
    origen: str = ""


def _es_eml(nombre: str) -> bool:
    return nombre.lower().endswith(".eml") and "__MACOSX" not in nombre and not Path(nombre).name.startswith("._")


def _leer_zip(ruta: Path) -> tuple[list[tuple[str, bytes]], dict[str, str]]:
    """(correos .eml, textos de los CSV que acompañan) dentro de un .zip."""
    try:
        with zipfile.ZipFile(ruta) as z:
            correos = [(n, z.read(n)) for n in sorted(z.namelist()) if _es_eml(n)]
            anexos = {}
            for n in z.namelist():
                base = Path(n).name
                if base in (ARCHIVO_REMITENTES, ARCHIVO_ETIQUETAS, ARCHIVO_CATALOGO) and "__MACOSX" not in n:
                    anexos[base] = z.read(n).decode("utf-8-sig")
    except (OSError, zipfile.BadZipFile, UnicodeDecodeError) as e:
        raise ErrorDeCarga(f"No se ha podido abrir {ruta.name}: {e}") from e
    return correos, anexos


def _anexos_cerca(carpetas: set[Path]) -> dict[str, str]:
    """Busca los CSV de la muestra en las carpetas de los correos y en la de encima."""
    anexos: dict[str, str] = {}
    candidatas = sorted({c for carpeta in carpetas for c in (carpeta, carpeta.parent)})
    for carpeta in candidatas:
        for base in (ARCHIVO_REMITENTES, ARCHIVO_ETIQUETAS, ARCHIVO_CATALOGO):
            ruta = carpeta / base
            if base not in anexos and ruta.exists():
                anexos[base] = ruta.read_text(encoding="utf-8-sig")
    return anexos


def cargar_muestra(rutas: str | Path | list[str | Path], leer_adjuntos: bool = True) -> Muestra:
    """Carga uno o varios .eml, carpetas, .zip o un CSV/JSON de correos.

    Si junto a los correos hay `remitentes_dt.csv`, `etiquetas.csv` y
    `catalogo_destinos.csv`, también los carga.
    """
    if isinstance(rutas, (str, Path)):
        rutas = [rutas]
    rutas = [Path(r) for r in rutas]
    if not rutas:
        raise ErrorDeCarga("No se ha elegido ningún archivo")

    # Un CSV o JSON de correos (nuestro formato de prueba).
    if len(rutas) == 1 and rutas[0].suffix.lower() in (".csv", ".json"):
        return Muestra(correos=_correos_desde_tabla(rutas[0]), con_respuestas=True, origen=rutas[0].name)

    emls: list[tuple[str, bytes]] = []
    anexos: dict[str, str] = {}
    carpetas: set[Path] = set()
    for ruta in rutas:
        if not ruta.exists():
            raise ErrorDeCarga(f"No se encuentra {ruta}")
        if ruta.suffix.lower() == ".zip":
            de_zip, anexos_zip = _leer_zip(ruta)
            emls += de_zip
            anexos = {**anexos_zip, **anexos}
        elif ruta.is_dir():
            archivos = sorted(p for p in ruta.rglob("*.eml") if _es_eml(str(p)))
            emls += [(str(p), p.read_bytes()) for p in archivos]
            carpetas |= {ruta} | {p.parent for p in archivos}
        elif _es_eml(ruta.name):
            emls.append((str(ruta), ruta.read_bytes()))
            carpetas.add(ruta.parent)
        else:
            raise ErrorDeCarga(f"{ruta.name} no es un correo .eml, una carpeta ni un .zip")
    if not emls:
        raise ErrorDeCarga("No se ha encontrado ningún correo .eml")
    anexos = {**_anexos_cerca(carpetas), **anexos}

    correos = []
    for nombre, datos in emls:
        try:
            correos.append(correo_desde_eml(datos, nombre, leer_adjuntos))
        except (ValueError, LookupError) as e:
            raise ErrorDeCarga(f"No se ha podido leer {Path(nombre).name}: {e}") from e
    lector_adjuntos.guardar_cache()

    catalogo = catalogo_desde_filas(_filas_de_texto(anexos[ARCHIVO_CATALOGO])) if ARCHIVO_CATALOGO in anexos else {}
    remitentes = None
    if ARCHIVO_REMITENTES in anexos:
        remitentes = remitentes_desde_filas(_filas_de_texto(anexos[ARCHIVO_REMITENTES]), catalogo)
    con_respuestas = False
    if ARCHIVO_ETIQUETAS in anexos:
        respuestas = etiquetas_desde_filas(_filas_de_texto(anexos[ARCHIVO_ETIQUETAS]), catalogo)
        for c in correos:
            c.esperado = respuestas.get(c.id)
        con_respuestas = any(c.esperado for c in correos)
    origen = rutas[0].name if len(rutas) == 1 else f"{len(rutas)} archivos"
    return Muestra(correos, remitentes, con_respuestas, origen)


def _correos_desde_tabla(ruta: Path) -> list[Correo]:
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


def cargar_correos(rutas: str | Path | list[str | Path]) -> list[Correo]:
    """Atajo: solo los correos (con su respuesta correcta si la hay)."""
    return cargar_muestra(rutas).correos


def cargar_eml(ruta: str | Path) -> list[Correo]:
    """Compatibilidad con el Sprint 2: un .eml o una carpeta."""
    return cargar_muestra(ruta).correos
