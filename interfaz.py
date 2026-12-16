"""Ventana de escritorio (Tkinter) para ver las propuestas del clasificador.

La interfaz solo muestra: toda la lógica está en clasificador.py, para poder
reutilizarla en P2 aunque cambie la forma de presentarla.

Diseño: cabecera, tarjetas con el resumen, buscador y filtro, la tabla a la
izquierda y, a la derecha, el detalle del correo seleccionado con el panel para
decidir los dudosos (Sprint 2: bandeja de revisión y registro de decisiones).
"""
from __future__ import annotations

import getpass
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import adjuntos as lector_adjuntos
from carga import ErrorDeCarga, cargar_delegaciones, cargar_muestra
from clasificador import ClasificadorPorReglas
from evaluacion import resumir
from modelo import (ARCHIVO, DIR_ATENCION_CLIENTE, DIR_INFRAESTRUCTURAS, DIR_JURIDICA, DIR_ORGANIZACION,
                    DIR_PRESTACIONES, DIR_TECNOLOGIA, DM_CONCIERTOS, DM_ESPECIALISTAS, DM_HOSPITAL, DM_SECUELAS,
                    Categoria, Propuesta, Remitente, normalizar)
from revision import Bandeja, RegistroDecisiones

# ---------- colores y tipografía ----------
FONDO = "#F4F6FA"
TARJETA = "#FFFFFF"
TEXTO = "#1F2937"
SECUNDARIO = "#6B7280"
BORDE = "#E5E7EB"
CABECERA = "#FFFFFF"
AZUL = "#0B4A8B"           # azul UMivale
AZUL_OSCURO = "#083A6E"
ACENTO = "#E7343F"         # rojo UMivale
ACENTO_OSCURO = "#C21F2A"
NARANJA = "#F28C00"
DUDOSO = "#FFF7E0"
DUDOSO_TEXTO = "#92400E"
OK_TEXTO = "#166534"
ERROR_TEXTO = "#B91C1C"
SELECCION = "#DBEAFE"
FUENTE = "Segoe UI"
CARPETA_ASSETS = Path(__file__).resolve().parent / "assets"
DESTINOS_CENTRALES = [DIR_PRESTACIONES, DM_HOSPITAL, DM_ESPECIALISTAS, DM_CONCIERTOS, DM_SECUELAS,
                      DIR_ATENCION_CLIENTE, DIR_JURIDICA, DIR_INFRAESTRUCTURAS, DIR_ORGANIZACION,
                      DIR_TECNOLOGIA, ARCHIVO]

COLUMNAS = [
    ("id", "#", 44, False),
    ("remitente", "Remitente", 210, True),
    ("asunto", "Asunto", 260, True),
    ("categoria", "Categoría", 200, True),
    ("destino", "Destino", 190, True),
    ("confianza", "Confianza", 84, False),
    ("estado", "Estado", 130, False),
]

BANDEJA = "Bandeja de revisión (pendientes)"
FILTROS = [BANDEJA, "Todos los correos", "Solo dudosos", "Solo válidos", "Ya decididos",
           "No coinciden con la respuesta"]


def filtrar(propuestas: list[Propuesta], texto: str, filtro: str, decidida=lambda p: False) -> list[int]:
    """Índices de las propuestas que cumplen la búsqueda y el filtro elegidos.

    La bandeja no se filtra aquí: la ordena la clase Bandeja (por antigüedad).
    """
    buscado = normalizar(texto)
    indices = []
    for i, p in enumerate(propuestas):
        if filtro == "Solo dudosos" and not p.dudoso:
            continue
        if filtro == "Solo válidos" and p.dudoso:
            continue
        if filtro == "Ya decididos" and not decidida(p):
            continue
        if filtro == "No coinciden con la respuesta" and p.acierta() is not False:
            continue
        if buscado:
            campos = [p.correo.remitente, p.correo.asunto, p.correo.cuerpo,
                      p.categoria.value if p.categoria else "", p.destino.nombre if p.destino else ""]
            if not any(buscado in normalizar(c) for c in campos):
                continue
        indices.append(i)
    return indices


