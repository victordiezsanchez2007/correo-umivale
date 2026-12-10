# Clasificador de correos · UMivale · Reto 1 · Sprint 2

Equipo 3 · Víctor Díez Sánchez, Carlos Polo, Alejandro Castro, Alejandro Ruiz Vélez y Joan Balbastre

Aplicación de escritorio (Python + Tkinter) que carga correos de ejemplo y propone,
para cada uno, la **categoría** y el **destino** con su motivo, o lo marca como
**dudoso** explicando por qué. Los dudosos van a una **bandeja de revisión**
donde una persona elige el destino final, y su decisión queda **guardada**.

- Sprint 1: **R1** (proponer categoría y destino) y **R2a** (detectar dudosos).
- Sprint 2: **R2b** (bandeja de revisión) y **R6** (registro de decisiones), carga
  de correos `.eml` y regla de UMivale para remitentes fuera del listado.

## Cómo ejecutarlo

Necesitáis Python 3.10 o superior. Tkinter viene incluido con Python en Windows y
macOS; en Linux puede que haya que instalarlo (`sudo apt install python3-tk`).

```bash
python main.py              # abre la ventana con los datos de ejemplo
python main.py --consola    # el mismo resultado, en la terminal
python main.py --correos otros.csv --delegaciones otras.csv
python main.py --correos reto_1.zip            # la muestra de UMivale tal cual
python main.py --correos C001.eml C002.eml     # algunos correos sueltos
python main.py --decisiones otro.json          # otro registro de decisiones
```

## Cargar la muestra de UMivale

En la ventana hay tres formas:

- **Cargar correos**: elige uno o varios `.eml` (con Ctrl o Mayús) o directamente el `.zip`.
- **Cargar carpeta**: la carpeta descomprimida de la muestra o su carpeta `correos/`.
- **Cargar delegaciones**: solo si quieres usar otro listado de remitentes.

Si junto a los correos están `remitentes_dt.csv`, `etiquetas.csv` y
`catalogo_destinos.csv` (como en la muestra), se usan solos: el listado de
remitentes, la respuesta correcta de cada correo y los nombres de los destinos.
Funciona aunque solo elijas algunos correos de la carpeta.

## Cómo se usa la bandeja

1. Al abrir, se ve la **bandeja de revisión**: los dudosos sin decidir, del más
   antiguo al más reciente. La tarjeta «Pendientes de revisar» dice cuántos hay
   y desde cuándo.
2. Al pinchar un dudoso, el panel de la derecha enseña el porqué y las 2 o 3
   opciones más probables. Elegir una rellena categoría y destino; también se
   pueden cambiar a mano.
3. «Guardar decisión» la apunta en `datos/decisiones.json` (quién y cuándo) y el
   correo sale de la bandeja. Al volver a abrir la aplicación, sigue fuera.
4. «Mostrar → Ya decididos» enseña lo que se ha decidido, incluidos los que el
   sistema da por válidos directamente.

## Leer el contenido de los adjuntos (opcional)

Sin esto la aplicación funciona, pero solo ve el **nombre** de los adjuntos. Con
esto lee el texto de los PDF y, con OCR, el de las fotos y los escaneos. Todo se
hace en vuestro ordenador: los documentos no se envían a ningún servicio.

