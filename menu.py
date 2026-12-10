"""Menú interactivo en la terminal para revisar y reclasificar correos.

    python main.py --menu

Permite:
- recorrer la bandeja de dudosos y, para cada uno, darlo por válido tal cual,
  elegir otra de las opciones probables o poner categoría y destino a mano;
- pasar a dudoso un correo que el sistema daba por bueno;
- deshacer cualquier decisión (el correo vuelve a lo que propuso el sistema).

Todo se guarda en el mismo registro de decisiones que usa la ventana, así que
lo que se haga aquí se ve allí y al revés. La lógica está en revision.py: aquí
solo se pregunta y se muestra. `entrada` y `salida` se pueden cambiar para probarlo.
"""
from __future__ import annotations

import getpass
from typing import Callable

from evaluacion import resumir
from modelo import (ARCHIVO, DIR_ATENCION_CLIENTE, DIR_INFRAESTRUCTURAS, DIR_JURIDICA, DIR_ORGANIZACION,
                    DIR_PRESTACIONES, DIR_TECNOLOGIA, DM_CONCIERTOS, DM_ESPECIALISTAS, DM_HOSPITAL, DM_SECUELAS,
                    Categoria, Propuesta, Remitente, normalizar)
from revision import Bandeja, RegistroDecisiones

DESTINOS_CENTRALES = [DIR_PRESTACIONES, DM_HOSPITAL, DM_ESPECIALISTAS, DM_CONCIERTOS, DM_SECUELAS,
                      DIR_ATENCION_CLIENTE, DIR_JURIDICA, DIR_INFRAESTRUCTURAS, DIR_ORGANIZACION,
                      DIR_TECNOLOGIA, ARCHIVO]


class Volver(Exception):
    """La persona ha pedido volver al menú anterior."""


