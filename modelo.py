"""Clases del dominio: correos, remitentes, categorías, destinos y propuestas.

Aquí no hay lógica de clasificación ni de interfaz: solo los datos con los que
trabajan el resto de módulos.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from enum import Enum


def normalizar(texto: str) -> str:
    """Pasa a minúsculas y quita tildes, para comparar textos sin problemas."""
    sin_tildes = unicodedata.normalize("NFKD", texto or "")
    sin_tildes = "".join(c for c in sin_tildes if not unicodedata.combining(c))
    return sin_tildes.lower().strip()


class Categoria(Enum):
    """Las categorías que propuso UMivale para el Reto 1."""

    BAJAS = "Bajas por enfermedad o accidente"
    ASISTENCIA = "Asistencia sanitaria"
    PRESTACIONES = "Prestaciones económicas"
    EMPRESAS = "Empresas y autónomos asociados"
    RECLAMACIONES = "Reclamaciones y quejas"
    INTERNOS = "Asuntos internos o de terceros"
    NO_RELEVANTE = "No relevante"

    @classmethod
    def desde_codigo(cls, codigo: str) -> Categoria | None:
        """Convierte el código de UMivale (BAJ, ASI, PRE…) en una categoría."""
        codigos = {"BAJ": cls.BAJAS, "ASI": cls.ASISTENCIA, "PRE": cls.PRESTACIONES, "EMP": cls.EMPRESAS,
                   "REC": cls.RECLAMACIONES, "INT": cls.INTERNOS, "NOR": cls.NO_RELEVANTE}
        codigo = (codigo or "").strip().upper()
        if not codigo:
            return None
        if codigo not in codigos:
            raise ValueError(f"Código de categoría desconocido: «{codigo}»")
        return codigos[codigo]

    @classmethod
    def desde_texto(cls, texto: str) -> Categoria | None:
        """Convierte el texto de un CSV en una categoría (None si está vacío)."""
        buscado = normalizar(texto)
        if not buscado:
            return None
        for categoria in cls:
            if buscado in (normalizar(categoria.value), normalizar(categoria.name)):
                return categoria
        raise ValueError(f"Categoría desconocida: «{texto}»")


class TipoRemitente(Enum):
    TRABAJADOR = "trabajador"
    EMPRESA = "empresa"
    ASESORIA = "asesoria"
    AUTONOMO = "autonomo"
    TERCERO = "tercero"
    OTRO = "otro"

    @classmethod
    def desde_texto(cls, texto: str) -> TipoRemitente:
        buscado = normalizar(texto)
        for tipo in cls:
            if buscado == tipo.value:
                return tipo
        raise ValueError(f"Tipo de remitente desconocido: «{texto}»")


@dataclass(frozen=True)
class Destino:
    """Equipo al que se propone enviar el correo.

    Puede ser una delegación territorial (DT) o una dirección central.
    """

    nombre: str
    es_delegacion: bool = False

    def __str__(self) -> str:
        return self.nombre


# Direcciones centrales, con los nombres exactos de catalogo_destinos.csv de UMivale.
DIR_PRESTACIONES = Destino("Dir. Prestaciones")
DM_HOSPITAL = Destino("Dir. Médica - Hospital")
DM_ESPECIALISTAS = Destino("Dir. Médica - Especialistas")
DM_CONCIERTOS = Destino("Dir. Médica - Conciertos Sanitarios")
DM_SECUELAS = Destino("Dir. Médica - Secuelas & Valoración Funcional")
DIR_ATENCION_CLIENTE = Destino("Dir. Atención al Cliente")
DIR_JURIDICA = Destino("Dir. Jurídica")
DIR_INFRAESTRUCTURAS = Destino("Dir. Infraestructuras, Aprovisionamientos y Organización")
DIR_ORGANIZACION = Destino("Dir. Organización y Administración")
DIR_TECNOLOGIA = Destino("Dir. Tecnología")
ARCHIVO = Destino("Archivo (tras revisión)")  # «No relevante» no lleva destino en la muestra


@dataclass(frozen=True)
class Remitente:
    """Una dirección de correo del listado de delegaciones."""

    correo: str
    tipo: TipoRemitente
    delegacion: Destino | None = None


@dataclass(frozen=True)
class ResultadoEsperado:
    """La respuesta correcta de un correo de prueba (para validar)."""

    categoria: Categoria | None
    destino: str
    dudoso: bool


@dataclass
class Correo:
    id: str
    fecha: str
    remitente: str
    asunto: str
    cuerpo: str
    adjuntos: list[str] = field(default_factory=list)
    esperado: ResultadoEsperado | None = None
    # Cabeceras de conversación (vienen en los .eml): sirven para R5 en el futuro.
    message_id: str = ""
    en_respuesta_a: str = ""
    # Contenido leído de los adjuntos (R7, si hay pypdf/Tesseract) y los que no se han podido leer.
    texto_adjuntos: str = ""
    adjuntos_ilegibles: list[str] = field(default_factory=list)

    @property
    def clave(self) -> str:
        """Identifica el correo aunque se carguen archivos distintos con ids repetidos."""
        return self.message_id or f"{self.id}|{self.remitente}|{self.fecha}"


@dataclass(frozen=True)
class Opcion:
    """Una de las categorías posibles para un correo, con su destino y su peso."""

    categoria: Categoria
    destino: Destino | None
    porcentaje: float  # parte de los puntos totales que se lleva esta categoría


@dataclass
class Propuesta:
    """Lo que el sistema propone hacer con un correo y por qué."""

    correo: Correo
    categoria: Categoria | None
    destino: Destino | None
    confianza: float
    motivos: list[str]
    dudoso: bool
    alternativas: list[Opcion] = field(default_factory=list)  # las 2 o 3 más probables

    @property
    def estado(self) -> str:
        return "Dudoso" if self.dudoso else "Se podría repartir"

    @property
    def texto_motivo(self) -> str:
        return " · ".join(self.motivos)

    def acierta(self) -> bool | None:
        """¿Coinciden categoría y destino con la respuesta correcta? None si no la hay.

        Como en la muestra de UMivale, un correo dudoso también lleva la categoría y
        el destino que acabaría eligiendo la persona, así que se comparan siempre.
        Si la respuesta correcta no tiene categoría, solo se mira que sea dudoso.
        """
        esperado = self.correo.esperado
        if esperado is None:
            return None
        if esperado.categoria is None:
            return self.dudoso
        if self.categoria != esperado.categoria:
            return False
        if self.categoria is Categoria.NO_RELEVANTE:
            return True  # «No relevante» no tiene destino
        destino = self.destino.nombre if self.destino else ""
        return destino == esperado.destino