1. `pip install -r requirements.txt` (pypdf, pytesseract y Pillow).
2. Para las fotos, instalar el programa **Tesseract** en Windows con el
   instalador de UB Mannheim (https://github.com/UB-Mannheim/tesseract/wiki).
   En la instalación, marcad el idioma **Spanish** (y **Catalan** si queréis).
   La aplicación lo encuentra sola en `C:\Program Files\Tesseract-OCR`.
3. Abrid la aplicación: la barra de abajo dice si puede leer PDF y fotos.

La primera vez que se carga la muestra tarda alrededor de un minuto (lee unas 40
fotos y escaneos). Lo leído se guarda en `datos/.cache_adjuntos.json` y las
siguientes veces tarda un par de segundos.

Pruebas (44 pruebas de los criterios de aceptación):

```bash
python -m pytest            # si tenéis pytest (pip install pytest)
python -m unittest discover -s tests   # sin instalar nada
```

## Qué hace cada archivo

| Archivo | Qué hace |
|---|---|
| `modelo.py` | Clases del dominio: `Correo`, `Remitente`, `Categoria`, `Destino`, `Propuesta`. Sin lógica. |
| `carga.py` | Lee los correos (`.eml` sueltos, carpeta, `.zip`, CSV o JSON), el listado de remitentes y las respuestas correctas de la muestra de UMivale, y da errores claros si falta algo. |
| `clasificador.py` | `ClasificadorPorReglas`: puntúa palabras clave, elige categoría y destino y detecta dudosos. |
| `adjuntos.py` | Lee el texto de los adjuntos: PDF con pypdf y fotos con OCR (Tesseract). Opcional. |
| `revision.py` | `Bandeja` (dudosos pendientes por antigüedad) y `RegistroDecisiones` (guarda y lee las decisiones en JSON). Sin Tkinter. |
| `evaluacion.py` | Resumen para validar: cuántos dudosos y cuántos coinciden con la respuesta correcta. |
| `interfaz.py` | La ventana: tarjetas con el resumen, buscador y filtro (todos, dudosos, válidos, no coinciden), tabla de resultados y panel con el detalle y el porqué de cada propuesta. Solo muestra. |
| `main.py` | Arranca la ventana o el modo consola. |
| `assets/` | Logo de la cabecera e icono de la ventana. Si faltan, la aplicación funciona igual. |
| `datos/` | 15 correos de prueba inventados (con su respuesta correcta) y el listado de delegaciones. |
| `tests/` | Pruebas de R1, R2a y de la carga de datos. |

## Cómo decide el clasificador

1. Busca palabras y frases de cada categoría en el asunto (peso 2), en el nombre
   del adjunto (peso 2) y en el cuerpo (peso 1). Las frases largas valen más
   («pago directo de la baja» pesa más que «baja»).
2. Gana la categoría con más puntos. La **confianza** baja si otra categoría le va
   cerca o si hay muy pocas pistas.
3. El **destino** sale de la categoría: la DT del remitente (según el listado) o
   una dirección central (Prestaciones, Médica, Atención al Cliente, Jurídica,
   Organización y Administración, Tecnología).
4. Si el correo **responde a otro** (cabecera `In-Reply-To`) que también está
   cargado, va al mismo destino que el original (regla 6 de UMivale).
5. Es **dudoso** si: no hay pistas, hay señales contradictorias, el texto y el
   adjunto apuntan a categorías distintas, hace falta la DT y el remitente no está
   en el listado, la confianza está por debajo del umbral (0,6 por defecto)
   o parece «No relevante» (nunca se archiva sin revisión).

## Decisiones y límites conocidos

- **Los datos de prueba los hemos escrito nosotros** a partir de los ejemplos de
  UMivale. Que coincidan 15 de 15 no demuestra la calidad real: hay que repetir la
  prueba con la muestra de UMivale cuando llegue.
- **Remitente fuera del listado:** es dudoso solo si el destino sería una DT, como
  dice la regla 5 del `LEEME.md` de la muestra. (El 2/12 lo cambiamos a «siempre
  dudoso» y la muestra nos confirmó que no.)
- **Destinos:** usamos los nombres exactos de `catalogo_destinos.csv` (por ejemplo,
  Dir. Médica se divide en Hospital, Especialistas, Conciertos y Secuelas).
- **Proveedores y facturas:** UMivale menciona dos direcciones posibles; de momento
  usamos «Dir. Organización y Administración».
- No lee el contenido de los adjuntos (solo su nombre), no reparte de verdad y
  todavía no agrupa respuestas («RE:») ni divide correos con varias peticiones.
  Las cabeceras de conversación ya se leen de los `.eml` para hacerlo más adelante.
- El registro es un archivo local: sirve para una persona revisando, no para
  varias a la vez.
- El umbral (0,6) y los pesos son iniciales: hay que ajustarlos con los datos.
- Entiende palabras clave en castellano y en catalán/valenciano.

## Resultados con la muestra de UMivale (100 correos, 3/12)

Sin ajustar nada correo a correo (las respuestas correctas solo se usan para comparar):

| | Primera prueba | + vocabulario y respuestas | + lectura de adjuntos |
|---|---|---|---|
| Correos que reparte solo | 46 | 48 | 57 |
| … de los que acierta | 43 (93 %) | 45 (94 %) | **56 (98 %)** |
| Dudosos | 54 | 52 | 43 |
| Categoría correcta | 62 / 100 | 64 / 100 | 79 / 100 |

Referencia de UMivale: en lo que se reparte solo, como mucho 1 fallo de cada 20
(95 %), y un 10–15 % de dudosos. Lo primero se cumple; lo segundo todavía no.

**Ojo:** hemos usado esta misma muestra para mejorar las reglas y para medir, así
que estas cifras son optimistas. La prueba de verdad será la muestra ampliada que
UMivale enviará en el segundo semestre.
