"""Supervisión humana: la bandeja de dudosos (R2b) y el registro de decisiones (R6).

Todo esto es lógica pura, sin Tkinter, para poder probarlo sin abrir ventanas y
reutilizarlo en P2 aunque cambie la interfaz.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from modelo import Propuesta

VALIDO = "valido"   # la persona confirma categoría y destino: se puede repartir
DUDOSO = "dudoso"   # la persona lo devuelve a la bandeja para que se revise
SISTEMA = "Sistema (automático)"  # quién «decide» los correos que el clasificador da por válidos


@dataclass(frozen=True)
class Decision:
    """Lo que decidió una persona sobre un correo dudoso."""

    clave_correo: str
    id_correo: str
    remitente: str
    asunto: str
    propuesta_categoria: str
    propuesta_destino: str
    categoria_final: str
    destino_final: str
    decidido_por: str
    fecha_decision: str  # ISO 8601
    estado_final: str = VALIDO  # los registros antiguos no lo traen: eran todos válidos

    @property
    def es_valido(self) -> bool:
        return self.estado_final == VALIDO

    @property
    def es_automatica(self) -> bool:
        """La apuntó el propio programa al dar el correo por válido, no una persona."""
        return self.decidido_por == SISTEMA

    @property
    def acepto_la_propuesta(self) -> bool:
        return (self.categoria_final, self.destino_final) == (self.propuesta_categoria, self.propuesta_destino)


class RegistroDecisiones:
    """Guarda las decisiones en un archivo JSON y las vuelve a leer al abrir."""

    def __init__(self, ruta: str | Path):
        self.ruta = Path(ruta)
        self._decisiones: dict[str, Decision] = {}
        self._leer()

    def _leer(self) -> None:
        if not self.ruta.exists():
            return
        try:
            datos = json.loads(self.ruta.read_text(encoding="utf-8") or "[]")
            for fila in datos:
                decision = Decision(**fila)
                self._decisiones[decision.clave_correo] = decision
        except (json.JSONDecodeError, TypeError) as e:
            raise ValueError(f"El registro {self.ruta.name} está dañado: {e}") from e

    def _guardar(self) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = self.ruta.with_suffix(".tmp")
        temporal.write_text(json.dumps([asdict(d) for d in self._decisiones.values()],
                                       ensure_ascii=False, indent=2), encoding="utf-8")
        temporal.replace(self.ruta)  # así nunca queda un archivo a medio escribir

    def registrar(self, propuesta: Propuesta, categoria_final: str, destino_final: str,
                  decidido_por: str, cuando: datetime | None = None, estado_final: str = VALIDO) -> Decision:
        if estado_final not in (VALIDO, DUDOSO):
            raise ValueError(f"Estado desconocido: «{estado_final}»")
        if estado_final == VALIDO and (not categoria_final.strip() or not destino_final.strip()):
            raise ValueError("Hay que elegir una categoría y un destino")
        if not decidido_por.strip():
            raise ValueError("Hay que indicar quién toma la decisión")
        c = propuesta.correo
        decision = Decision(
            clave_correo=c.clave,
            id_correo=c.id,
            remitente=c.remitente,
            asunto=c.asunto,
            propuesta_categoria=propuesta.categoria.value if propuesta.categoria else "",
            propuesta_destino=propuesta.destino.nombre if propuesta.destino else "",
            categoria_final=categoria_final.strip(),
            destino_final=destino_final.strip(),
            decidido_por=decidido_por.strip(),
            fecha_decision=(cuando or datetime.now()).isoformat(timespec="seconds"),
            estado_final=estado_final,
        )
        self._decisiones[decision.clave_correo] = decision
        self._guardar()
        return decision

    def validar_propuesta(self, propuesta: Propuesta, decidido_por: str,
                          cuando: datetime | None = None) -> Decision:
        """El correo no era dudoso: se da por buena la categoría y el destino propuestos."""
        if propuesta.categoria is None:
            raise ValueError("La propuesta no tiene categoría: hay que elegir una")
        destino = propuesta.destino.nombre if propuesta.destino else ""
        if not destino:
            raise ValueError("La propuesta no tiene destino: hay que elegir uno")
        return self.registrar(propuesta, propuesta.categoria.value, destino, decidido_por, cuando)

    def marcar_dudoso(self, propuesta: Propuesta, decidido_por: str, cuando: datetime | None = None) -> Decision:
        """Un correo que se iba a repartir vuelve a la bandeja para revisarlo."""
        return self.registrar(propuesta,
                              propuesta.categoria.value if propuesta.categoria else "",
                              propuesta.destino.nombre if propuesta.destino else "",
                              decidido_por, cuando, estado_final=DUDOSO)

    def deshacer(self, propuesta: Propuesta) -> bool:
        """Vuelve a lo que propuso el sistema. False si no había nada que deshacer.

        Un dudoso vuelve a la bandeja. Un correo que el sistema daba por válido vuelve a
        quedar apuntado como válido automático (no se borra del registro).
        """
        anterior = self._decisiones.get(propuesta.correo.clave)
        if anterior is None or anterior.es_automatica:
            return False
        del self._decisiones[propuesta.correo.clave]
        if not propuesta.dudoso:
            self._decisiones[propuesta.correo.clave] = self._decision_automatica(propuesta)
        self._guardar()
        return True

    @staticmethod
    def _decision_automatica(propuesta: Propuesta) -> Decision:
        c = propuesta.correo
        categoria = propuesta.categoria.value if propuesta.categoria else ""
        destino = propuesta.destino.nombre if propuesta.destino else ""
        return Decision(c.clave, c.id, c.remitente, c.asunto, categoria, destino, categoria, destino,
                        SISTEMA, datetime.now().isoformat(timespec="seconds"), VALIDO)

    def registrar_validos(self, propuestas: list[Propuesta]) -> int:
        """Apunta como decididos los correos que el clasificador da por válidos.

        Así el JSON tiene todo lo que se reparte: lo validado por el sistema y lo que
        decide una persona en la bandeja. No toca lo que ya haya decidido una persona.
        Devuelve cuántos ha apuntado o quitado. Se guarda una sola vez.
        """
        cambios = 0
        for p in propuestas:
            clave = p.correo.clave
            actual = self._decisiones.get(clave)
            if p.dudoso:
                # Si con una versión anterior era válido y ahora es dudoso, se quita lo automático.
                if actual is not None and actual.es_automatica:
                    del self._decisiones[clave]
                    cambios += 1
                continue
            if actual is None and p.categoria is not None and p.destino is not None:
                self._decisiones[clave] = self._decision_automatica(p)
                cambios += 1
        if cambios:
            self._guardar()
        return cambios

    def decision_de(self, propuesta: Propuesta) -> Decision | None:
        return self._decisiones.get(propuesta.correo.clave)

    def todas(self) -> list[Decision]:
        return sorted(self._decisiones.values(), key=lambda d: d.fecha_decision)


class Bandeja:
    """Los dudosos que nadie ha decidido todavía, del más antiguo al más reciente.

    Entran los que el sistema marcó como dudosos y nadie ha validado, y también
    los que una persona ha devuelto a la bandeja aunque el sistema los diera por buenos.
    """

    def __init__(self, propuestas: list[Propuesta], registro: RegistroDecisiones):
        self.propuestas = propuestas
        self.registro = registro
        # Los válidos del clasificador quedan decididos en el registro desde el principio.
        registro.registrar_validos(propuestas)

    def es_pendiente(self, p: Propuesta) -> bool:
        decision = self.registro.decision_de(p)
        if decision is None:
            return p.dudoso
        return not decision.es_valido

    def estado(self, p: Propuesta) -> str:
        """Cómo está el correo ahora mismo, teniendo en cuenta lo que haya decidido alguien."""
        decision = self.registro.decision_de(p)
        if decision is None:
            return "Dudoso" if p.dudoso else "Válido"  # lo que no es dudoso pasa a válido directamente
        if decision.es_automatica:
            return "Válido"
        return "Validado" if decision.es_valido else "Devuelto a dudoso"

    def es_valido(self, p: Propuesta) -> bool:
        """Válido: lo validó una persona o el sistema no lo marcó como dudoso (y nadie lo devolvió)."""
        return not self.es_pendiente(p)

    def se_puede_decidir(self, p: Propuesta) -> bool:
        """Solo se decide (validar, cambiar categoría/destino) un dudoso o uno devuelto a la bandeja.

        Lo que el sistema dio por válido se queda en válidos solo; lo único que se
        puede hacer con él es pasarlo a dudoso.
        """
        return p.dudoso or self.es_pendiente(p)

    def pendientes(self) -> list[Propuesta]:
        dudosos = [p for p in self.propuestas if self.es_pendiente(p)]
        return sorted(dudosos, key=lambda p: (p.correo.fecha or "9999", p.correo.id))

    def cuantos_pendientes(self) -> int:
        return len(self.pendientes())

    def pendiente_desde(self) -> str | None:
        """Fecha del correo pendiente más antiguo (o None si no hay ninguno)."""
        pendientes = self.pendientes()
        return pendientes[0].correo.fecha if pendientes else None
