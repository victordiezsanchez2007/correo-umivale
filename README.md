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
python main.py --correos carpeta_con_eml/      # correos .eml de UMivale
python main.py --decisiones otro.json          # otro registro de decisiones
```

## Cómo se usa la bandeja

1. Al abrir, se ve la **bandeja de revisión**: los dudosos sin decidir, del más
   antiguo al más reciente. La tarjeta «Pendientes de revisar» dice cuántos hay
   y desde cuándo.
2. Al pinchar un dudoso, el panel de la derecha enseña el porqué y las 2 o 3
   opciones más probables. Elegir una rellena categoría y destino; también se
   pueden cambiar a mano.
3. «Guardar decisión» la apunta en `datos/decisiones.json` (quién y cuándo) y el
   correo sale de la bandeja. Al volver a abrir la aplicación, sigue fuera.
4. «Mostrar → Ya decididos» enseña lo que se ha decidido.

Pruebas (29 pruebas de los criterios de aceptación):

```bash
python -m pytest            # si tenéis pytest (pip install pytest)
python -m unittest discover -s tests   # sin instalar nada
```

## Qué hace cada archivo

| Archivo | Qué hace |
|---|---|
| `modelo.py` | Clases del dominio: `Correo`, `Remitente`, `Categoria`, `Destino`, `Propuesta`. Sin lógica. |
| `carga.py` | Lee los correos (CSV, JSON o `.eml`) y el listado de delegaciones, y da errores claros si falta algo. |
| `clasificador.py` | `ClasificadorPorReglas`: puntúa palabras clave, elige categoría y destino y detecta dudosos. |
| `revision.py` | `Bandeja` (dudosos pendientes por antigüedad) y `RegistroDecisiones` (guarda y lee las decisiones en JSON). Sin Tkinter. |
| `evaluacion.py` | Resumen para validar: cuántos dudosos y cuántos coinciden con la respuesta correcta. |
| `interfaz.py` | La ventana: tarjetas con el resumen, buscador y filtro (todos, dudosos, para repartir, no coinciden), tabla de resultados y panel con el detalle y el porqué de cada propuesta. Solo muestra. |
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
4. Es **dudoso** si: no hay pistas, hay señales contradictorias, el texto y el
   adjunto apuntan a categorías distintas, el remitente no está en el listado
   (regla de UMivale), la confianza está por debajo del umbral (0,6 por defecto)
   o parece «No relevante» (nunca se archiva sin revisión).

## Decisiones y límites conocidos

- **Los datos de prueba los hemos escrito nosotros** a partir de los ejemplos de
  UMivale. Que coincidan 15 de 15 no demuestra la calidad real: hay que repetir la
  prueba con la muestra de UMivale cuando llegue.
- **Remitente fuera del listado:** desde el Sprint 2 siempre es dudoso, como dice
  UMivale. En el Sprint 1 solo lo era si el destino era una DT.
- **Proveedores y facturas:** UMivale menciona dos direcciones posibles; de momento
  usamos «Dir. Organización y Administración».
- No lee el contenido de los adjuntos (solo su nombre), no reparte de verdad y
  todavía no agrupa respuestas («RE:») ni divide correos con varias peticiones.
  Las cabeceras de conversación ya se leen de los `.eml` para hacerlo más adelante.
- El registro es un archivo local: sirve para una persona revisando, no para
  varias a la vez.
- El umbral (0,6) y los pesos son iniciales: hay que ajustarlos con los datos.
