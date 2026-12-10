"""Punto de entrada.

    python main.py              -> abre la ventana con los datos de ejemplo
    python main.py --consola    -> muestra el resultado en la terminal
    python main.py --menu       -> menú en la terminal para revisar y reclasificar
                                   (dudoso -> válido, válido -> dudoso, deshacer)
    python main.py --correos otro.csv --delegaciones otro.csv
    python main.py --correos reto_1.zip            -> la muestra de UMivale tal cual
    python main.py --correos C001.eml C002.eml     -> algunos correos sueltos
    python main.py --decisiones otro.json          -> otro registro de decisiones

Si junto a los correos está remitentes_dt.csv, se usa ese listado salvo que se
indique otro con --delegaciones.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from carga import ErrorDeCarga, cargar_delegaciones, cargar_muestra
from clasificador import ClasificadorPorReglas
from evaluacion import resumir
from revision import Bandeja, RegistroDecisiones

CARPETA_DATOS = Path(__file__).resolve().parent / "datos"


def cargar_todo(rutas_correos: list[Path], ruta_delegaciones: Path | None):
    """Correos y remitentes. El listado elegido a mano gana al que venga con los correos."""
    muestra = cargar_muestra(rutas_correos)
    if ruta_delegaciones is not None:
        remitentes = cargar_delegaciones(ruta_delegaciones)
    elif muestra.remitentes is not None:
        remitentes = muestra.remitentes
    else:
        remitentes = cargar_delegaciones(CARPETA_DATOS / "delegaciones.csv")
    return muestra.correos, remitentes


def ejecutar_en_consola(rutas_correos: list[Path], ruta_delegaciones: Path | None, ruta_decisiones: Path) -> int:
    try:
        correos, remitentes = cargar_todo(rutas_correos, ruta_delegaciones)
    except ErrorDeCarga as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    propuestas = ClasificadorPorReglas(remitentes).clasificar_todos(correos)
    for p in propuestas:
        categoria = p.categoria.value if p.categoria else "—"
        destino = p.destino.nombre if p.destino else "—"
        coincide = {True: "coincide", False: "NO coincide", None: ""}[p.acierta()]
        print(f"[{p.correo.id:>4}] {p.correo.asunto[:45]:<45} -> {categoria} / {destino} "
              f"({p.estado}, {p.confianza:.0%}) {coincide}")
        for m in p.motivos:
            print(f"       · {m}")
    print()
    print(resumir(propuestas).texto())
    try:
        bandeja = Bandeja(propuestas, RegistroDecisiones(ruta_decisiones))
    except ValueError as e:
        print(f"Aviso: {e}", file=sys.stderr)
        return 0
    desde = bandeja.pendiente_desde()
    print(f"Bandeja de revisión: {bandeja.cuantos_pendientes()} pendientes"
          + (f", el más antiguo desde {desde}" if desde else ""))
    return 0


def ejecutar_menu(rutas_correos: list[Path], ruta_delegaciones: Path | None, ruta_decisiones: Path) -> int:
    from menu import MenuRevision

    try:
        correos, remitentes = cargar_todo(rutas_correos, ruta_delegaciones)
        registro = RegistroDecisiones(ruta_decisiones)
    except (ErrorDeCarga, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    propuestas = ClasificadorPorReglas(remitentes).clasificar_todos(correos)
    try:
        MenuRevision(propuestas, registro, remitentes).ejecutar()
    except KeyboardInterrupt:
        print()
    print(f"Decisiones guardadas en {ruta_decisiones}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Clasificador de correos de UMivale")
    parser.add_argument("--correos", type=Path, nargs="+", default=[CARPETA_DATOS / "correos_prueba.csv"],
                        help="uno o varios .eml, carpetas, un .zip o un CSV/JSON de correos")
    parser.add_argument("--delegaciones", type=Path, default=None,
                        help="listado de remitentes (por defecto, el que venga con los correos)")
    parser.add_argument("--decisiones", type=Path, default=CARPETA_DATOS / "decisiones.json",
                        help="archivo donde se guardan las decisiones de la persona que revisa")
    parser.add_argument("--consola", action="store_true", help="mostrar el resultado sin abrir la ventana")
    parser.add_argument("--menu", action="store_true",
                        help="menú interactivo en la terminal para revisar y reclasificar correos")
    args = parser.parse_args()

    if args.menu:
        return ejecutar_menu(args.correos, args.delegaciones, args.decisiones)

    if args.consola:
        return ejecutar_en_consola(args.correos, args.delegaciones, args.decisiones)

    from interfaz import VentanaPrincipal  # solo se importa Tkinter si hace falta

    VentanaPrincipal(args.correos, args.delegaciones, args.decisiones).mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
