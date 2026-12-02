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
                  decidido_por: str, cuando: datetime | None = None) -> Decision:
        if not categoria_final.strip() or not destino_final.strip():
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
        )
        self._decisiones[decision.clave_correo] = decision
        self._guardar()
        return decision

    def decision_de(self, propuesta: Propuesta) -> Decision | None:
        return self._decisiones.get(propuesta.correo.clave)

    def todas(self) -> list[Decision]:
        return sorted(self._decisiones.values(), key=lambda d: d.fecha_decision)


class Bandeja:
    """Los dudosos que nadie ha decidido todavía, del más antiguo al más reciente."""

    def __init__(self, propuestas: list[Propuesta], registro: RegistroDecisiones):
        self.propuestas = propuestas
        self.registro = registro

    def pendientes(self) -> list[Propuesta]:
        dudosos = [p for p in self.propuestas if p.dudoso and self.registro.decision_de(p) is None]
        return sorted(dudosos, key=lambda p: (p.correo.fecha or "9999", p.correo.id))

    def cuantos_pendientes(self) -> int:
        return len(self.pendientes())

    def pendiente_desde(self) -> str | None:
        """Fecha del correo pendiente más antiguo (o None si no hay ninguno)."""
        pendientes = self.pendientes()
        return pendientes[0].correo.fecha if pendientes else None
