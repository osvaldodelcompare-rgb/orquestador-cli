Orquestador Multi-CLI (Panel GUI con Pygame)

Interfaz gráfica de escritorio desarrollada en Python + Pygame para coordinar un flujo de trabajo multi-agente en local desde un único script (panel_gui.py), con monitoreo en vivo de logs, fallback automático ante fallos o falta de créditos y consulta web asistida por navegador.

Flujo de trabajo

Consulta Web (Gemini + Playwright): Opcional (botón Web: AUTO / Web: ON o palabras clave en el prompt). Abre Chromium con un perfil persistente (~/.config/orquestador-playwright), consulta Gemini Web y guarda el contexto en ./workspace/WEB_RESEARCH.md.

Planificación (Antigravity): Genera ./workspace/PLAN.md a partir del objetivo del usuario (y de WEB_RESEARCH.md si existe).

Implementación (Codex CLI): Ejecuta en hasta 2 rondas (codex exec --skip-git-repo-check --sandbox workspace-write) para construir el proyecto en ./workspace y aplicar correcciones según REVIEW.md.

Refinado / Iteración (OpenCode CLI): Revisa y pule los archivos generados (opencode run "<prompt>"). Si OpenCode falla, el orquestador aplica fallback automático a Codex CLI.

Auditoría / QA (Claude Code + Fallback a Codex CLI): Revisa el código contra PLAN.md y escribe REVIEW.md. Si Claude Code falla o no tiene créditos disponibles, cambia automáticamente a Codex CLI para completar la revisión sin cortar el pipeline.

Requisitos del sistema

Sistema operativo: Linux con entorno gráfico X11/Wayland (probado en Debian 13).

Utilidades de escritorio (recomendadas): xdg-open (para abrir carpetas desde la GUI) y xclip, xsel o wl-paste (para soporte completo de portapapeles).

Python 3 con pygame instalado.

CLIs instalados y autenticados en tu equipo:

antigravity (o agy)

codex

opencode

claude (opcional; si no está o no tiene saldo, usa Codex como respaldo)

Opcional (Consulta Web): playwright y navegador Chromium instalado.

Instalación y puesta en marcha en otra PC

Si clonás este repositorio en una máquina nueva, seguí estos pasos antes de ejecutar el panel:

1. Instalar dependencias de Python

Podés instalarlas a nivel de usuario o dentro de un entorno virtual (venv):

# Opción A: entorno virtual (recomendado)
python3 -m venv .venv
source .venv/bin/activate
pip install pygame playwright
playwright install chromium

# Opción B: instalación directa en Debian/Ubuntu
pip install --break-system-packages pygame playwright
playwright install chromium


2. Verificar que las CLIs estén en el PATH

El script busca automáticamente los binarios en el PATH del sistema y en rutas habituales como /usr/local/bin, ~/.local/bin, ~/.npm-global/bin y ~/.opencode/bin.

Comprobá desde tu terminal que cada herramienta responda y tenga su sesión o API key configurada:

which antigravity || which agy
which codex
which opencode
which claude


Nota: Si instalaste alguna CLI en una ruta personalizada o usás otra herramienta equivalente, podés editar las llamadas a resolve_cli_bin([...]) dentro de run_pipeline_worker() en panel_gui.py.

3. Iniciar sesión una vez en Gemini Web (solo si vas a usar Web: ON / Playwright)

El orquestador guarda las cookies en ~/.config/orquestador-playwright (se crea dinámicamente en el HOME de cada usuario). Antes de usar la consulta web automatizada por primera vez en una PC nueva, abrí Chromium con ese perfil e iniciá sesión manualmente en Google:

PW_CHROME=$(find "$HOME/.cache/ms-playwright" -name chrome -type f -executable 2>/dev/null | head -n 1)
"$PW_CHROME" --user-data-dir="$HOME/.config/orquestador-playwright" --no-sandbox "https://gemini.google.com/app"


Una vez que cargue tu sesión de Gemini, cerrá esa ventana de Chromium.

4. Ejecutar el orquestador

python3 panel_gui.py


Características de la interfaz

Autocontenido (panel_gui.py): Crea automáticamente ./workspace, ./logs y estado.json en el primer arranque.

Entrada flexible: Escribí directamente en el cuadro de texto, pegá desde el portapapeles (Ctrl+V o botón Pegar) o cargá especificaciones desde un archivo con Cargar TXT.

Atajos de teclado: Enter agrega salto de línea; Ctrl+Enter inicia la ejecución.

Monitor de logs en tiempo real: Cada agente escribe su salida en ./logs/<agente>.log y podés inspeccionar las últimas líneas desde Ver Log.

Accesos directos: Botones Abrir Workspace y Abrir Logs integrados en el panel.

Estructura del proyecto

.
├── panel_gui.py      # Orquestador multi-agente e interfaz gráfica en Pygame
├── README.md         # Documentación de instalación y uso
├── .gitignore        # Ignora archivos temporales y de ejecución local
├── estado.json       # Estado actual del pipeline (generado automáticamente)
├── workspace/        # Código generado, PLAN.md, WEB_RESEARCH.md y REVIEW.md
└── logs/             # Salidas y trazas de error por módulo (*.log)


Notas para compartir o adaptar el repositorio

Sin datos sensibles: panel_gui.py no contiene credenciales, tokens ni rutas fijas de usuario; todas las carpetas de trabajo y perfiles se resuelven de forma relativa o mediante Path.home().

Archivos locales ignorados: No subas estado.json, workspace/ ni logs/ al repositorio público, ya que contienen salidas de tus ejecuciones locales.

Portabilidad: Si deseás ejecutarlo en macOS o Windows, deberás reemplazar el llamado a xdg-open en open_folder() por open (macOS) o os.startfile (Windows).

creado por los cli:
<img width="823" height="648" alt="Captura de pantalla de 2026-11-30 05-05-51" src="https://github.com/user-attachments/assets/9a28b7ff-ce2c-433e-a0e1-0c200e628892" />
 el script
<img width="1180" height="673" alt="Captura de pantalla de 2026-11-30 04-46-17" src="https://github.com/user-attachments/assets/127cc7e2-a3fc-4d55-a478-2d273e2ba126" />

Licencia

MIT
