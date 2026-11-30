import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import pygame

BASE_DIR = Path(__file__).resolve().parent
WORK_DIR = BASE_DIR / "workspace"
LOG_DIR = BASE_DIR / "logs"
PW_PROFILE_DIR = Path.home() / ".config" / "orquestador-playwright"
WORK_DIR.mkdir(exist_ok=True)
LOG_DIR.mkdir(exist_ok=True)
STATE_FILE = BASE_DIR / "estado.json"

pygame.init()
pygame.key.start_text_input()
try:
  pygame.scrap.init()
except pygame.error:
  pass

W, H = 1160, 620
screen = pygame.display.set_mode((W, H))
pygame.display.set_caption("Orquestador Multi-CLI — Panel GUI")

font_mono = pygame.font.SysFont("monospace", 14)
font_bold = pygame.font.SysFont("monospace", 14, bold=True)
font_head = pygame.font.SysFont("monospace", 15, bold=True)
clock = pygame.time.Clock()

BG = (20, 23, 30)
PANEL_BG = (28, 32, 42)
INPUT_BG = (15, 18, 24)
BORDER = (70, 95, 130)
ACTIVE_BORDER = (90, 175, 235)
TEXT = (232, 236, 244)
MUTED = (145, 155, 175)
BTN_BG = (45, 65, 95)
BTN_HOVER = (65, 95, 135)
RUN_BG = (38, 110, 68)
RUN_HOVER = (52, 145, 90)
DIR_BG = (52, 58, 78)
DIR_HOVER = (72, 82, 110)

STATUS_COLORS = {
    "Activo": (235, 190, 50),
    "Listo": (70, 205, 115),
    "Fallback": (90, 175, 235),
    "Omitido": (145, 155, 175),
    "Error": (225, 75, 75),
    "En espera": (120, 128, 145),
}


def resolve_cli_bin(candidates: list[str]) -> str:
  home = Path.home()
  extra_dirs = [
      Path("/usr/local/bin"),
      home / ".local" / "bin",
      home / ".npm-global" / "bin",
      home / ".opencode" / "bin",
      Path("/usr/bin"),
      Path("/bin"),
  ]
  for name in candidates:
    found = shutil.which(name)
    if found and os.access(found, os.X_OK):
      return str(Path(found).resolve())
    for d in extra_dirs:
      p = d / name
      if p.exists() and os.access(p, os.X_OK):
        return str(p.resolve())
  return candidates[0]


def read_clipboard_text() -> str:
  try:
    pygame.scrap.init()
    for mime in ("text/plain;charset=utf-8", "text/plain", pygame.SCRAP_TEXT):
      raw = pygame.scrap.get(mime)
      if raw:
        txt = raw.decode("utf-8", errors="replace").replace("\x00", "")
        if txt:
          return txt.replace("\r\n", "\n").replace("\r", "\n")
  except Exception:
    pass

  for cmd in (
      ["xclip", "-o", "-selection", "clipboard"],
      ["xsel", "-ob"],
      ["wl-paste", "--no-newline"],
  ):
    if shutil.which(cmd[0]):
      try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=2)
        if res.returncode == 0 and res.stdout:
          return res.stdout.replace("\r\n", "\n").replace("\r", "\n")
      except Exception:
        pass

  try:
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    txt = root.clipboard_get()
    root.destroy()
    if txt:
      return str(txt).replace("\r\n", "\n").replace("\r", "\n")
  except Exception:
    pass

  return ""


def pick_text_file() -> tuple[str | None, str | None]:
  try:
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    file_path = filedialog.askopenfilename(
        title="Seleccionar archivo de texto",
        initialdir=str(BASE_DIR),
        filetypes=[
            (
                "Archivos de texto",
                "*.txt *.md *.markdown *.log *.json *.py *.sh *.cfg *.ini *.csv",
            ),
            ("Todos los archivos", "*.*"),
        ],
    )
    root.destroy()
    if not file_path:
      return None, None
    content = Path(file_path).read_text(encoding="utf-8", errors="replace")
    return content.replace("\r\n", "\n").replace("\r", "\n"), Path(
        file_path
    ).name
  except Exception as e:
    return None, f"Error al abrir diálogo: {e}"


