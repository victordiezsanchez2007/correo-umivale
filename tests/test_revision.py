"""Pruebas de los criterios de aceptación de R2b (bandeja) y R6 (registro),
y de la carga de correos .eml.

Se ejecutan con:  python -m pytest   (o  python -m unittest discover -s tests)
"""
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from carga import ErrorDeCarga, cargar_correos  # noqa: E402
from modelo import Categoria, Correo, Propuesta  # noqa: E402
from revision import Bandeja, RegistroDecisiones  # noqa: E402


def propuesta(id_, fecha, dudoso=True):
    c = Correo(id_, fecha, f"r{id_}@x.es", f"Asunto {id_}", "")
    return Propuesta(c, Categoria.BAJAS, None, 0.5, ["motivo"], dudoso)


class TestBandeja(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ruta = Path(self.tmp.name) / "decisiones.json"
        self.propuestas = [propuesta("1", "2026-11-16 12:00"), propuesta("2", "2026-11-16 08:00"),
                           propuesta("3", "2026-11-16 10:00", dudoso=False), propuesta("4", "2026-11-17 09:00")]

    def tearDown(self):
        self.tmp.cleanup()

    def test_solo_dudosos_y_del_mas_antiguo_al_mas_reciente(self):
        bandeja = Bandeja(self.propuestas, RegistroDecisiones(self.ruta))
        self.assertEqual([p.correo.id for p in bandeja.pendientes()], ["2", "1", "4"])

    def test_cuantos_pendientes_y_desde_cuando(self):
        bandeja = Bandeja(self.propuestas, RegistroDecisiones(self.ruta))
        self.assertEqual(bandeja.cuantos_pendientes(), 3)
        self.assertEqual(bandeja.pendiente_desde(), "2026-11-16 08:00")

    def test_un_dudoso_decidido_sale_de_la_bandeja(self):
        registro = RegistroDecisiones(self.ruta)
        registro.registrar(self.propuestas[1], "Bajas por enfermedad o accidente", "Z08", "ana")
        self.assertEqual([p.correo.id for p in Bandeja(self.propuestas, registro).pendientes()], ["1", "4"])

    def test_bandeja_vacia(self):
        bandeja = Bandeja([], RegistroDecisiones(self.ruta))
        self.assertEqual(bandeja.cuantos_pendientes(), 0)
        self.assertIsNone(bandeja.pendiente_desde())


class TestRegistroDecisiones(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ruta = Path(self.tmp.name) / "decisiones.json"
        self.p = propuesta("7", "2026-11-16 12:00")

    def tearDown(self):
        self.tmp.cleanup()

    def test_guarda_todo_lo_que_pide_el_criterio(self):
        cuando = datetime(2026, 12, 3, 10, 30)
        d = RegistroDecisiones(self.ruta).registrar(self.p, "Prestaciones económicas", "Dir. Prestaciones",
                                                    "ana", cuando)
        self.assertEqual(d.categoria_final, "Prestaciones económicas")
        self.assertEqual(d.propuesta_categoria, "Bajas por enfermedad o accidente")
        self.assertEqual(d.decidido_por, "ana")
        self.assertEqual(d.fecha_decision, "2026-12-03T10:30:00")
        self.assertFalse(d.acepto_la_propuesta)

    def test_al_volver_a_abrir_la_decision_sigue_ahi(self):
        RegistroDecisiones(self.ruta).registrar(self.p, "Bajas por enfermedad o accidente", "Z08", "ana")
        reabierto = RegistroDecisiones(self.ruta)  # como si se cerrara y abriera la aplicación
        self.assertIsNotNone(reabierto.decision_de(self.p))
        self.assertEqual(Bandeja([self.p], reabierto).cuantos_pendientes(), 0)

    def test_el_archivo_es_json_legible(self):
        RegistroDecisiones(self.ruta).registrar(self.p, "Bajas por enfermedad o accidente", "Z08", "ana")
        datos = json.loads(self.ruta.read_text(encoding="utf-8"))
        self.assertEqual(datos[0]["destino_final"], "Z08")

    def test_faltan_datos(self):
        registro = RegistroDecisiones(self.ruta)
        with self.assertRaises(ValueError):
            registro.registrar(self.p, "", "Z08", "ana")
        with self.assertRaises(ValueError):
            registro.registrar(self.p, "Bajas por enfermedad o accidente", "Z08", "  ")
        self.assertFalse(self.ruta.exists())

    def test_registro_danado_da_un_error_claro(self):
        self.ruta.write_text("esto no es json", encoding="utf-8")
        with self.assertRaises(ValueError):
            RegistroDecisiones(self.ruta)


EML = """From: Ana <trabajador1@correo-ejemplo.es>
To: buzon@umivale.es
Subject: RE: Parte de baja
Date: Mon, 16 Nov 2026 08:05:00 +0100
Message-ID: <abc123@correo-ejemplo.es>
In-Reply-To: <xyz789@umivale.es>
MIME-Version: 1.0
Content-Type: multipart/mixed; boundary="LIMITE"

--LIMITE
Content-Type: text/plain; charset="utf-8"

Adjunto el parte de baja.
--LIMITE
Content-Type: application/pdf
Content-Disposition: attachment; filename="parte_baja.pdf"

JVBERi0=
--LIMITE--
"""


class TestCargaEml(unittest.TestCase):
    def test_lee_una_carpeta_de_eml(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "1.eml").write_text(EML, encoding="utf-8")
            [c] = cargar_correos(tmp)
        self.assertEqual(c.remitente, "trabajador1@correo-ejemplo.es")
        self.assertEqual(c.asunto, "RE: Parte de baja")
        self.assertEqual(c.fecha, "2026-11-16 08:05")
        self.assertIn("parte de baja", c.cuerpo)
        self.assertEqual(c.adjuntos, ["parte_baja.pdf"])
        self.assertEqual(c.message_id, "<abc123@correo-ejemplo.es>")
        self.assertEqual(c.en_respuesta_a, "<xyz789@umivale.es>")

    def test_carpeta_sin_eml(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ErrorDeCarga):
                cargar_correos(tmp)


if __name__ == "__main__":
    unittest.main()
