"""Evidencias de prueba con la muestra de UMivale.

    python evaluar_muestra.py reto_1.zip
    python evaluar_muestra.py reto_1.zip --salida evidencias

Clasifica todos los correos igual que la aplicación y, DESPUÉS, compara con
`etiquetas.csv`. Las etiquetas nunca entran en el clasificador: solo se usan
aquí para contar aciertos.

Escribe dos tablas (CSV con «;», se abren con Excel):
- `evidencias_por_correo.csv`: una fila por correo (100 en la muestra v1).
- `evidencias_por_solicitud.csv`: una fila por solicitud (106 en la muestra v1).
  Hay correos con dos peticiones; la aplicación da una sola propuesta por
  correo, así que la segunda solicitud solo se cubre si el correo va a revisión.

Y saca un resumen con cada métrica y su denominador.
"""
from __future__ import annotations

import argparse
import csv
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

from carga import ErrorDeCarga, cargar_muestra, catalogo_desde_filas, _filas_de_texto
from clasificador import ClasificadorPorReglas
from modelo import Categoria, Propuesta


@dataclass
class Solicitud:
    id_correo: str
    numero: int
    categoria: Categoria
    destino: str
    dudoso: bool
    motivo_dudoso: str


def _texto_anexo(ruta: Path, nombre: str) -> str | None:
    """Lee un CSV de la muestra (dentro del .zip o en la carpeta)."""
    if ruta.suffix.lower() == ".zip":
        with zipfile.ZipFile(ruta) as z:
            for n in z.namelist():
                if Path(n).name == nombre and "__MACOSX" not in n:
                    return z.read(n).decode("utf-8-sig")
        return None
    for carpeta in (ruta, ruta.parent):
        if (carpeta / nombre).exists():
            return (carpeta / nombre).read_text(encoding="utf-8-sig")
    return None


def leer_solicitudes(ruta: Path) -> list[Solicitud]:
    texto = _texto_anexo(ruta, "etiquetas.csv")
    if texto is None:
        raise ErrorDeCarga("No está etiquetas.csv: sin él no se puede comparar")
    texto_cat = _texto_anexo(ruta, "catalogo_destinos.csv")
    catalogo = catalogo_desde_filas(_filas_de_texto(texto_cat)) if texto_cat else {}
    solicitudes = []
    for fila in _filas_de_texto(texto):
        destino = fila["destino_principal"].strip()
        solicitudes.append(Solicitud(
            id_correo=fila["id_correo"].strip(),
            numero=int(fila.get("id_solicitud") or 1),
            categoria=Categoria.desde_codigo(fila["categoria"]),
            destino=catalogo.get(destino, destino),
            dudoso=fila["dudoso"].strip().lower() in ("si", "sí", "true", "1"),
            motivo_dudoso=(fila.get("motivo_dudoso") or "").strip(),
        ))
    return solicitudes


def _destino(p: Propuesta) -> str:
    return p.destino.nombre if p.destino else ""


def _coincide(p: Propuesta, s: Solicitud) -> bool:
    if p.categoria != s.categoria:
        return False
    return s.categoria is Categoria.NO_RELEVANTE or _destino(p) == s.destino


def _resultado(p: Propuesta, coincide: bool) -> str:
    """Qué pasaría con el correo en la práctica."""
    if p.dudoso:
        return "A revisión (dudoso)"
    return "Reparto correcto" if coincide else "ERROR: se repartiría mal"