def open_folder(folder_path: Path):
  folder_path.mkdir(exist_ok=True)
  env = os.environ.copy()
  try:
    subprocess.Popen(
        ["xdg-open", str(folder_path)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
  except OSError as e:
    with pipeline_lock:
      st = load_state()
      st["ultima_linea"] = f"No se pudo abrir {folder_path.name}: {e}"
      save_state(st)


def initial_state() -> dict:
  return {
      "proyecto": str(WORK_DIR),
      "iteracion": "0 / 2",
      "fase": "LISTO",
      "ultima_linea": "Escribí, pegá o cargá un .txt a la izquierda y pulsá Ejecutar.",
      "agentes": [
          {
              "key": "antigravity",
              "nombre": "Antigravity",
              "rol": "Planificador",
              "estado": "En espera",
              "accion": "Listo",
              "log": "logs/antigravity.log",
          },
          {
              "key": "codex",
              "nombre": "Codex CLI",
              "rol": "Implementador",
              "estado": "En espera",
              "accion": "Listo",
              "log": "logs/codex.log",
          },
          {
              "key": "opencode",
              "nombre": "OpenCode CLI",
              "rol": "Code/Iterador",
              "estado": "En espera",
              "accion": "Listo (opencode run)",
              "log": "logs/opencode.log",
          },
          {
              "key": "claude",
              "nombre": "Claude Code",
              "rol": "Auditor/QA",
              "estado": "En espera",
              "accion": "Fallback -> Codex si sin saldo",
              "log": "logs/claude.log",
          },
          {
              "key": "gemini",
              "nombre": "Gemini (Playwright)",
              "rol": "Consulta Web",
              "estado": "En espera",
              "accion": "Listo (auto o botón)",
              "log": "logs/gemini.log",
          },
      ],
  }


def save_state(st: dict):
  STATE_FILE.write_text(
      json.dumps(st, indent=2, ensure_ascii=False), encoding="utf-8"
  )


def load_state() -> dict:
  if not STATE_FILE.exists():
    st = initial_state()
    save_state(st)
    return st
  try:
    return json.loads(STATE_FILE.read_text(encoding="utf-8"))
  except json.JSONDecodeError:
    return initial_state()


def read_tail_lines(rel_path: str, max_lines: int = 24) -> list[str]:
  p = BASE_DIR / rel_path
  if not p.exists():
    return ["(Sin salida registrada todavía en el log)"]
  lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
  return lines[-max_lines:] if lines else ["(Log vacío)"]


def draw_button(
    rect: pygame.Rect,
    label: str,
    mouse_pos: tuple[int, int],
    bg=BTN_BG,
    hover=BTN_HOVER,
):
  hovered = rect.collidepoint(mouse_pos)
  pygame.draw.rect(screen, hover if hovered else bg, rect, border_radius=4)
  pygame.draw.rect(screen, BORDER, rect, width=1, border_radius=4)
  surf = font_bold.render(label, True, TEXT)
  screen.blit(surf, surf.get_rect(center=rect.center))


def wrap_text_lines(text: str, max_chars: int) -> list[str]:
  out: list[str] = []
  for raw_line in text.split("\n"):
    if len(raw_line) <= max_chars:
      out.append(raw_line)
    else:
      idx = 0
      while idx < len(raw_line):
        out.append(raw_line[idx : idx + max_chars])
        idx += max_chars
  return out if out else [""]


pipeline_lock = threading.Lock()
pipeline_running = False
force_web_research = False
LOG_KEYS = ["antigravity", "codex", "opencode", "claude", "gemini"]


def should_run_gemini_web(prompt_text: str, forced: bool) -> bool:
  if forced:
    return True
  keywords = (
      "buscar",
      "buscá",
      "web",
      "internet",
      "documentacion",
      "documentación",
      "docs",
      "api",
      "ejemplo",
      "ejemplos",
      "tutorial",
      "playwright",
      "actualizado",
      "2026",
  )
  low = prompt_text.lower()
  return any(k in low for k in keywords)


def run_gemini_playwright(query_text: str) -> int:
  log_file = LOG_DIR / "gemini.log"
  PW_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
  with pipeline_lock:
    st = load_state()
    st["agentes"][4]["estado"] = "Activo"
    st["agentes"][4]["accion"] = "Consultando Gemini Web..."
    save_state(st)

  pw_script = f"""
import sys, time
from pathlib import Path
try:
    from playwright.sync_api import sync_playwright
except Exception as e:
    print(f"Playwright no instalado: {{e}}")
    sys.exit(2)

prompt_q = {query_text!r}
out_file = Path({str(WORK_DIR / "WEB_RESEARCH.md")!r})
profile_dir = Path({str(PW_PROFILE_DIR)!r})

try:
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=False,
            args=["--no-sandbox"]
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://gemini.google.com/app", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(4000)

        box = page.locator("div[contenteditable='true'], textarea").first
        box.wait_for(state="visible", timeout=20000)
        box.click()
        box.fill(f"Investigá y resumí con datos técnicos claros para programar: {{prompt_q}}")
        page.keyboard.press("Enter")

        prev_len = 0
        stable_ticks = 0
        answer = ""
        for _ in range(45):
            page.wait_for_timeout(2000)
            body_txt = page.locator("main").inner_text() if page.locator("main").count() else page.inner_text("body")
            cur_len = len(body_txt)
            if cur_len > 200 and cur_len == prev_len:
                stable_ticks += 1
            else:
                stable_ticks = 0
                prev_len = cur_len
            answer = body_txt
            if stable_ticks >= 3:
                break

        out_file.write_text(f"# Consulta Web (Gemini Playwright)\\n\\nPrompt: {{prompt_q}}\\n\\n{{answer}}\\n", encoding="utf-8")
        print(f"Guardado en {{out_file}} ({{len(answer)}} chars)")
        ctx.close()
        sys.exit(0)
except Exception as e:
    print(f"Error en sesión Playwright/Gemini: {{e}}")
    sys.exit(1)
"""
  with log_file.open("w", encoding="utf-8") as lf:
    lf.write(f"Consulta Gemini Playwright: {query_text}\n")
    lf.flush()
    proc = subprocess.Popen(
        ["python3", "-c", pw_script],
        cwd=WORK_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    assert proc.stdout is not None
    for line in proc.stdout:
      clean = line.rstrip("\r\n")
      lf.write(clean + "\n")
      lf.flush()
      if clean.strip():
        with pipeline_lock:
          st = load_state()
          st["ultima_linea"] = f"[Gemini (Playwright)] {clean}"
          save_state(st)
    rc = proc.wait()

  with pipeline_lock:
    st = load_state()
    if rc == 0:
      st["agentes"][4]["estado"] = "Listo"
      st["agentes"][4]["accion"] = "WEB_RESEARCH.md listo"
    else:
      st["agentes"][4]["estado"] = "Error"
      st["agentes"][4]["accion"] = "Revisar logs/gemini.log"
    save_state(st)
  return rc


def stream_cmd(
    ag_idx: int, accion: str, cmd: list[str], append_log: bool = False
) -> int:
  log_file = LOG_DIR / f"{LOG_KEYS[ag_idx]}.log"
  with pipeline_lock:
    st = load_state()
    st["agentes"][ag_idx]["estado"] = "Activo"
    st["agentes"][ag_idx]["accion"] = accion
    save_state(st)

  env = os.environ.copy()
  home = Path.home()
  extra_path = ":".join([
      "/usr/local/bin",
      str(home / ".local" / "bin"),
      str(home / ".npm-global" / "bin"),
      str(home / ".opencode" / "bin"),
      "/usr/bin",
      "/bin",
  ])
  env["PATH"] = f"{extra_path}:{env.get('PATH', '')}"

  mode = "a" if append_log else "w"
  with log_file.open(mode, encoding="utf-8") as lf:
    if append_log:
      lf.write("\n--- Fallback con Codex CLI ---\n")
    lf.write(f"Ejecutando: {' '.join(cmd)}\n")
    lf.flush()
    try:
      proc = subprocess.Popen(
          cmd,
          cwd=WORK_DIR,
          env=env,
          stdout=subprocess.PIPE,
          stderr=subprocess.STDOUT,
          text=True,
          bufsize=1,
      )
    except OSError as e:
      lf.write(f"Error al ejecutar comando: {e}\n")
      with pipeline_lock:
        st = load_state()
        st["agentes"][ag_idx]["estado"] = "Error"
        st["agentes"][ag_idx]["accion"] = f"Error: {e.strerror or cmd[0]}"
        st["ultima_linea"] = f"Error ejecutando {cmd[0]}: {e}"
        save_state(st)
      return 1

    assert proc.stdout is not None
    for line in proc.stdout:
      clean = line.rstrip("\r\n")
      lf.write(clean + "\n")
      lf.flush()
      if clean.strip():
        with pipeline_lock:
          st = load_state()
          nombre = st["agentes"][ag_idx]["nombre"]
          st["ultima_linea"] = f"[{nombre}] {clean}"
          save_state(st)
    rc = proc.wait()

  with pipeline_lock:
    st = load_state()
    st["agentes"][ag_idx]["estado"] = "Listo" if rc == 0 else "Error"
    save_state(st)
  return rc


def run_pipeline_worker(prompt_usuario: str, web_forced: bool):
  global pipeline_running, force_web_research
  try:
    with pipeline_lock:
      st = initial_state()
      st["fase"] = "INVESTIGANDO"
      st["iteracion"] = "1 / 2"
      st["ultima_linea"] = f"Objetivo: {prompt_usuario.splitlines()[0]}"
      save_state(st)

    research_file = WORK_DIR / "WEB_RESEARCH.md"
    if research_file.exists():
      research_file.unlink()

    if should_run_gemini_web(prompt_usuario, web_forced):
      run_gemini_playwright(prompt_usuario)
    else:
      with pipeline_lock:
        st = load_state()
        st["agentes"][4]["estado"] = "Omitido"
        st["agentes"][4]["accion"] = "No requerido (botón Web apagado)"
        save_state(st)

    with pipeline_lock:
      st = load_state()
      st["fase"] = "PLANIFICANDO"
      save_state(st)

    antigravity_bin = resolve_cli_bin(["antigravity", "agy"])
    codex_bin = resolve_cli_bin(["codex"])
    opencode_bin = resolve_cli_bin(["opencode"])
    claude_bin = resolve_cli_bin(["claude"])

    extra_ctx = (
        " Si existe WEB_RESEARCH.md en el directorio actual, tenelo en cuenta."
        if research_file.exists()
        else ""
    )
    rc_plan = stream_cmd(
        0,
        "Generando PLAN.md",
        [
            antigravity_bin,
            "-p",
            (
                f"Crea un archivo PLAN.md claro y concreto en el directorio"
                f" actual para este proyecto: {prompt_usuario}.{extra_ctx}"
            ),
            "--output-format",
            "text",
        ],
    )
    if rc_plan != 0:
      with pipeline_lock:
        st = load_state()
        st["fase"] = "ERROR"
        save_state(st)
      return

    review_prompt = (
        "Revisa los archivos generados contra PLAN.md. Guarda observaciones en"
        " REVIEW.md y escribe APROBADO si está listo."
    )

    for ronda in (1, 2):
      with pipeline_lock:
        st = load_state()
        st["iteracion"] = f"{ronda} / 2"
        st["fase"] = "IMPLEMENTANDO"
        save_state(st)

      prompt_impl = (
          "Lee PLAN.md (y WEB_RESEARCH.md si existe) e implementa el proyecto"
          " en el directorio actual."
          if ronda == 1
          else (
              "Lee PLAN.md y REVIEW.md y aplica las correcciones necesarias."
          )
      )
      rc_impl = stream_cmd(
          1,
          f"Implementando (ronda {ronda})",
          [
              codex_bin,
              "exec",
              "--skip-git-repo-check",
              "--sandbox",
              "workspace-write",
              prompt_impl,
          ],
      )
      if rc_impl != 0:
        with pipeline_lock:
          st = load_state()
          st["fase"] = "ERROR"
          save_state(st)
        return

      prompt_oc = (
          "Revisa y refina los archivos implementados en el directorio actual"
          " según PLAN.md (y WEB_RESEARCH.md si existe)."
          if ronda == 1
          else (
              "Verifica que las correcciones de REVIEW.md queden aplicadas y"
              " limpias en el directorio actual."
          )
      )
      rc_oc = stream_cmd(
          2,
          f"Refinando c/OpenCode (r{ronda})",
          [opencode_bin, "run", prompt_oc],
      )
      if rc_oc != 0:
        with pipeline_lock:
          st = load_state()
          st["agentes"][2]["estado"] = "Fallback"
          st["agentes"][2]["accion"] = f"OpenCode fallo -> Codex (r{ronda})"
          save_state(st)
        stream_cmd(
            2,
            f"Respaldo c/Codex (r{ronda})",
            [
                codex_bin,
                "exec",
                "--skip-git-repo-check",
                "--sandbox",
                "workspace-write",
                prompt_oc,
            ],
            append_log=True,
        )
        with pipeline_lock:
          st = load_state()
          st["agentes"][2]["estado"] = "Listo"
          st["agentes"][2]["accion"] = f"Respaldado c/Codex (r{ronda})"
          save_state(st)

      with pipeline_lock:
        st = load_state()
        st["fase"] = "REVISANDO"
        save_state(st)

      rc_rev = stream_cmd(
          3,
          f"Auditando con Claude (ronda {ronda})",
          [claude_bin, "-p", review_prompt, "--output-format", "text"],
      )
      if rc_rev != 0:
        with pipeline_lock:
          st = load_state()
          st["agentes"][3]["estado"] = "Fallback"
          st["agentes"][3]["accion"] = f"Sin créditos -> Codex (r{ronda})"
          st["ultima_linea"] = (
              "[Claude Code] Sin créditos/error; auditando con Codex CLI..."
          )
          save_state(st)

        rc_rev = stream_cmd(
            3,
            f"Auditando c/Codex (ronda {ronda})",
            [
                codex_bin,
                "exec",
                "--skip-git-repo-check",
                "--sandbox",
                "workspace-write",
                review_prompt,
            ],
            append_log=True,
        )
        if rc_rev == 0:
          with pipeline_lock:
            st = load_state()
            st["agentes"][3]["estado"] = "Listo"
            st["agentes"][3]["accion"] = f"Auditado c/Codex (r{ronda})"
            save_state(st)

      review_path = WORK_DIR / "REVIEW.md"
      if (
          rc_rev == 0
          and review_path.exists()
          and "APROBADO" in review_path.read_text(encoding="utf-8").upper()
      ):
        break

    with pipeline_lock:
      st = load_state()
      st["fase"] = "COMPLETADO"
      st["ultima_linea"] = f"Pipeline terminado. Archivos en: {WORK_DIR}"
      save_state(st)
  finally:
    pipeline_running = False
    force_web_research = False


def trigger_run(prompt_text: str):
  global pipeline_running
  clean_prompt = prompt_text.strip()
  if not clean_prompt or pipeline_running:
    return
  pipeline_running = True
  threading.Thread(
      target=run_pipeline_worker,
      args=(clean_prompt, force_web_research),
      daemon=True,
  ).start()


state = load_state()
input_text = ""
input_focused = True
scroll_offset = 0
selected_agent = None
last_poll = 0.0
running = True

# Geometría: cuadro grande a la izquierda (x=28..518), panel vertical a la derecha (x=534..W-28)
LEFT_X = 28
LEFT_W = 490
RIGHT_X = LEFT_X + LEFT_W + 16
RIGHT_W = W - RIGHT_X - 28

input_box_rect = pygame.Rect(LEFT_X, 76, LEFT_W, H - 154)
paste_btn_rect = pygame.Rect(LEFT_X, H - 68, 120, 40)
load_btn_rect = pygame.Rect(LEFT_X + 130, H - 68, 145, 40)
clear_btn_rect = pygame.Rect(LEFT_X + 285, H - 68, 115, 40)

while running:
  mouse_pos = pygame.mouse.get_pos()
  clicked = False

  for event in pygame.event.get():
    if event.type == pygame.QUIT:
      running = False
    elif event.type == pygame.MOUSEWHEEL and selected_agent is None:
      if input_box_rect.collidepoint(mouse_pos):
        scroll_offset = max(0, scroll_offset - event.y * 2)
    elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
      clicked = True
      if selected_agent is None:
        input_focused = input_box_rect.collidepoint(mouse_pos)
        if paste_btn_rect.collidepoint(mouse_pos):
          pasted = read_clipboard_text()
          if pasted:
            input_text += pasted
            input_focused = True
            scroll_offset = 999999
        elif load_btn_rect.collidepoint(mouse_pos):
          loaded, info = pick_text_file()
          if loaded is not None:
            input_text = loaded
            input_focused = True
            scroll_offset = 0
            with pipeline_lock:
              st = load_state()
              st["ultima_linea"] = f"Cargado: {info} ({len(loaded)} chars)"
              save_state(st)
          elif info:
            with pipeline_lock:
              st = load_state()
              st["ultima_linea"] = info
              save_state(st)
        elif clear_btn_rect.collidepoint(mouse_pos):
          input_text = ""
          scroll_offset = 0
          input_focused = True
    elif (
        event.type == pygame.KEYDOWN
        and input_focused
        and selected_agent is None
    ):
      mods = pygame.key.get_mods()
      ctrl = bool(mods & (pygame.KMOD_CTRL | pygame.KMOD_LCTRL | pygame.KMOD_RCTRL))
      shift = bool(
          mods & (pygame.KMOD_SHIFT | pygame.KMOD_LSHIFT | pygame.KMOD_RSHIFT)
      )

      if (ctrl and event.key == pygame.K_v) or (
          shift and event.key == pygame.K_INSERT
      ):
        pasted = read_clipboard_text()
        if pasted:
          input_text += pasted
          scroll_offset = 999999
      elif ctrl and event.key == pygame.K_RETURN:
        trigger_run(input_text)
      elif event.key == pygame.K_RETURN:
        input_text += "\n"
        scroll_offset = 999999
      elif event.key == pygame.K_BACKSPACE:
        input_text = input_text[:-1]
      elif event.key == pygame.K_TAB:
        input_text += "    "
      elif event.unicode and event.unicode.isprintable():
        input_text += event.unicode
        scroll_offset = 999999

  now = pygame.time.get_ticks() / 1000.0
  if now - last_poll > 0.25:
    last_poll = now
    state = load_state()

  screen.fill(BG)
  main_rect = pygame.Rect(16, 16, W - 32, H - 32)
  pygame.draw.rect(screen, PANEL_BG, main_rect, border_radius=8)
  pygame.draw.rect(screen, BORDER, main_rect, width=2, border_radius=8)

  head_rect = pygame.Rect(28, 28, W - 56, 36)
  pygame.draw.rect(screen, BG, head_rect, border_radius=5)
  pygame.draw.rect(screen, BORDER, head_rect, width=1, border_radius=5)
  head_str = (
      f"Proyecto: ./workspace   |   Iteración: {state.get('iteracion', '-')}   |"
      f"   Estado: {state.get('fase', 'LISTO')}"
  )
  screen.blit(font_head.render(head_str, True, TEXT), (40, 37))

  if selected_agent is None:
    # --- COLUMNA IZQUIERDA: CUADRO DE TEXTO GRANDE + CARGAR / PEGAR ---
    screen.blit(
        font_bold.render(
            "Prompt / Especificación (Ctrl+V pega, Enter salto, Ctrl+Enter corre)",
            True,
            MUTED,
        ),
        (LEFT_X, 76),
    )
    box_top = 98
    input_box_rect = pygame.Rect(LEFT_X, box_top, LEFT_W, H - box_top - 78)
    paste_btn_rect = pygame.Rect(LEFT_X, H - 68, 120, 40)
    load_btn_rect = pygame.Rect(LEFT_X + 130, H - 68, 145, 40)
    clear_btn_rect = pygame.Rect(LEFT_X + 285, H - 68, 115, 40)

    pygame.draw.rect(screen, INPUT_BG, input_box_rect, border_radius=5)
    pygame.draw.rect(
        screen,
        ACTIVE_BORDER if input_focused else BORDER,
        input_box_rect,
        width=2 if input_focused else 1,
        border_radius=5,
    )

    max_chars = max(20, (input_box_rect.width - 24) // 9)
    wrapped = wrap_text_lines(input_text, max_chars)
    line_h = 20
    visible_lines = max(1, (input_box_rect.height - 20) // line_h)
    max_scroll = max(0, len(wrapped) - visible_lines)
    scroll_offset = min(scroll_offset, max_scroll)

    screen.set_clip(input_box_rect.inflate(-6, -6))
    if not input_text:
      screen.blit(
          font_mono.render(
              "Escribí tu consigna acá, pegá texto (Ctrl+V / Pegar) o cargá un"
              " archivo .txt...",
              True,
              MUTED,
          ),
          (input_box_rect.x + 12, input_box_rect.y + 10),
      )
    else:
      for i in range(scroll_offset, min(len(wrapped), scroll_offset + visible_lines)):
        ty = input_box_rect.y + 10 + (i - scroll_offset) * line_h
        screen.blit(
            font_mono.render(wrapped[i], True, TEXT),
            (input_box_rect.x + 12, ty),
        )

    if input_focused and int(now * 2) % 2 == 0:
      last_idx = max(0, min(len(wrapped) - 1, scroll_offset + visible_lines - 1))
      last_line_str = wrapped[last_idx] if wrapped else ""
      cx = input_box_rect.x + 12 + font_mono.size(last_line_str)[0] + 2
      cy = input_box_rect.y + 10 + (last_idx - scroll_offset) * line_h
      pygame.draw.line(screen, ACTIVE_BORDER, (cx, cy), (cx, cy + 16), 2)
    screen.set_clip(None)

    draw_button(paste_btn_rect, "Pegar", mouse_pos)
    draw_button(load_btn_rect, "Cargar TXT", mouse_pos)
    draw_button(clear_btn_rect, "Limpiar", mouse_pos)

    # --- PANEL VERTICAL DERECHO: CONTROLES, AGENTES, LOG Y CARPETAS ---
    web_btn_rect = pygame.Rect(RIGHT_X, 76, 130, 38)
    run_btn_rect = pygame.Rect(RIGHT_X + 140, 76, RIGHT_W - 140, 38)

    if clicked and web_btn_rect.collidepoint(mouse_pos):
      force_web_research = not force_web_research

    web_label = "Web: ON" if force_web_research else "Web: AUTO"
    draw_button(
        web_btn_rect,
        web_label,
        mouse_pos,
        bg=(45, 90, 125) if force_web_research else BTN_BG,
        hover=(60, 115, 155) if force_web_research else BTN_HOVER,
    )

    run_label = "Corriendo..." if pipeline_running else "Ejecutar"
    draw_button(
        run_btn_rect,
        run_label,
        mouse_pos,
        bg=RUN_BG if not pipeline_running else BTN_BG,
        hover=RUN_HOVER if not pipeline_running else BTN_HOVER,
    )
    if clicked and run_btn_rect.collidepoint(mouse_pos):
      trigger_run(input_text)

    panel_list_rect = pygame.Rect(RIGHT_X, 122, RIGHT_W, H - 248)
    pygame.draw.rect(screen, BG, panel_list_rect, border_radius=5)
    pygame.draw.rect(screen, BORDER, panel_list_rect, width=1, border_radius=5)

    screen.blit(
        font_bold.render("Agentes / Módulos", True, MUTED),
        (RIGHT_X + 12, 130),
    )
    pygame.draw.line(
        screen,
        BORDER,
        (RIGHT_X + 8, 150),
        (RIGHT_X + RIGHT_W - 8, 150),
        1,
    )

    card_y = 155
    for ag in state.get("agentes", []):
      est = ag.get("estado", "En espera")
      col_est = STATUS_COLORS.get(est, MUTED)
      nombre = ag.get("nombre", "")
      rol = ag.get("rol", "")
      accion = ag.get("accion", "")

      screen.blit(
          font_bold.render(f"{nombre}  [{rol}]", True, TEXT),
          (RIGHT_X + 12, card_y),
      )
      screen.blit(
          font_bold.render(est, True, col_est),
          (RIGHT_X + RIGHT_W - 190, card_y),
      )
      screen.blit(
          font_mono.render(accion[:44], True, MUTED),
          (RIGHT_X + 12, card_y + 16),
      )

      btn_rect = pygame.Rect(RIGHT_X + RIGHT_W - 96, card_y + 10, 84, 24)
      draw_button(btn_rect, "Ver Log", mouse_pos)
      if clicked and btn_rect.collidepoint(mouse_pos):
        selected_agent = ag

      pygame.draw.line(
          screen,
          (42, 48, 62),
          (RIGHT_X + 8, card_y + 38),
          (RIGHT_X + RIGHT_W - 8, card_y + 38),
          1,
      )
      card_y += 42

    foot_rect = pygame.Rect(RIGHT_X, H - 118, RIGHT_W, 40)
    ws_btn_rect = pygame.Rect(RIGHT_X, H - 68, (RIGHT_W - 10) // 2, 40)
    logs_btn_rect = pygame.Rect(
        RIGHT_X + (RIGHT_W - 10) // 2 + 10, H - 68, (RIGHT_W - 10) // 2, 40
    )

    pygame.draw.rect(screen, BG, foot_rect, border_radius=5)
    pygame.draw.rect(screen, BORDER, foot_rect, width=1, border_radius=5)
    last_line = f"> {state.get('ultima_linea', '')}"[:64]
    screen.blit(font_mono.render(last_line, True, TEXT), (RIGHT_X + 10, H - 106))

    draw_button(
        ws_btn_rect,
        "Abrir Workspace",
        mouse_pos,
        bg=DIR_BG,
        hover=DIR_HOVER,
    )
    draw_button(
        logs_btn_rect,
        "Abrir Logs",
        mouse_pos,
        bg=DIR_BG,
        hover=DIR_HOVER,
    )

    if clicked and ws_btn_rect.collidepoint(mouse_pos):
      open_folder(WORK_DIR)
    if clicked and logs_btn_rect.collidepoint(mouse_pos):
      open_folder(LOG_DIR)

  else:
    bar_y = 76
    nombre_ag = selected_agent.get("nombre", "Agente")
    log_path = selected_agent.get("log", "")
    screen.blit(
        font_bold.render(f"Monitor en vivo: {nombre_ag} ({log_path})", True, TEXT),
        (34, bar_y + 8),
    )

    back_btn = pygame.Rect(W - 180, bar_y, 150, 32)
    draw_button(back_btn, "Volver a Tabla", mouse_pos)
    if clicked and back_btn.collidepoint(mouse_pos):
      selected_agent = None

    log_box = pygame.Rect(28, bar_y + 42, W - 56, H - (bar_y + 72))
    pygame.draw.rect(screen, BG, log_box, border_radius=5)
    pygame.draw.rect(screen, BORDER, log_box, width=1, border_radius=5)

    lines = read_tail_lines(log_path, max_lines=24)
    ly = log_box.y + 10
    for ln in lines:
      screen.blit(font_mono.render(ln[:125], True, TEXT), (log_box.x + 12, ly))
      ly += 18

  pygame.display.flip()
  clock.tick(30)

pygame.key.stop_text_input()
pygame.quit()