class MenuRevision:
    def __init__(self, propuestas: list[Propuesta], registro: RegistroDecisiones,
                 remitentes: dict[str, Remitente] | None = None,
                 entrada: Callable[[str], str] = input, salida: Callable[[str], None] = print):
        self.propuestas = propuestas
        self.registro = registro
        self.bandeja = Bandeja(propuestas, registro)
        self.entrada = entrada
        self.salida = salida
        delegaciones = sorted({r.delegacion.nombre for r in (remitentes or {}).values() if r.delegacion})
        self.destinos = delegaciones + [d.nombre for d in DESTINOS_CENTRALES]
        try:
            self.usuario = getpass.getuser()
        except Exception:  # en algunos sistemas no se puede saber el usuario
            self.usuario = ""

    # ---------- utilidades de entrada ----------

    def preguntar(self, texto: str) -> str:
        try:
            return self.entrada(texto).strip()
        except EOFError:  # Ctrl+Z / Ctrl+D o fin de la entrada: se sale sin romper nada
            raise Volver from None

    def elegir_de_lista(self, titulo: str, opciones: list[str], permitir_texto: bool = False) -> str:
        """Muestra una lista numerada y devuelve la opción elegida. Vacío o 'v' = volver."""
        self.salida(titulo)
        for i, o in enumerate(opciones, 1):
            self.salida(f"  {i:>2}. {o}")
        extra = " o escribe el nombre" if permitir_texto else ""
        while True:
            r = self.preguntar(f"Número{extra} (v = volver): ")
            if r.lower() in ("", "v"):
                raise Volver
            if r.isdigit() and 1 <= int(r) <= len(opciones):
                return opciones[int(r) - 1]
            if permitir_texto and not r.isdigit():
                return r
            self.salida("  Opción no válida.")

    def quien_decide(self) -> str:
        if not self.usuario:
            while not self.usuario:
                self.usuario = self.preguntar("¿Quién decide? (tu nombre): ")
        return self.usuario

    # ---------- presentación ----------

    def linea(self, p: Propuesta) -> str:
        cat = p.categoria.value if p.categoria else "—"
        dest = p.destino.nombre if p.destino else "—"
        decision = self.registro.decision_de(p)
        if decision and decision.es_valido:
            cat, dest = decision.categoria_final, decision.destino_final
        return (f"[{p.correo.id:>4}] {self.bandeja.estado(p):<18} {(p.correo.asunto or '(sin asunto)')[:40]:<40} "
                f"-> {cat[:28]} / {dest}")

    def mostrar(self, p: Propuesta) -> None:
        c = p.correo
        self.salida("")
        self.salida("=" * 78)
        self.salida(f"Correo {c.id} · {c.fecha} · {c.remitente}")
        self.salida(f"Asunto: {c.asunto or '(sin asunto)'}")
        if c.adjuntos:
            self.salida(f"Adjuntos: {', '.join(c.adjuntos)}")
        self.salida("-" * 78)
        cuerpo = (c.cuerpo or "(sin texto)").strip()
        self.salida(cuerpo[:600] + ("…" if len(cuerpo) > 600 else ""))
        self.salida("-" * 78)
        self.salida(f"Propuesta: {p.categoria.value if p.categoria else 'sin categoría'} -> "
                    f"{p.destino or 'sin destino'}  (confianza {p.confianza:.0%})")
        for m in p.motivos:
            self.salida(f"  · {m}")
        self.salida(f"Estado ahora: {self.bandeja.estado(p)}")
        decision = self.registro.decision_de(p)
        if decision:
            self.salida(f"  Decisión de {decision.decidido_por} ({decision.fecha_decision.replace('T', ' ')}): "
                        + (f"{decision.categoria_final} -> {decision.destino_final}" if decision.es_valido
                           else "devuelto a la bandeja"))

    # ---------- acciones sobre un correo ----------

    def elegir_a_mano(self, p: Propuesta) -> None:
        categoria = self.elegir_de_lista("Categoría:", [c.value for c in Categoria])
        if categoria == Categoria.NO_RELEVANTE.value:
            destino = ARCHIVO.nombre
        else:
            destino = self.elegir_de_lista("Destino:", self.destinos, permitir_texto=True)
        d = self.registro.registrar(p, categoria, destino, self.quien_decide())
        self.salida(f"  ✓ Válido: {d.categoria_final} -> {d.destino_final}")

    def acciones(self, p: Propuesta) -> bool:
        """Pregunta qué hacer con un correo. Devuelve True si se ha cambiado algo."""
        opciones: list[tuple[str, str, Callable[[], None]]] = []
        editable = self.bandeja.se_puede_decidir(p)
        if not editable:
            self.salida("  Válido: se guarda en válidos directamente. Solo se puede pasar a dudoso.")
        if editable and p.categoria and p.destino:
            opciones.append(("a", f"Aceptar como válido: {p.categoria.value} -> {p.destino}",
                             lambda: self.salida(f"  ✓ Válido: "
                                                 f"{self.registro.validar_propuesta(p, self.quien_decide()).destino_final}")))
        otras = [o for o in p.alternativas if editable and o.destino
                 and (o.categoria, o.destino) != (p.categoria, p.destino)]
        for n, o in enumerate(otras, 1):
            opciones.append((str(n), f"Válido con otra opción: {o.categoria.value} -> {o.destino} ({o.porcentaje:.0%})",
                             lambda o=o: self.salida("  ✓ Válido: " + self.registro.registrar(
                                 p, o.categoria.value, o.destino.nombre, self.quien_decide()).destino_final)))
        if editable:
            opciones.append(("c", "Válido, pero elegir categoría y destino a mano", lambda: self.elegir_a_mano(p)))
        if not self.bandeja.es_pendiente(p):
            opciones.append(("d", "Pasar a dudoso (vuelve a la bandeja)",
                             lambda: (self.registro.marcar_dudoso(p, self.quien_decide()),
                                      self.salida("  ● Devuelto a la bandeja de dudosos"))))
        if editable and self.registro.decision_de(p):
            opciones.append(("x", "Deshacer la decisión (vuelve a lo que propuso el sistema)",
                             lambda: (self.registro.deshacer(p), self.salida("  ↺ Decisión deshecha"))))
        opciones.append(("s", "Saltar / volver sin cambiar nada", lambda: None))

        self.salida("")
        for tecla, texto, _ in opciones:
            self.salida(f"  [{tecla}] {texto}")
        teclas = {t: f for t, _, f in opciones}
        while True:
            r = self.preguntar("¿Qué hacemos? ").lower()
            if r in ("", "s", "v"):
                return False
            if r in teclas:
                try:
                    teclas[r]()
                except Volver:
                    self.salida("  (sin cambios)")
                    return False
                except (ValueError, OSError) as e:
                    self.salida(f"  No se ha podido guardar: {e}")
                    continue
                return True
            self.salida("  Opción no válida.")

    # ---------- pantallas ----------

    def revisar_bandeja(self) -> None:
        saltados: set[str] = set()
        while True:
            pendientes = [p for p in self.bandeja.pendientes() if p.correo.clave not in saltados]
            if not pendientes:
                self.salida("\nNo quedan dudosos pendientes en la bandeja." if not saltados
                            else f"\nHas recorrido la bandeja ({len(saltados)} saltados).")
                return
            p = pendientes[0]
            self.salida(f"\nPendientes: {self.bandeja.cuantos_pendientes()}")
            self.mostrar(p)
            if not self.acciones(p):
                saltados.add(p.correo.clave)
                if self.preguntar("¿Seguir con el siguiente? [S/n] ").lower() == "n":
                    return

    def listar(self, propuestas: list[Propuesta]) -> None:
        if not propuestas:
            self.salida("  (ninguno)")
        for p in propuestas:
            self.salida("  " + self.linea(p))

    def buscar_correo(self) -> None:
        while True:
            r = self.preguntar("\nId del correo o texto a buscar (v = volver): ")
            if r.lower() in ("", "v"):
                return
            exactos = [p for p in self.propuestas if p.correo.id == r]
            if exactos:
                encontrados = exactos
            else:
                buscado = normalizar(r)
                encontrados = [p for p in self.propuestas
                               if any(buscado in normalizar(t) for t in (p.correo.asunto, p.correo.remitente,
                                                                       p.correo.cuerpo))]
            if len(encontrados) == 1:
                self.mostrar(encontrados[0])
                self.acciones(encontrados[0])
            else:
                self.salida(f"{len(encontrados)} correos:")
                self.listar(encontrados[:30])
                if len(encontrados) > 30:
                    self.salida("  … afina la búsqueda para ver el resto")

    def resumen(self) -> None:
        r = resumir(self.propuestas)
        validados = sum(1 for p in self.propuestas if self.bandeja.estado(p) == "Validado")
        devueltos = sum(1 for p in self.propuestas if self.bandeja.estado(p) == "Devuelto a dudoso")
        self.salida("\n" + r.texto())
        self.salida(f"Pendientes en la bandeja: {self.bandeja.cuantos_pendientes()}  ·  "
                    f"validados por una persona: {validados}  ·  devueltos a dudoso: {devueltos}")

    def ejecutar(self) -> None:
        menu = [
            ("1", "Revisar la bandeja de dudosos (uno a uno)", self.revisar_bandeja),
            ("2", "Ver los dudosos pendientes", lambda: self.listar(self.bandeja.pendientes())),
            ("3", "Ver todos los correos", lambda: self.listar(self.propuestas)),
            ("4", "Ver los que ya tienen decisión",
             lambda: self.listar([p for p in self.propuestas if self.registro.decision_de(p)])),
            ("5", "Buscar un correo para cambiarlo (válido ⇄ dudoso, deshacer…)", self.buscar_correo),
            ("6", "Resumen", self.resumen),
            ("0", "Salir", None),
        ]
        while True:
            self.salida(f"\n=== Revisión de correos · {self.bandeja.cuantos_pendientes()} pendientes ===")
            for tecla, texto, _ in menu:
                self.salida(f"  {tecla}. {texto}")
            try:
                r = self.preguntar("Elige una opción: ")
            except Volver:
                return
            accion = next((f for t, _, f in menu if t == r), "no")
            if accion is None:
                return
            if accion == "no":
                self.salida("  Opción no válida.")
                continue
            try:
                accion()
            except Volver:
                pass