def evaluar(ruta: Path, carpeta_salida: Path) -> str:
    muestra = cargar_muestra([ruta])
    propuestas = ClasificadorPorReglas(muestra.remitentes).clasificar_todos(muestra.correos)
    por_id = {p.correo.id: p for p in propuestas}
    solicitudes = leer_solicitudes(ruta)
    primera = {}
    for s in solicitudes:
        primera.setdefault(s.id_correo, s)

    carpeta_salida.mkdir(parents=True, exist_ok=True)
    cabecera_correo = ["id_correo", "asunto", "esperado_categoria", "esperado_destino", "esperado_dudoso",
                       "obtenido_categoria", "obtenido_destino", "obtenido_dudoso", "confianza",
                       "coincide", "resultado", "motivo"]
    with open(carpeta_salida / "evidencias_por_correo.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(cabecera_correo)
        for p in sorted(propuestas, key=lambda p: p.correo.id):
            s = primera.get(p.correo.id)
            if s is None:
                continue
            ok = _coincide(p, s)
            w.writerow([p.correo.id, p.correo.asunto, s.categoria.value, s.destino, "sí" if s.dudoso else "no",
                        p.categoria.value if p.categoria else "", _destino(p), "sí" if p.dudoso else "no",
                        f"{p.confianza:.0%}", "sí" if ok else "no", _resultado(p, ok), p.texto_motivo])

    with open(carpeta_salida / "evidencias_por_solicitud.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["id_correo", "solicitud", "esperado_categoria", "esperado_destino",
                    "obtenido_categoria", "obtenido_destino", "obtenido_dudoso", "coincide", "resultado"])
        for s in solicitudes:
            p = por_id.get(s.id_correo)
            if p is None:
                continue
            ok = _coincide(p, s)
            w.writerow([s.id_correo, s.numero, s.categoria.value, s.destino,
                        p.categoria.value if p.categoria else "", _destino(p), "sí" if p.dudoso else "no",
                        "sí" if ok else "no", _resultado(p, ok)])

    # ---------- resumen con denominadores ----------
    evaluadas = [p for p in propuestas if p.correo.id in primera]
    n = len(evaluadas)
    solos = [p for p in evaluadas if not p.dudoso]
    bien_solos = sum(_coincide(p, primera[p.correo.id]) for p in solos)
    dudosos = n - len(solos)
    cat_ok = sum(p.categoria == primera[p.correo.id].categoria for p in evaluadas)
    coinciden = sum(_coincide(p, primera[p.correo.id]) for p in evaluadas)
    dud_umivale = [p for p in evaluadas if primera[p.correo.id].dudoso]
    detectados = sum(p.dudoso for p in dud_umivale)
    sol_eval = [s for s in solicitudes if s.id_correo in por_id]
    sol_ok = sum(_coincide(por_id[s.id_correo], s) for s in sol_eval)
    sol_cubiertas = sum(_coincide(por_id[s.id_correo], s) or por_id[s.id_correo].dudoso for s in sol_eval)
    mal_repartidas = len(solos) - bien_solos

    def pct(a: int, b: int) -> str:
        return f"{a / b:.0%}" if b else "—"

    lineas = [
        f"Muestra: {ruta.name} · {n} correos · {len(sol_eval)} solicitudes",
        f"Reparte solo (no dudoso): {len(solos)} de {n} ({pct(len(solos), n)})",
        f"  … de los que categoría y destino coinciden: {bien_solos} de {len(solos)} ({pct(bien_solos, len(solos))})",
        f"  … repartidos mal: {mal_repartidas} de {len(solos)}",
        f"Dudosos (a revisión): {dudosos} de {n} ({pct(dudosos, n)})",
        f"Categoría correcta: {cat_ok} de {n} ({pct(cat_ok, n)})",
        f"Categoría y destino correctos: {coinciden} de {n} ({pct(coinciden, n)})",
        f"Dudosos de UMivale que también marcamos dudosos: {detectados} de {len(dud_umivale)}",
        f"Por solicitud: categoría y destino correctos {sol_ok} de {len(sol_eval)} ({pct(sol_ok, len(sol_eval))})",
        f"Por solicitud: bien repartidas o enviadas a revisión {sol_cubiertas} de {len(sol_eval)} "
        f"({pct(sol_cubiertas, len(sol_eval))})",
    ]
    texto = "\n".join(lineas)
    (carpeta_salida / "resumen.txt").write_text(texto + "\n", encoding="utf-8")
    return texto


def main() -> int:
    parser = argparse.ArgumentParser(description="Evidencias de prueba con la muestra de UMivale")
    parser.add_argument("muestra", type=Path, help="reto_1.zip o la carpeta descomprimida de la muestra")
    parser.add_argument("--salida", type=Path, default=Path("evidencias"), help="carpeta donde dejar las tablas")
    args = parser.parse_args()
    try:
        print(evaluar(args.muestra, args.salida))
    except ErrorDeCarga as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    print(f"\nTablas en {args.salida}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
