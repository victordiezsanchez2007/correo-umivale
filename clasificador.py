"""Clasificador por reglas: propone categoría y destino, y detecta los dudosos.

Cómo decide (en resumen, para poder explicarlo):
1. Busca palabras y frases típicas de cada categoría en el asunto, en el cuerpo
   y en el nombre de los adjuntos. Cada coincidencia suma puntos: más si está en
   el asunto o en el adjunto, y más cuanto más larga es la frase.
2. La categoría con más puntos es la propuesta. La confianza baja si otra
   categoría le va cerca o si hay muy pocas pistas.
3. El destino sale de la categoría: la DT del remitente (según el listado) o una
   dirección central.
4. Si algo no cuadra, el correo se marca como dudoso y se explica por qué.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from modelo import (
    ARCHIVO,
    DIR_ATENCION_CLIENTE,
    DIR_INFRAESTRUCTURAS,
    DIR_JURIDICA,
    DIR_ORGANIZACION,
    DIR_PRESTACIONES,
    DIR_TECNOLOGIA,
    DM_CONCIERTOS,
    DM_ESPECIALISTAS,
    DM_HOSPITAL,
    DM_SECUELAS,
    Categoria,
    Correo,
    Destino,
    Opcion,
    Propuesta,
    Remitente,
    TipoRemitente,
    normalizar,
)

# Palabras clave en minúsculas. Al comparar se quitan las tildes de ambos lados.
PALABRAS_CLAVE: dict[Categoria, list[str]] = {
    Categoria.BAJAS: [
        "baja", "parte de baja", "parte baja", "parte de alta", "parte alta",
        "alta médica", "parte de confirmación", "parte confirmación", "confirmación",
        "incapacidad temporal", "accidente de trabajo", "accidente laboral",
    ],
    Categoria.ASISTENCIA: [
        "cita", "consulta médica", "informe médico", "rehabilitación", "fisioterapia",
        "resonancia", "prueba médica", "especialista", "traumatólogo", "hospital",
        "ingreso", "ingresado", "ingreso hospitalario", "secuelas", "centro concertado",
    ],
    Categoria.PRESTACIONES: [
        "pago", "pago directo", "pago directo de la baja", "prestación", "cobrar",
        "cobrado", "no he cobrado", "pagáis", "riesgo durante el embarazo", "lactancia",
        "cuidado de menores", "cese de actividad",
    ],
    Categoria.EMPRESAS: [
        "certificado", "estar al corriente", "adhesión", "cobertura", "empresa asociada",
        "licitación", "trabajadores de la empresa",
    ],
    Categoria.RECLAMACIONES: [
        "reclamación", "queja", "quejarme", "inaceptable", "hoja de reclamaciones",
        "nadie me contesta", "mal atendido", "indignado",
        # Quejas que no dicen «reclamación»: el tono también cuenta (respuesta de UMivale).
        "no estoy conforme", "estoy harto", "estoy harta", "es una vergüenza", "lamentable",
        "pésima atención", "muy mal trato", "nadie me responde", "sigo esperando", "es intolerable",
    ],
    Categoria.NO_RELEVANTE: [
        "descuento", "oferta", "promoción", "publicidad", "newsletter", "webinar",
        "darte de baja", "darse de baja", "recibir más correos",
        # Publicidad habitual que no usa la palabra «oferta».
        "seminario", "jornada gratuita", "inscripción gratuita", "plazas limitadas", "boletín",
        "si no desea recibir",
    ],
}

# Correos en catalán o valenciano (hay 8 en la muestra de UMivale). Se suman a las listas de arriba.
PALABRAS_VALENCIANO: dict[Categoria, list[str]] = {
    Categoria.BAJAS: ["baixa", "part de baixa", "part de confirmació", "part d'alta", "alta mèdica",
                      "accident de treball", "incapacitat temporal"],
    Categoria.ASISTENCIA: ["visita", "metge", "metgessa", "rehabilitació", "fisioteràpia", "informe mèdic",
                           "especialista", "hospital", "proves"],
    Categoria.PRESTACIONES: ["pagament", "pagament directe", "prestació", "cobrar", "no he cobrat",
                             "cessament d'activitat", "risc durant l'embaràs", "lactància"],
    Categoria.EMPRESAS: ["certificat", "estar al corrent", "adhesió", "cobertura", "empresa associada"],
    Categoria.RECLAMACIONES: ["reclamació", "queixa", "queixar-me", "inacceptable", "no estic conforme"],
    Categoria.NO_RELEVANTE: ["promoció", "descompte", "publicitat", "donar-se de baixa", "butlletí"],
}
for _categoria, _palabras in PALABRAS_VALENCIANO.items():
    # Sin repetir las que se escriben igual en castellano (contarían dos veces).
    _ya = {normalizar(p) for p in PALABRAS_CLAVE[_categoria]}
    PALABRAS_CLAVE[_categoria] = PALABRAS_CLAVE[_categoria] + [p for p in _palabras if normalizar(p) not in _ya]

# «Asuntos internos o de terceros» se divide en tres tipos, cada uno con su dirección.
INTERNOS: dict[str, tuple[Destino, list[str]]] = {
    "judicial": (DIR_JURIDICA, [
        "requerimiento judicial", "juzgado", "procedimiento", "tribunal", "oficio",
        "diligencia", "jutjat", "requeriment",
    ]),
    # Facturas a pagar: Dir. Organización y Administración (regla de la muestra de UMivale).
    "facturas": (DIR_ORGANIZACION, ["factura", "albarán", "pago pendiente", "factura vencida"]),
    # Ofertas y compras de proveedores: Dir. Infraestructuras, Aprovisionamientos y Organización.
    "proveedores": (DIR_INFRAESTRUCTURAS, ["proveedor", "presupuesto", "oferta comercial", "pedido",
                                           "suministro"]),
    "tecnologia": (DIR_TECNOLOGIA, [
        "web", "aplicación", "app", "contraseña", "no puedo acceder", "error al entrar",
    ]),
}

# Asistencia que va a un servicio de Dir. Médica en vez de a la DT del remitente.
SERVICIOS_DIR_MEDICA: list[tuple[Destino, list[str]]] = [
    # Asistencia hospitalaria = estar o haber estado ingresado; nombrar un hospital no basta.
    (DM_HOSPITAL, ["ingreso hospitalario", "ingresado", "ingresada", "hospitalización", "hospitalizado",
                   "urgencias", "intervención quirúrgica", "operación quirúrgica"]),
    (DM_SECUELAS, ["secuelas", "valoración funcional", "incapacidad permanente"]),
    (DM_CONCIERTOS, ["centro concertado", "clínica concertada", "concertado", "reembolso", "factura de la clínica"]),
    (DM_ESPECIALISTAS, ["especialista", "traumatólogo", "cardiólogo", "neurólogo", "resonancia",
                        "segunda opinión"]),
]

# Peso de cada parte del correo.
PESO_ASUNTO = 2
PESO_ADJUNTO = 2
PESO_CUERPO = 1
PESO_CONTENIDO_ADJUNTO = 1   # texto leído del adjunto (PDF u OCR): ayuda, pero puede traer ruido

UMBRAL_POR_DEFECTO = 0.6     # por debajo, el correo es dudoso
PUNTOS_SUFICIENTES = 3       # con menos puntos hay «poca información»
MARGEN_CONTRADICCION = 0.75  # si la 2.ª categoría tiene el 75 % de puntos de la 1.ª


@dataclass
class Pista:
    """Una palabra encontrada, para poder explicar la decisión."""

    frase: str
    campo: str
    puntos: int


def _contiene(texto: str, frase: str) -> bool:
    """¿Aparece la frase como palabras completas? (el texto ya viene normalizado)"""
    return re.search(rf"\b{re.escape(normalizar(frase))}\b", texto) is not None


def _texto_adjuntos(adjuntos: list[str]) -> str:
    # «parte_baja.pdf» -> «parte baja pdf»
    return normalizar(" ".join(re.sub(r"[_\-.]+", " ", a) for a in adjuntos))


class ClasificadorPorReglas:
    def __init__(self, remitentes: dict[str, Remitente], umbral: float = UMBRAL_POR_DEFECTO):
        self.remitentes = remitentes
        self.umbral = umbral

    # ---------- puntuación ----------

    @staticmethod
    def _palabras_de(categoria: Categoria) -> list[str]:
        if categoria is Categoria.INTERNOS:
            return [p for _, palabras in INTERNOS.values() for p in palabras]
        return PALABRAS_CLAVE[categoria]

    def _puntuar(self, campos: dict[str, tuple[str, int]]) -> dict[Categoria, list[Pista]]:
        """Para cada categoría, las pistas encontradas en los campos indicados."""
        pistas: dict[Categoria, list[Pista]] = {c: [] for c in Categoria}
        for categoria in Categoria:
            for frase in self._palabras_de(categoria):
                for campo, (texto, peso) in campos.items():
                    if _contiene(texto, frase):
                        pistas[categoria].append(Pista(frase, campo, peso * len(frase.split())))
        return pistas

    @staticmethod
    def _total(pistas: list[Pista]) -> int:
        return sum(p.puntos for p in pistas)

    @staticmethod
    def _mejor(pistas: dict[Categoria, list[Pista]]) -> Categoria | None:
        puntos = {c: sum(p.puntos for p in ps) for c, ps in pistas.items()}
        mejor = max(puntos, key=puntos.get)
        return mejor if puntos[mejor] > 0 else None

    # ---------- destino ----------

    @staticmethod
    def _servicio_medico(texto_correo: str, contenido: str) -> Destino | None:
        """El servicio de Dir. Médica con más pistas; lo que dice el correo pesa más que el formulario."""
        puntos = {}
        for servicio, palabras in SERVICIOS_DIR_MEDICA:
            puntos[servicio] = sum(2 * _contiene(texto_correo, p) + _contiene(contenido, p) for p in palabras)
        mejor = max(puntos, key=puntos.get)
        return mejor if puntos[mejor] > 0 else None

    def _destino(self, categoria: Categoria, remitente: Remitente | None, texto: str,
                 contenido: str = "") -> tuple[Destino | None, bool]:
        """Devuelve (destino, necesita_dt). `texto` es el del correo y `contenido`, el de los adjuntos."""
        texto_y_contenido = f"{texto} {contenido}"
        if categoria is Categoria.PRESTACIONES:
            return DIR_PRESTACIONES, False
        if categoria is Categoria.RECLAMACIONES:
            return DIR_ATENCION_CLIENTE, False
        if categoria is Categoria.NO_RELEVANTE:
            return ARCHIVO, False
        if categoria is Categoria.INTERNOS:
            destino, _ = max(INTERNOS.values(), key=lambda d: sum(_contiene(texto_y_contenido, p) for p in d[1]))
            return destino, False
        if categoria is Categoria.ASISTENCIA:
            servicio = self._servicio_medico(texto, contenido)
            if servicio:
                return servicio, False
        # Bajas, empresas y asistencia normal: la DT de quien escribe.
        return (remitente.delegacion if remitente else None), True

    # ---------- clasificación ----------

    def clasificar(self, correo: Correo) -> Propuesta:
        asunto = normalizar(correo.asunto)
        cuerpo = normalizar(correo.cuerpo)
        adjuntos = _texto_adjuntos(correo.adjuntos)
        contenido = normalizar(correo.texto_adjuntos)
        remitente = self.remitentes.get(correo.remitente)

        pistas = self._puntuar({
            "asunto": (asunto, PESO_ASUNTO),
            "cuerpo": (cuerpo, PESO_CUERPO),
            "adjunto": (adjuntos, PESO_ADJUNTO),
            "contenido del adjunto": (contenido, PESO_CONTENIDO_ADJUNTO),
        })
        if remitente and remitente.tipo in (TipoRemitente.EMPRESA, TipoRemitente.ASESORIA) \
                and pistas[Categoria.EMPRESAS]:
            pistas[Categoria.EMPRESAS].append(Pista("lo envía una empresa o asesoría", "remitente", 1))

        ordenadas = sorted(Categoria, key=lambda c: self._total(pistas[c]), reverse=True)
        primera, segunda = ordenadas[0], ordenadas[1]
        p1, p2 = self._total(pistas[primera]), self._total(pistas[segunda])

        # Sin ninguna pista no se puede proponer nada.
        if p1 == 0:
            motivo = "Poca información: ni el texto ni el adjunto dan pistas"
            if correo.adjuntos_ilegibles:  # regla 9 de UMivale
                motivo = f"Adjunto ilegible ({', '.join(correo.adjuntos_ilegibles)}): no se sabe el trámite"
            return Propuesta(correo, None, None, 0.0, [motivo], True)

        confianza = (p1 / (p1 + p2)) * min(1.0, p1 / PUNTOS_SUFICIENTES)
        motivos: list[str] = []
        dudoso = False

        if p1 < PUNTOS_SUFICIENTES:
            dudoso = True
            if correo.adjuntos_ilegibles:
                motivos.append(f"Adjunto ilegible ({', '.join(correo.adjuntos_ilegibles)}) y poca información")
            else:
                motivos.append("Poca información para decidir")
        if p2 > 0 and p2 >= MARGEN_CONTRADICCION * p1:
            dudoso = True
            motivos.append(f"Señales contradictorias: también podría ser «{segunda.value}»")

        # Texto y adjunto por separado: si apuntan a categorías distintas, es dudoso.
        del_texto = self._mejor(self._puntuar({"t": (f"{asunto} {cuerpo}", 1)}))
        del_adjunto = self._mejor(self._puntuar({"a": (f"{adjuntos} {contenido}", 1)}))
        if del_texto and del_adjunto and del_texto != del_adjunto:
            dudoso = True
            motivos.append(f"El texto apunta a «{del_texto.value}» y el adjunto a «{del_adjunto.value}»")

        texto_correo = f"{asunto} {cuerpo} {adjuntos}"
        destino, necesita_dt = self._destino(primera, remitente, texto_correo, contenido)
        # Regla 5 de la muestra de UMivale (LEEME.md): un remitente fuera del listado
        # es dudoso si el destino sería una DT; si va a una dirección central, no.
        if necesita_dt and destino is None:
            dudoso = True
            if remitente is None:
                motivos.append("Remitente no encontrado en el listado: no sabemos su DT")
            else:
                motivos.append("El remitente no tiene DT asignada en el listado")
        elif remitente is None:
            motivos.append("Remitente fuera del listado (no hace falta: va a una dirección central)")

        if primera is Categoria.NO_RELEVANTE:
            dudoso = True
            motivos.append("Posible no relevante: nunca se archiva sin que lo revise una persona")

        if confianza < self.umbral and not dudoso:
            dudoso = True
            motivos.append(f"Confianza baja ({confianza:.0%})")

        mejores = sorted(pistas[primera], key=lambda p: p.puntos, reverse=True)[:3]
        motivos.append("Pistas: " + ", ".join(f"«{p.frase}» ({p.campo})" for p in mejores))

        total = sum(self._total(pistas[c]) for c in Categoria)
        alternativas = [
            Opcion(c, self._destino(c, remitente, texto_correo, contenido)[0], round(self._total(pistas[c]) / total, 2))
            for c in ordenadas[:3] if self._total(pistas[c]) > 0
        ]
        return Propuesta(correo, primera, destino, round(confianza, 2), motivos, dudoso, alternativas)

    def clasificar_todos(self, correos: list[Correo]) -> list[Propuesta]:
        propuestas = [self.clasificar(c) for c in correos]
        return self._aplicar_conversaciones(propuestas)

    @staticmethod
    def _aplicar_conversaciones(propuestas: list[Propuesta]) -> list[Propuesta]:
        """R5 · Regla 6 de UMivale: una respuesta va al mismo destino que el correo original.

        Usa la cabecera In-Reply-To del .eml. Si el original no está entre los correos
        cargados, la respuesta se clasifica por su contenido, como cualquier otra.
        """
        por_id = {p.correo.message_id: p for p in propuestas if p.correo.message_id}
        resultado = []
        for p in propuestas:
            original = por_id.get(p.correo.en_respuesta_a)
            # Seguir la cadena hasta el primer correo (respuesta de una respuesta).
            vistos = set()
            while original and original.correo.en_respuesta_a in por_id and original.correo.message_id not in vistos:
                vistos.add(original.correo.message_id)
                original = por_id[original.correo.en_respuesta_a]
            if original is None or original is p:
                resultado.append(p)
                continue
            motivos = [f"Responde al correo {original.correo.id}: va al mismo destino que el original"]
            if original.dudoso:
                motivos.append(f"El original ({original.correo.id}) también es dudoso")
            resultado.append(Propuesta(p.correo, original.categoria, original.destino, original.confianza,
                                       motivos + original.motivos[-1:], original.dudoso, original.alternativas))
        return resultado