class VentanaPrincipal(tk.Tk):
    def __init__(self, rutas_correos: list[Path] | Path | None = None, ruta_delegaciones: Path | None = None,
                 ruta_decisiones: Path | None = None):
        super().__init__()
        self.title("UMivale · Clasificación de correos")
        self._ajustar_a_la_pantalla()
        self.configure(background=FONDO)
        self._imagenes: list[tk.PhotoImage] = []  # Tkinter necesita guardar la referencia
        icono = self._cargar_imagen("icono.png")
        if icono:
            self.iconphoto(True, icono)

        if isinstance(rutas_correos, (str, Path)):
            rutas_correos = [Path(rutas_correos)]
        self.rutas_correos: list[Path] = list(rutas_correos or [])
        self.ruta_delegaciones = ruta_delegaciones  # None: se usa el listado que venga con los correos
        self.origen_correos = ""
        self.origen_remitentes = ""
        self.propuestas: list[Propuesta] = []
        self.remitentes: dict[str, Remitente] = {}
        ruta_decisiones = Path(ruta_decisiones or Path(__file__).resolve().parent / "datos" / "decisiones.json")
        try:
            self.registro = RegistroDecisiones(ruta_decisiones)
        except ValueError as e:
            # Registro dañado: no lo tocamos y empezamos uno nuevo al lado.
            messagebox.showerror("Registro de decisiones", f"{e}\nSe usará un registro nuevo.")
            self.registro = RegistroDecisiones(ruta_decisiones.with_name(ruta_decisiones.stem + "_nuevo.json"))
        self.bandeja = Bandeja([], self.registro)

        self._crear_estilos()
        self._crear_cabecera()
        self._crear_tarjetas()
        self._crear_barra_filtros()
        self._crear_cuerpo()
        self._crear_barra_estado()

        if self.rutas_correos:
            self.clasificar()

    # ---------- estilos ----------

    def _ajustar_a_la_pantalla(self) -> None:
        """Que quepa en cualquier pantalla, también en un portátil con el escalado de Windows."""
        ancho, alto = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(1320, ancho - 40), min(760, alto - 80)  # deja sitio a la barra de tareas
        self.geometry(f"{w}x{h}+{max(0, (ancho - w) // 2)}+{max(0, (alto - h) // 3)}")
        self.minsize(min(900, w), min(540, h))
        try:
            self.state("zoomed")  # en Windows se abre maximizada
        except tk.TclError:
            pass  # en otros sistemas no existe «zoomed»: se queda con el tamaño calculado

    def _crear_estilos(self) -> None:
        estilo = ttk.Style(self)
        estilo.theme_use("clam")
        estilo.configure(".", font=(FUENTE, 10), background=FONDO, foreground=TEXTO)
        estilo.configure("TFrame", background=FONDO)
        estilo.configure("Cabecera.TFrame", background=CABECERA)
        estilo.configure("Titulo.TLabel", background=CABECERA, foreground=AZUL, font=(FUENTE, 17, "bold"))
        estilo.configure("Subtitulo.TLabel", background=CABECERA, foreground=SECUNDARIO, font=(FUENTE, 10))
        estilo.configure("Logo.TLabel", background=CABECERA)
        estilo.configure("Tarjeta.TFrame", background=TARJETA)
        estilo.configure("TarjetaTitulo.TLabel", background=TARJETA, foreground=SECUNDARIO, font=(FUENTE, 9))
        estilo.configure("TarjetaNumero.TLabel", background=TARJETA, foreground=TEXTO, font=(FUENTE, 22, "bold"))
        estilo.configure("TarjetaDetalle.TLabel", background=TARJETA, foreground=SECUNDARIO, font=(FUENTE, 9))
        estilo.configure("Secundario.TLabel", background=FONDO, foreground=SECUNDARIO, font=(FUENTE, 9))
        estilo.configure("Tarjeta.TRadiobutton", background=TARJETA, foreground=TEXTO, font=(FUENTE, 10))
        estilo.map("Tarjeta.TRadiobutton", background=[("active", TARJETA)])

        estilo.configure("Acento.TButton", background=ACENTO, foreground="white", borderwidth=0,
                         focusthickness=0, padding=(14, 7), font=(FUENTE, 10, "bold"))
        estilo.map("Acento.TButton", background=[("active", ACENTO_OSCURO), ("pressed", ACENTO_OSCURO)])
        estilo.configure("Claro.TButton", background=AZUL, foreground="white", borderwidth=0,
                         focusthickness=0, padding=(12, 7))
        estilo.map("Claro.TButton", background=[("active", AZUL_OSCURO), ("pressed", AZUL_OSCURO)])

        estilo.configure("TEntry", fieldbackground=TARJETA, bordercolor=BORDE, lightcolor=BORDE,
                         darkcolor=BORDE, padding=6)
        estilo.configure("TCombobox", fieldbackground=TARJETA, background=TARJETA, bordercolor=BORDE,
                         lightcolor=BORDE, darkcolor=BORDE, padding=5, arrowsize=14)
        estilo.map("TCombobox", fieldbackground=[("readonly", TARJETA)])

        estilo.configure("Treeview", background=TARJETA, fieldbackground=TARJETA, foreground=TEXTO,
                         rowheight=32, borderwidth=0, font=(FUENTE, 10))
        estilo.configure("Treeview.Heading", background="#EEF1F6", foreground=SECUNDARIO,
                         font=(FUENTE, 9, "bold"), relief="flat", padding=(8, 8), borderwidth=0)
        estilo.map("Treeview.Heading", background=[("active", "#E2E8F0")])
        estilo.map("Treeview", background=[("selected", SELECCION)], foreground=[("selected", TEXTO)])

    def _cargar_imagen(self, nombre: str) -> tk.PhotoImage | None:
        """Carga una imagen de la carpeta assets; si falta, la ventana funciona igual."""
        try:
            imagen = tk.PhotoImage(file=str(CARPETA_ASSETS / nombre))
        except tk.TclError:
            return None
        self._imagenes.append(imagen)
        return imagen

    # ---------- construcción de la ventana ----------

    def _crear_cabecera(self) -> None:
        cabecera = ttk.Frame(self, style="Cabecera.TFrame", padding=(24, 12))
        cabecera.pack(fill="x")
        logo = self._cargar_imagen("logo.png")
        if logo:
            ttk.Label(cabecera, image=logo, style="Logo.TLabel").pack(side="left")
            tk.Frame(cabecera, width=1, height=44, background=BORDE).pack(side="left", padx=18)
        textos = ttk.Frame(cabecera, style="Cabecera.TFrame")
        textos.pack(side="left")
        ttk.Label(textos, text="Clasificación de correos", style="Titulo.TLabel").pack(anchor="w")

        botones = ttk.Frame(cabecera, style="Cabecera.TFrame")
        botones.pack(side="right")
        ttk.Button(botones, text="Cargar correos", style="Claro.TButton",
                   command=self._elegir_correos).pack(side="left", padx=4)
        ttk.Button(botones, text="Cargar carpeta", style="Claro.TButton",
                   command=self._elegir_carpeta).pack(side="left", padx=4)
        ttk.Button(botones, text="Cargar delegaciones", style="Claro.TButton",
                   command=self._elegir_delegaciones).pack(side="left", padx=4)
        ttk.Button(botones, text="Recargar", style="Acento.TButton",
                   command=self.clasificar).pack(side="left", padx=(4, 0))
        # Franja con los colores de la marca bajo la cabecera
        franja = tk.Frame(self, height=4, background=FONDO)
        franja.pack(fill="x")
        for columna, (color, peso) in enumerate(((ACENTO, 2), (AZUL, 5), (NARANJA, 1))):
            franja.columnconfigure(columna, weight=peso)
            tk.Frame(franja, height=4, background=color).grid(row=0, column=columna, sticky="ew")

    def _crear_tarjetas(self) -> None:
        fila = ttk.Frame(self, padding=(24, 18, 24, 6))
        fila.pack(fill="x")
        self.tarjetas: dict[str, tuple[ttk.Label, ttk.Label]] = {}
        datos = [("total", "Correos cargados"), ("dudosos", "Dudosos"),
                 ("pendientes", "Pendientes de revisar"), ("coinciden", "Coinciden con la respuesta")]
        for columna, (clave, titulo) in enumerate(datos):
            fila.columnconfigure(columna, weight=1, uniform="tarjetas")
            tarjeta = ttk.Frame(fila, style="Tarjeta.TFrame", padding=(16, 12))
            tarjeta.grid(row=0, column=columna, sticky="nsew", padx=(0 if columna == 0 else 12, 0))
            ttk.Label(tarjeta, text=titulo.upper(), style="TarjetaTitulo.TLabel").pack(anchor="w")
            numero = ttk.Label(tarjeta, text="—", style="TarjetaNumero.TLabel")
            numero.pack(anchor="w", pady=(2, 0))
            detalle = ttk.Label(tarjeta, text="", style="TarjetaDetalle.TLabel")
            detalle.pack(anchor="w")
            self.tarjetas[clave] = (numero, detalle)
        self.fila_tarjetas = fila
        self._tarjetas_compactas = False
        self.bind("<Configure>", self._compactar_si_hace_falta, add="+")

    def _compactar_si_hace_falta(self, evento=None) -> None:
        """En pantallas bajas (portátiles) se quita la línea pequeña de las tarjetas para ganar sitio."""
        if evento is not None and evento.widget is not self:
            return
        compactas = self.winfo_height() < 720
        if compactas == self._tarjetas_compactas:
            return
        self._tarjetas_compactas = compactas
        self.fila_tarjetas.configure(padding=(24, 8 if compactas else 18, 24, 4 if compactas else 6))
        for _numero, detalle in self.tarjetas.values():
            if compactas:
                detalle.pack_forget()
            else:
                detalle.pack(anchor="w")

    def _crear_barra_filtros(self) -> None:
        barra = ttk.Frame(self, padding=(24, 10))
        barra.pack(fill="x")
        ttk.Label(barra, text="Buscar", style="Secundario.TLabel").pack(side="left", padx=(0, 6))
        self.busqueda = tk.StringVar()
        self.busqueda.trace_add("write", lambda *_: self._rellenar_tabla())
        ttk.Entry(barra, textvariable=self.busqueda, width=36).pack(side="left")
        ttk.Label(barra, text="Mostrar", style="Secundario.TLabel").pack(side="left", padx=(18, 6))
        self.filtro = tk.StringVar(value=FILTROS[0])
        combo = ttk.Combobox(barra, textvariable=self.filtro, values=FILTROS, state="readonly", width=28)
        combo.pack(side="left")
        combo.bind("<<ComboboxSelected>>", lambda _e: self._rellenar_tabla())
        self.etiqueta_archivos = ttk.Label(barra, text="", style="Secundario.TLabel")
        self.etiqueta_archivos.pack(side="right")
        self._actualizar_etiqueta_archivos()

    def _crear_cuerpo(self) -> None:
        paneles = ttk.PanedWindow(self, orient="horizontal")
        paneles.pack(fill="both", expand=True, padx=24, pady=(0, 8))

        # Tabla
        marco_tabla = ttk.Frame(paneles, style="Tarjeta.TFrame", padding=1)
        self.tabla = ttk.Treeview(marco_tabla, columns=[c[0] for c in COLUMNAS], show="headings",
                                  selectmode="browse")
        for clave, titulo, ancho, estirar in COLUMNAS:
            self.tabla.heading(clave, text=titulo, anchor="w")
            self.tabla.column(clave, width=ancho, minwidth=40, stretch=estirar, anchor="w")
        self.tabla.tag_configure("par", background=TARJETA)
        self.tabla.tag_configure("impar", background="#F9FAFB")
        self.tabla.tag_configure("dudoso", background=DUDOSO, foreground=DUDOSO_TEXTO)
        self.tabla.tag_configure("no_coincide", foreground=ERROR_TEXTO)
        self.tabla.tag_configure("decidido", foreground=OK_TEXTO)
        barra_v = ttk.Scrollbar(marco_tabla, orient="vertical", command=self.tabla.yview)
        self.tabla.configure(yscrollcommand=barra_v.set)
        self.tabla.pack(side="left", fill="both", expand=True)
        barra_v.pack(side="right", fill="y")
        self.tabla.bind("<<TreeviewSelect>>", self._mostrar_detalle)
        paneles.add(marco_tabla, weight=3)

        # Detalle
        marco_detalle = ttk.Frame(paneles, style="Tarjeta.TFrame", padding=(18, 14))
        ttk.Label(marco_detalle, text="DETALLE DEL CORREO", style="TarjetaTitulo.TLabel").pack(anchor="w")
        # El panel de decisión va abajo y se coloca antes que el texto, para que siempre tenga sitio;
        # el texto del correo ocupa lo que quede y se desplaza con su barra.
        self._crear_panel_decision(marco_detalle)
        self.marco_texto = ttk.Frame(marco_detalle, style="Tarjeta.TFrame")
        self.marco_texto.pack(fill="both", expand=True)
        self.detalle = tk.Text(self.marco_texto, wrap="word", relief="flat", borderwidth=0, highlightthickness=0,
                               background=TARJETA, foreground=TEXTO, font=(FUENTE, 10), padx=0, pady=8,
                               cursor="arrow", state="disabled", height=1)
        barra_detalle = ttk.Scrollbar(self.marco_texto, orient="vertical", command=self.detalle.yview)
        self.detalle.configure(yscrollcommand=barra_detalle.set)
        barra_detalle.pack(side="right", fill="y")
        self.detalle.pack(side="left", fill="both", expand=True)
        self.detalle.tag_configure("asunto", font=(FUENTE, 13, "bold"), spacing3=4)
        self.detalle.tag_configure("dato", foreground=SECUNDARIO, font=(FUENTE, 9))
        self.detalle.tag_configure("seccion", font=(FUENTE, 9, "bold"), foreground=SECUNDARIO, spacing1=12)
        self.detalle.tag_configure("cuerpo", lmargin1=0, spacing1=6, spacing3=6)
        self.detalle.tag_configure("propuesta", font=(FUENTE, 11, "bold"))
        self.detalle.tag_configure("dudoso", foreground=DUDOSO_TEXTO, font=(FUENTE, 10, "bold"))
        self.detalle.tag_configure("repartir", foreground=OK_TEXTO, font=(FUENTE, 10, "bold"))
        self.detalle.tag_configure("motivo", lmargin1=8, lmargin2=20, spacing1=2)
        paneles.add(marco_detalle, weight=2)
        self._escribir_detalle([("Selecciona un correo de la tabla para ver por qué se propone lo que se propone.",
                                 "dato")])

    def _crear_panel_decision(self, padre: ttk.Frame) -> None:
        """Panel para decidir un correo: validarlo, pasarlo a dudoso o deshacer lo decidido."""
        self.marco_decision = ttk.Frame(padre, style="Tarjeta.TFrame", padding=(0, 8, 0, 0))
        tk.Frame(self.marco_decision, height=1, background=BORDE).pack(fill="x", pady=(0, 8))
        ttk.Label(self.marco_decision, text="DECISIÓN", style="TarjetaTitulo.TLabel").pack(anchor="w")
        self.opcion = tk.StringVar()
        self.marco_opciones = ttk.Frame(self.marco_decision, style="Tarjeta.TFrame")
        self.marco_opciones.pack(fill="x", pady=(4, 6))

        campos = self.campos_decision = ttk.Frame(self.marco_decision, style="Tarjeta.TFrame")
        campos.pack(fill="x")
        campos.columnconfigure(1, weight=1)
        self.categoria_final = tk.StringVar()
        self.destino_final = tk.StringVar()
        try:
            usuario = getpass.getuser()
        except Exception:  # en algunos sistemas no se puede saber el usuario
            usuario = ""
        self.quien_decide = tk.StringVar(value=usuario)
        ttk.Label(campos, text="Categoría", style="TarjetaDetalle.TLabel").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Combobox(campos, textvariable=self.categoria_final, values=[c.value for c in Categoria],
                     state="readonly").grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=2)
        ttk.Label(campos, text="Destino", style="TarjetaDetalle.TLabel").grid(row=1, column=0, sticky="w", pady=2)
        self.combo_destino = ttk.Combobox(campos, textvariable=self.destino_final)
        self.combo_destino.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=2)
        ttk.Label(campos, text="Decide", style="TarjetaDetalle.TLabel").grid(row=2, column=0, sticky="w", pady=2)
        ttk.Entry(campos, textvariable=self.quien_decide).grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=2)
        self.aviso_valido = ttk.Label(self.marco_decision, style="TarjetaDetalle.TLabel", wraplength=420,
                                      text="Válido: se guarda en válidos directamente. "
                                           "Solo se puede pasar a dudoso.")
        botones = self.botones_decision = ttk.Frame(self.marco_decision, style="Tarjeta.TFrame")
        botones.pack(fill="x", pady=(8, 0))
        self.boton_validar = ttk.Button(botones, text="Guardar como válido", style="Acento.TButton",
                                        command=self._guardar_decision)
        self.boton_validar.pack(side="right")
        self.boton_dudoso = ttk.Button(botones, text="Pasar a dudoso", style="Claro.TButton",
                                       command=self._pasar_a_dudoso)
        self.boton_deshacer = ttk.Button(botones, text="Deshacer decisión", style="Claro.TButton",
                                         command=self._deshacer_decision)

    def _crear_barra_estado(self) -> None:
        self.estado = ttk.Label(self, text="Carga los correos y el listado de delegaciones.",
                                style="Secundario.TLabel", padding=(24, 0, 24, 12))
        self.estado.pack(fill="x")

    # ---------- acciones ----------

    def _elegir_correos(self) -> None:
        """Uno o varios .eml, el .zip de la muestra o un CSV/JSON (con Ctrl o Mayús se eligen varios)."""
        rutas = filedialog.askopenfilenames(
            title="Elige uno o varios correos, o el .zip de la muestra",
            filetypes=[("Correos (.eml, .zip, .csv, .json)", "*.eml *.zip *.csv *.json"),
                       ("Correos .eml", "*.eml"), ("Muestra en .zip", "*.zip"), ("Todos", "*.*")])
        if rutas:
            self.rutas_correos = [Path(r) for r in rutas]
            self.clasificar()

    def _elegir_carpeta(self) -> None:
        """Una carpeta con correos .eml (también vale la carpeta de la muestra descomprimida)."""
        ruta = filedialog.askdirectory(title="Elige la carpeta con los correos .eml")
        if ruta:
            self.rutas_correos = [Path(ruta)]
            self.clasificar()

    def _elegir_delegaciones(self) -> None:
        ruta = filedialog.askopenfilename(title="Listado de delegaciones",
                                          filetypes=[("CSV o JSON", "*.csv *.json"), ("Todos", "*.*")])
        if ruta:
            self.ruta_delegaciones = Path(ruta)
            if self.rutas_correos:
                self.clasificar()
            else:
                self._actualizar_etiqueta_archivos()

    def _actualizar_etiqueta_archivos(self) -> None:
        correos = self.origen_correos or "—"
        remitentes = self.origen_remitentes or (self.ruta_delegaciones.name if self.ruta_delegaciones else "—")
        self.etiqueta_archivos.config(text=f"Correos: {correos}   ·   Remitentes: {remitentes}")

    def clasificar(self) -> None:
        if not self.rutas_correos:
            messagebox.showwarning("Faltan correos", "Carga primero los correos (uno o varios, una carpeta o el .zip).")
            return
        carpeta_datos = Path(__file__).resolve().parent / "datos"
        self.estado.config(text="Cargando correos y leyendo adjuntos… (la primera vez puede tardar un minuto)")
        self.config(cursor="watch")
        self.update_idletasks()
        try:
            muestra = cargar_muestra(self.rutas_correos)
            if self.ruta_delegaciones is not None:  # el listado elegido a mano manda
                remitentes = cargar_delegaciones(self.ruta_delegaciones)
                self.origen_remitentes = self.ruta_delegaciones.name
            elif muestra.remitentes is not None:     # el que viene con los correos
                remitentes = muestra.remitentes
                self.origen_remitentes = f"remitentes_dt.csv ({len(remitentes)})"
            else:
                remitentes = cargar_delegaciones(carpeta_datos / "delegaciones.csv")
                self.origen_remitentes = "delegaciones.csv (de prueba)"
        except ErrorDeCarga as e:
            messagebox.showerror("No se han podido cargar los datos", str(e))
            return
        finally:
            self.config(cursor="")
        correos = muestra.correos
        self.origen_correos = f"{muestra.origen} ({len(correos)} correos)"
        self._actualizar_etiqueta_archivos()
        self.remitentes = remitentes
        self.propuestas = ClasificadorPorReglas(remitentes).clasificar_todos(correos)
        self.bandeja = Bandeja(self.propuestas, self.registro)
        self._actualizar_tarjetas()
        self._rellenar_tabla()
        self.estado.config(text=f"{resumir(self.propuestas).texto()}   ·   {lector_adjuntos.estado()}")

    def _actualizar_tarjetas(self) -> None:
        r = resumir(self.propuestas)
        self.tarjetas["total"][0].config(text=str(r.total))
        self.tarjetas["total"][1].config(text=self.origen_correos or "")
        self.tarjetas["dudosos"][0].config(text=str(r.dudosos))
        self.tarjetas["dudosos"][1].config(text=f"{r.porcentaje_dudosos:.0%} del total · referencia 10–15 %")
        pendientes, desde = self.bandeja.cuantos_pendientes(), self.bandeja.pendiente_desde()
        self.tarjetas["pendientes"][0].config(text=str(pendientes))
        self.tarjetas["pendientes"][1].config(text=f"el más antiguo desde {desde}" if desde else "bandeja al día")
        if r.con_respuesta:
            self.tarjetas["coinciden"][0].config(text=f"{r.aciertos}/{r.con_respuesta}")
            self.tarjetas["coinciden"][1].config(text="validación con los datos de prueba")
        else:
            self.tarjetas["coinciden"][0].config(text="—")
            self.tarjetas["coinciden"][1].config(text="los correos no traen respuesta")

    def _rellenar_tabla(self) -> None:
        self.tabla.delete(*self.tabla.get_children())
        visibles = self._indices_visibles()
        for fila, indice in enumerate(visibles):
            p = self.propuestas[indice]
            decision = self.registro.decision_de(p)
            decidida = decision is not None and decision.es_valido and not decision.es_automatica
            pendiente = self.bandeja.es_pendiente(p)
            etiquetas = ["par" if fila % 2 == 0 else "impar"]
            if decidida or not pendiente:
                etiquetas.append("decidido")
            elif pendiente:
                etiquetas.append("dudoso")
            if p.acierta() is False:
                etiquetas.append("no_coincide")
            self.tabla.insert("", "end", iid=str(indice), tags=etiquetas, values=(
                p.correo.id,
                p.correo.remitente,
                p.correo.asunto or "(sin asunto)",
                p.categoria.value if p.categoria else "—",
                p.destino.nombre if p.destino else "—",
                f"{p.confianza:.0%}",
                "✓  Decidido" if decidida else ("●  Dudoso" if pendiente else "✓  Válido"),
            ))
        if self.propuestas:
            self.estado.config(text=f"Mostrando {len(visibles)} de {len(self.propuestas)} correos")
        self.marco_decision.pack_forget()

    def _indices_visibles(self) -> list[int]:
        # Decididos: los que alguien validó o devolvió, y los que el sistema dio por válidos.
        decidida = lambda p: self.registro.decision_de(p) is not None or self.bandeja.es_valido(p)  # noqa: E731
        if self.filtro.get() != BANDEJA:
            return filtrar(self.propuestas, self.busqueda.get(), self.filtro.get(), decidida)
        # Bandeja: el orden lo da la clase Bandeja (del más antiguo al más reciente).
        coinciden = set(filtrar(self.propuestas, self.busqueda.get(), "Todos los correos"))
        posicion = {id(p): i for i, p in enumerate(self.propuestas)}
        return [posicion[id(p)] for p in self.bandeja.pendientes() if posicion[id(p)] in coinciden]

    def _mostrar_detalle(self, _evento=None) -> None:
        seleccion = self.tabla.selection()
        if not seleccion:
            return
        p = self.propuestas[int(seleccion[0])]
        c = p.correo
        partes: list[tuple[str, str]] = [
            (f"{c.asunto or '(sin asunto)'}\n", "asunto"),
            (f"De {c.remitente}  ·  {c.fecha}\n", "dato"),
            (f"Adjuntos: {', '.join(c.adjuntos) or 'ninguno'}\n", "dato"),
            ("MENSAJE\n", "seccion"),
            (f"{c.cuerpo or '(sin texto)'}\n", "cuerpo"),
            *([("TEXTO LEÍDO DE LOS ADJUNTOS\n", "seccion"),
               (f"{c.texto_adjuntos[:400]}{'…' if len(c.texto_adjuntos) > 400 else ''}\n", "dato")]
              if c.texto_adjuntos else []),
            *([(f"No se han podido leer: {', '.join(c.adjuntos_ilegibles)}\n", "dudoso")]
              if c.adjuntos_ilegibles else []),
            ("PROPUESTA\n", "seccion"),
            (f"{p.categoria.value if p.categoria else 'Sin categoría'}  →  {p.destino or 'sin destino'}\n",
             "propuesta"),
            (f"{'Dudoso' if p.dudoso else 'Válido'}  ·  confianza {p.confianza:.0%}\n",
             "dudoso" if p.dudoso else "repartir"),
            ("POR QUÉ\n", "seccion"),
            *[(f"•  {m}\n", "motivo") for m in p.motivos],
        ]
        if len(p.alternativas) > 1:
            partes.append(("OPCIONES MÁS PROBABLES\n", "seccion"))
            partes += [(f"•  {o.categoria.value}  →  {o.destino or 'sin destino'}  ({o.porcentaje:.0%})\n",
                        "motivo") for o in p.alternativas]
        decision = self.registro.decision_de(p)
        if decision and not decision.es_valido:
            partes += [("DECISIÓN TOMADA\n", "seccion"),
                       (f"Devuelto a la bandeja por {decision.decidido_por} el "
                        f"{decision.fecha_decision.replace('T', ' a las ')}\n", "dudoso")]
        elif decision:
            partes += [
                ("DECISIÓN TOMADA\n", "seccion"),
                (f"{decision.categoria_final}  →  {decision.destino_final}\n", "propuesta"),
                (f"Por {decision.decidido_por} el {decision.fecha_decision.replace('T', ' a las ')}"
                 + ("  ·  guardado en el registro como válido\n" if decision.es_automatica else
                    f"{'  ·  aceptó la propuesta' if decision.acepto_la_propuesta else '  ·  cambió la propuesta'}\n"),
                 "dato"),
            ]
        if c.esperado:
            e = c.esperado
            coincide = {True: "coincide", False: "no coincide", None: ""}[p.acierta()]
            partes += [
                ("RESPUESTA CORRECTA (DATOS DE PRUEBA)\n", "seccion"),
                (f"{e.categoria.value if e.categoria else '—'}  →  {e.destino or '—'}"
                 f"{'  (dudoso)' if e.dudoso else ''}  ·  {coincide}\n", "dato"),
            ]
        self._escribir_detalle(partes)
        self._preparar_decision(p)

    def _preparar_decision(self, p: Propuesta) -> None:
        for hijo in self.marco_opciones.winfo_children():
            hijo.destroy()
        opciones = [(o.categoria.value, o.destino.nombre if o.destino else "") for o in p.alternativas]
        for numero, (categoria, destino) in enumerate(opciones):
            texto = f"{categoria}  →  {destino or 'elige destino'}"
            ttk.Radiobutton(self.marco_opciones, text=texto, value=str(numero), variable=self.opcion,
                            style="Tarjeta.TRadiobutton",
                            command=lambda c=categoria, d=destino: self._usar_opcion(c, d)).pack(anchor="w")
        destinos = [d.nombre for d in DESTINOS_CENTRALES]
        delegaciones = sorted({r.delegacion.nombre for r in self.remitentes.values() if r.delegacion})
        self.combo_destino.config(values=delegaciones + destinos)
        decision = self.registro.decision_de(p)
        if decision and decision.es_valido:
            self.opcion.set("")
            self._usar_opcion(decision.categoria_final, decision.destino_final)
        elif opciones:
            self.opcion.set("0")
            self._usar_opcion(*opciones[0])
        else:
            self.opcion.set("")
            self._usar_opcion("", "")
        # Un válido del sistema no se decide: solo se puede pasar a dudoso.
        editable = self.bandeja.se_puede_decidir(p)
        for widget in (self.marco_opciones, self.campos_decision, self.aviso_valido, self.boton_validar):
            widget.pack_forget()
        if editable:
            self.marco_opciones.pack(fill="x", pady=(4, 6), before=self.botones_decision)
            self.campos_decision.pack(fill="x", before=self.botones_decision)
            self.boton_validar.pack(side="right")
        else:
            self.aviso_valido.pack(anchor="w", pady=(4, 0), before=self.botones_decision)
        # Botones según el estado: un pendiente no se puede «pasar a dudoso», y sin decisión no hay nada que deshacer.
        self.boton_dudoso.pack_forget()
        self.boton_deshacer.pack_forget()
        if decision and editable:
            self.boton_deshacer.pack(side="left")
        if not self.bandeja.es_pendiente(p):
            self.boton_dudoso.pack(side="left", padx=(8 if decision else 0, 0))
        self.marco_decision.pack(side="bottom", fill="x", before=self.marco_texto)

    def _usar_opcion(self, categoria: str, destino: str) -> None:
        self.categoria_final.set(categoria)
        self.destino_final.set(destino)

    def _guardar_decision(self) -> None:
        seleccion = self.tabla.selection()
        if not seleccion:
            return
        p = self.propuestas[int(seleccion[0])]
        if not self.bandeja.se_puede_decidir(p):
            messagebox.showinfo("Correo válido", "Este correo ya es válido. Solo se puede pasar a dudoso.")
            return
        try:
            decision = self.registro.registrar(p, self.categoria_final.get(), self.destino_final.get(),
                                               self.quien_decide.get())
        except ValueError as e:
            messagebox.showwarning("Falta información", str(e))
            return
        except OSError as e:
            messagebox.showerror("No se ha podido guardar", str(e))
            return
        self._actualizar_tarjetas()
        self._rellenar_tabla()
        self.estado.config(text=f"Decisión guardada: correo {p.correo.id} → {decision.destino_final}. "
                                f"Quedan {self.bandeja.cuantos_pendientes()} pendientes.")
        siguiente = self.tabla.get_children()
        if siguiente and self.filtro.get() == BANDEJA:
            self.tabla.selection_set(siguiente[0])
            self._mostrar_detalle()
        else:
            self._escribir_detalle([("Decisión guardada.", "dato")])

    def _propuesta_seleccionada(self) -> Propuesta | None:
        seleccion = self.tabla.selection()
        return self.propuestas[int(seleccion[0])] if seleccion else None

    def _tras_cambio(self, p: Propuesta, mensaje: str) -> None:
        """Refresca todo y deja seleccionado el mismo correo si sigue en la tabla."""
        self._actualizar_tarjetas()
        self._rellenar_tabla()
        self.estado.config(text=f"{mensaje} Quedan {self.bandeja.cuantos_pendientes()} pendientes.")
        iid = str(self.propuestas.index(p))
        if self.tabla.exists(iid):
            self.tabla.selection_set(iid)
            self.tabla.see(iid)
            self._mostrar_detalle()
        else:
            self._escribir_detalle([(mensaje, "dato")])

    def _pasar_a_dudoso(self) -> None:
        p = self._propuesta_seleccionada()
        if p is None:
            return
        try:
            self.registro.marcar_dudoso(p, self.quien_decide.get())
        except ValueError as e:
            messagebox.showwarning("Falta información", str(e))
            return
        except OSError as e:
            messagebox.showerror("No se ha podido guardar", str(e))
            return
        self._tras_cambio(p, f"Correo {p.correo.id} devuelto a la bandeja de dudosos.")

    def _deshacer_decision(self) -> None:
        p = self._propuesta_seleccionada()
        if p is None:
            return
        try:
            self.registro.deshacer(p)
        except OSError as e:
            messagebox.showerror("No se ha podido guardar", str(e))
            return
        self._tras_cambio(p, f"Decisión del correo {p.correo.id} deshecha: vuelve a lo que propuso el sistema.")

    def _escribir_detalle(self, partes: list[tuple[str, str]]) -> None:
        self.detalle.config(state="normal")
        self.detalle.delete("1.0", "end")
        for texto, etiqueta in partes:
            self.detalle.insert("end", texto, etiqueta)
        self.detalle.config(state="disabled")
