# Uso

## Primer arranque

Abre **Wallpaper Engine Linux** desde el menú de aplicaciones. La aplicación:

1. Detecta tu escritorio y guarda el fondo actual (para restaurarlo al salir).
2. Escanea automáticamente:
   - **Wallpaper Engine (Steam Workshop)** — en todas las bibliotecas de Steam.
   - **Wallhaven** — `~/Imágenes/Wallpapers/` (y variantes de mayúsculas).
   - **Carpetas personalizadas** — las que añadas en Configuración.

La biblioteca muestra todos los fondos con miniaturas, nombre, tipo, resolución
y origen. Solo lectura: **nunca se modifican, mueven ni eliminan los archivos
originales**.

## Establecer un fondo

- **Doble clic** en una tarjeta → aplica el fondo a todas las pantallas.
- Clic simple → previsualización en el panel derecho (vídeos en movimiento).
- En el panel derecho: elegir **pantalla** destino, **modo de ajuste**
  (rellenar / ajustar / estirar) y pulsar «Establecer como fondo».
- **☆** marca favoritos; la barra superior filtra por categorías
  (Wallpaper Engine, Wallhaven, estáticos, animados, favoritos, recientes).

## Pase de diapositivas (fondos estáticos)

Puedes rotar automáticamente varias imágenes con un fundido suave. Hay dos
formas de hacerlo:

**Desde el panel derecho (rápido)**

1. Haz clic en una imagen estática de la biblioteca.
2. En el panel derecho pulsa **«Activar multifondo»**; se despliegan la
   **duración de cada fondo** y el **fundido**.
3. Si quieres más imágenes, **Ctrl+clic** en otras tarjetas (aparece un ✓
   azul); el panel muestra cuántas hay en el pase.
4. Pulsa **«Iniciar pase»**. Con «Por fondo…» abres el diálogo para dar una
   duración distinta a cada imagen.

**Desde el diálogo completo**

1. **Ctrl+clic** en las imágenes de la biblioteca para marcarlas, o pulsa
   «Pase de diapositivas…» en la barra superior.
2. En el diálogo:
   - «Añadir de la biblioteca…» o «Añadir archivos…» para elegir los fondos.
   - Ajusta la **duración de cada fondo** en su fila (o usa «Aplicar a todos»).
   - Ajusta el **fundido** en milisegundos (0 = cambio directo).
   - «Subir»/«Bajar» cambian el orden del ciclo.
3. Pulsa «Iniciar pase de diapositivas».

Notas:

- En **KDE Plasma** el fundido cruzado lo hace el plugin propio detrás de los
  iconos del escritorio, así que el cambio es suave y no depende de la ventana.
- En **GNOME**, `gsettings` no permite transiciones: el cambio entre imágenes
  es directo (limitación documentada).
- El pase se mantiene mientras la aplicación está abierta. Al pulsar
  «Restaurar fondo original» o cerrar la aplicación se detiene y se restaura el
  fondo que tenías antes.
- La última configuración (fondos, duraciones y fundido) se recuerda para la
  próxima vez.

## Mientras la aplicación está abierta

- Puedes cambiar de fondo libremente; el cambio es inmediato.
- «Restaurar fondo original» devuelve el fondo de antes de abrir la app.
- La ventana es de administración: no se queda sobre el escritorio.

## Al cerrar

Al cerrar la ventana (o con Ctrl+Q), la aplicación:

1. Detiene la reproducción.
2. Restaura automáticamente el fondo original de tu escritorio.

Si la aplicación se cerrara de forma inesperada (crash, SIGKILL), el fondo
queda registrado como «pendiente de restaurar» y **se restaura solo en el
siguiente arranque** de la aplicación.

> En KDE, cerrar la aplicación restaura el plugin de fondo original; el vídeo
> deja de reproducirse y Plasma recupera su fondo habitual al instante.

## Tipos de contenido

| Contenido | Estado |
|---|---|
| Vídeos MP4/WebM/MKV/MOV | ✅ Reproducción en bucle, audio silenciado, hw-accel |
| GIF | ✅ Animación en bucle |
| Imágenes (JPG/PNG/WebP/AVIF) | ✅ Fondo real de Plasma y pase de diapositivas con fundido (KDE) |
| Páginas web (HTML5) | ✅ Renderizadas con WebEngine (sin interacción de ratón) |
| Escenas de Wallpaper Engine (`scene.pkg`) | ❌ Formato propietario, no reproducible. Se ofrece usar su vista previa como fondo degradado |

## Configuración

El botón «Configuración» permite:

- **Buscar automáticamente la carpeta de Wallpaper Engine** (o elegirla
  manualmente): si Steam está instalado en una ubicación no estándar o en
  otro disco, el buscador la encuentra, te muestra la ubicación y tú
  confirmas. Al abrir la aplicación, si no conoce la carpeta, la búsqueda se
  inicia sola.
- Añadir/quitar **carpetas de fondos** adicionales.
- Elegir el **modo de ajuste** por defecto.

La configuración se guarda en `~/.config/wallpaper-engine-linux/`.

## Límites conocidos

- **GNOME Wayland** no permite fondos animados externos (limitación de Mutter);
  la aplicación usa fondos estáticos reales (gsettings) y lo indica al usuario.
  Tampoco permite fundidos en el pase de diapositivas: el cambio es directo.
- **Escenas** de Wallpaper Engine: formato propietario (ver tabla).
- Los fondos web no reciben interacción del ratón.
- X11 y compositores wlroots (Hyprland/Sway) usan el daemon `wel-wallpaperd`
  (capa layer-shell); en KDE se usa el plugin de Plasma, que es la vía nativa.

Ver también: `docs/01-informe-tecnico.md` (arquitectura y decisiones).
