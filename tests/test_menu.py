"""Pruebas de reclasificar correos: dudoso -> válido, válido -> dudoso y deshacer,
tanto en la lógica (revision.py) como recorriendo el menú de la terminal."""
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from menu import MenuRevision  # noqa: E402
from modelo import DIR_PRESTACIONES, Categoria, Correo, Destino, Opcion, Propuesta  # noqa: E402
from revision import Bandeja, RegistroDecisiones  # noqa: E402


def propuesta(id_, fecha, dudoso=True):
    c = Correo(id_, fecha, f"r{id_}@x.es", f"Asunto {id_}", "texto")
    dt = Destino("DT Valencia", es_delegacion=True)
    return Propuesta(c, Categoria.BAJAS, dt, 0.5, ["motivo"], dudoso,
                     alternativas=[Opcion(Categoria.BAJAS, dt, 0.5),
                                   Opcion(Categoria.PRESTACIONES, DIR_PRESTACIONES, 0.4)])


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.registro = RegistroDecisiones(Path(self.tmp.name) / "decisiones.json")
        self.dudoso = propuesta("1", "2026-11-16 08:00")
        self.valido = propuesta("2", "2026-11-16 09:00", dudoso=False)
        self.bandeja = Bandeja([self.dudoso, self.valido], self.registro)

    def tearDown(self):
        self.tmp.cleanup()


class TestReclasificar(Base):
    def test_dudoso_pasa_a_valido_con_la_propuesta(self):
        d = self.registro.validar_propuesta(self.dudoso, "ana")
        self.assertTrue(d.es_valido and d.acepto_la_propuesta)
        self.assertEqual(self.bandeja.pendientes(), [])
        self.assertEqual(self.bandeja.estado(self.dudoso), "Validado")

    def test_lo_que_no_es_dudoso_es_valido_directamente(self):
        self.assertEqual(self.bandeja.estado(self.valido), "Válido")
        self.assertTrue(self.bandeja.es_valido(self.valido))
        self.assertFalse(self.bandeja.es_valido(self.dudoso))

    def test_los_validos_quedan_decididos_en_el_json_desde_el_principio(self):
        reabierto = RegistroDecisiones(self.registro.ruta)  # leído del archivo
        d = reabierto.decision_de(self.valido)
        self.assertIsNotNone(d)
        self.assertTrue(d.es_valido and d.es_automatica)
        self.assertEqual(d.destino_final, "DT Valencia")
        self.assertIsNone(reabierto.decision_de(self.dudoso))  # los dudosos los decide una persona

    def test_lo_decidido_por_una_persona_no_se_pisa(self):
        self.registro.validar_propuesta(self.dudoso, "ana")
        Bandeja([self.dudoso, self.valido], self.registro)  # volver a abrir
        self.assertEqual(self.registro.decision_de(self.dudoso).decidido_por, "ana")

    def test_un_valido_automatico_no_se_puede_deshacer(self):
        self.assertFalse(self.registro.deshacer(self.valido))
        self.assertTrue(self.registro.decision_de(self.valido).es_automatica)

    def test_valido_pasa_a_dudoso_y_entra_en_la_bandeja(self):
        self.registro.marcar_dudoso(self.valido, "ana")
        self.assertEqual([p.correo.id for p in self.bandeja.pendientes()], ["1", "2"])
        self.assertEqual(self.bandeja.estado(self.valido), "Devuelto a dudoso")

    def test_un_valido_solo_se_puede_pasar_a_dudoso(self):
        self.assertFalse(self.bandeja.se_puede_decidir(self.valido))
        self.assertTrue(self.bandeja.se_puede_decidir(self.dudoso))
        self.registro.marcar_dudoso(self.valido, "ana")
        self.assertTrue(self.bandeja.se_puede_decidir(self.valido))  # devuelto: ya es un dudoso más

    def test_deshacer_vuelve_a_lo_que_propuso_el_sistema(self):
        self.registro.validar_propuesta(self.dudoso, "ana")
        self.assertTrue(self.registro.deshacer(self.dudoso))
        self.assertFalse(self.registro.deshacer(self.dudoso))
        self.assertEqual(self.bandeja.estado(self.dudoso), "Dudoso")

    def test_deshacer_un_devuelto_vuelve_a_valido_en_el_json(self):
        self.registro.marcar_dudoso(self.valido, "ana")
        self.assertTrue(self.registro.deshacer(self.valido))
        reabierto = RegistroDecisiones(self.registro.ruta)
        self.assertTrue(reabierto.decision_de(self.valido).es_automatica)
        self.assertEqual(self.bandeja.estado(self.valido), "Válido")

    def test_se_guarda_y_se_lee_el_estado(self):
        self.registro.marcar_dudoso(self.valido, "ana")
        reabierto = RegistroDecisiones(self.registro.ruta)
        self.assertFalse(reabierto.decision_de(self.valido).es_valido)

    def test_registros_antiguos_sin_estado_son_validos(self):
        self.registro.ruta.write_text('[{"clave_correo": "1|r1@x.es|2026-11-16 08:00", "id_correo": "1", '
                                      '"remitente": "r1@x.es", "asunto": "A", "propuesta_categoria": "", '
                                      '"propuesta_destino": "", "categoria_final": "No relevante", '
                                      '"destino_final": "Archivo (tras revisión)", "decidido_por": "ana", '
                                      '"fecha_decision": "2026-12-01T10:00:00"}]', encoding="utf-8")
        reabierto = RegistroDecisiones(self.registro.ruta)
        self.assertTrue(reabierto.decision_de(self.dudoso).es_valido)


class TestMenu(Base):
    def ejecutar(self, respuestas):
        respuestas = iter(respuestas)

        def entrada(_texto):
            try:
                return next(respuestas)
            except StopIteration:
                raise EOFError from None

        salida = []
        menu = MenuRevision([self.dudoso, self.valido], self.registro, entrada=entrada, salida=salida.append)
        menu.usuario = "ana"
        menu.ejecutar()
        return "\n".join(salida)

    def test_bandeja_aceptar_como_valido(self):
        self.ejecutar(["1", "a", "0"])
        self.assertTrue(self.registro.decision_de(self.dudoso).es_valido)

    def test_bandeja_elegir_otra_opcion(self):
        self.ejecutar(["1", "1", "0"])
        self.assertEqual(self.registro.decision_de(self.dudoso).destino_final, "Dir. Prestaciones")

    def test_buscar_y_pasar_a_dudoso_y_deshacer(self):
        self.ejecutar(["5", "2", "d", "v", "0"])
        self.assertFalse(self.registro.decision_de(self.valido).es_valido)
        self.ejecutar(["5", "2", "x", "v", "0"])
        self.assertTrue(self.registro.decision_de(self.valido).es_automatica)  # vuelve a válido

    def test_categoria_a_mano(self):
        self.ejecutar(["1", "c", "5", "2", "0"])  # Reclamaciones -> 2.º destino de la lista
        d = self.registro.decision_de(self.dudoso)
        self.assertEqual(d.categoria_final, Categoria.RECLAMACIONES.value)
        self.assertEqual(d.destino_final, "Dir. Médica - Hospital")

    def test_fin_de_entrada_no_rompe(self):
        texto = self.ejecutar([])
        self.assertIn("Revisión de correos", texto)


if __name__ == "__main__":
    unittest.main()
