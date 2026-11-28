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
W, H = 980, 540
screen = pygame.display.set_mode((W, H))
pygame.display.set_caption("Orquestador Multi-CLI — Panel GUI")

font_mono = pygame.font.SysFont("monospace", 15)
font_bold = pygame.font.SysFont("monospace", 15, bold=True)
font_head = pygame.font.SysFont("monospace", 16, bold=True)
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
      "ultima_linea": "Escribí tu idea abajo y presioná Ejecutar o Enter.",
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


def read_tail_lines(rel_path: str, max_lines: int = 19) -> list[str]:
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


pipeline_lock = threading.Lock()
pipeline_running = False
force_web_research = False
LOG_KEYS = ["antigravity", "codex", "claude", "gemini"]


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
    st["agentes"][3]["estado"] = "Activo"
    st["agentes"][3]["accion"] = "Consultando Gemini Web..."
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
      st["agentes"][3]["estado"] = "Listo"
      st["agentes"][3]["accion"] = "WEB_RESEARCH.md listo"
    else:
      st["agentes"][3]["estado"] = "Error"
      st["agentes"][3]["accion"] = "Revisar logs/gemini.log"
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
      st["ultima_linea"] = f"Objetivo: {prompt_usuario}"
      save_state(st)

    research_file = WORK_DIR / "WEB_RESEARCH.md"
    if research_file.exists():
      research_file.unlink()

    if should_run_gemini_web(prompt_usuario, web_forced):
      run_gemini_playwright(prompt_usuario)
    else:
      with pipeline_lock:
        st = load_state()
        st["agentes"][3]["estado"] = "Omitido"
        st["agentes"][3]["accion"] = "No requerido (botón Web apagado)"
        save_state(st)

    with pipeline_lock:
      st = load_state()
      st["fase"] = "PLANIFICANDO"
      save_state(st)

    antigravity_bin = resolve_cli_bin(["antigravity", "agy"])
    codex_bin = resolve_cli_bin(["codex"])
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

      prompt_codex = (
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
              prompt_codex,
          ],
      )
      if rc_impl != 0:
        with pipeline_lock:
          st = load_state()
          st["fase"] = "ERROR"
          save_state(st)
        return

      with pipeline_lock:
        st = load_state()
        st["fase"] = "REVISANDO"
        save_state(st)

      rc_rev = stream_cmd(
          2,
          f"Auditando con Claude (ronda {ronda})",
          [claude_bin, "-p", review_prompt, "--output-format", "text"],
      )
      if rc_rev != 0:
        with pipeline_lock:
          st = load_state()
          st["agentes"][2]["estado"] = "Fallback"
          st["agentes"][2]["accion"] = f"Sin créditos -> Codex (r{ronda})"
          st["ultima_linea"] = (
              "[Claude Code] Sin créditos/error; auditando con Codex CLI..."
          )
          save_state(st)

        rc_rev = stream_cmd(
            2,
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
            st["agentes"][2]["estado"] = "Listo"
            st["agentes"][2]["accion"] = f"Auditado c/Codex (r{ronda})"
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
selected_agent = None
last_poll = 0.0
running = True

while running:
  mouse_pos = pygame.mouse.get_pos()
  clicked = False

  for event in pygame.event.get():
    if event.type == pygame.QUIT:
      running = False
    elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
      clicked = True
      input_rect = pygame.Rect(28, 76, W - 294, 36)
      input_focused = input_rect.collidepoint(mouse_pos)
    elif event.type == pygame.KEYDOWN and input_focused and selected_agent is None:
      if event.key == pygame.K_RETURN:
        trigger_run(input_text)
      elif event.key == pygame.K_BACKSPACE:
        input_text = input_text[:-1]
      elif event.unicode and event.unicode.isprintable():
        input_text += event.unicode

  now = pygame.time.get_ticks() / 1000.0
  if now - last_poll > 0.25:
    last_poll = now
    state = load_state()

  screen.fill(BG)
  main_rect = pygame.Rect(16, 16, W - 32, H - 32)
  pygame.draw.rect(screen, PANEL_BG, main_rect, border_radius=8)
  pygame.draw.rect(screen, BORDER, main_rect, width=2, border_radius=8)

  head_rect = pygame.Rect(28, 28, W - 56, 38)
  pygame.draw.rect(screen, BG, head_rect, border_radius=5)
  pygame.draw.rect(screen, BORDER, head_rect, width=1, border_radius=5)
  head_str = (
      f"Proyecto: ./workspace   |   Iteración: {state.get('iteracion', '-')}   |"
      f"   Estado: {state.get('fase', 'LISTO')}"
  )
  screen.blit(font_head.render(head_str, True, TEXT), (40, 38))

  if selected_agent is None:
    input_rect = pygame.Rect(28, 76, W - 294, 36)
    web_btn_rect = pygame.Rect(W - 256, 76, 118, 36)
    run_btn_rect = pygame.Rect(W - 130, 76, 102, 36)

    pygame.draw.rect(screen, INPUT_BG, input_rect, border_radius=5)
    pygame.draw.rect(
        screen,
        ACTIVE_BORDER if input_focused else BORDER,
        input_rect,
        width=2 if input_focused else 1,
        border_radius=5,
    )

    shown_input = (
        input_text if input_text else "Escribí acá qué programa querés crear..."
    )
    cursor = "|" if (input_focused and int(now * 2) % 2 == 0) else ""
    text_color = TEXT if input_text else MUTED
    rendered_in = font_mono.render(f"{shown_input}{cursor}", True, text_color)
    max_w = input_rect.width - 20
    if rendered_in.get_width() > max_w:
      sub_rect = pygame.Rect(
          rendered_in.get_width() - max_w,
          0,
          max_w,
          rendered_in.get_height(),
      )
      screen.blit(rendered_in, (input_rect.x + 10, input_rect.y + 9), sub_rect)
    else:
      screen.blit(rendered_in, (input_rect.x + 10, input_rect.y + 9))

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

    col_y = 126
    headers = [
        ("Agente / Módulo", 32),
        ("Rol", 260),
        ("Estado", 415),
        ("Última acción", 535),
        ("Monitor", 845),
    ]
    for title, x in headers:
      screen.blit(font_bold.render(title, True, MUTED), (x, col_y))
    pygame.draw.line(screen, BORDER, (28, col_y + 24), (W - 28, col_y + 24), 1)

    row_y = col_y + 32
    for ag in state.get("agentes", []):
      pygame.draw.line(
          screen, (42, 48, 62), (28, row_y + 42), (W - 28, row_y + 42), 1
      )
      est = ag.get("estado", "En espera")
      col_est = STATUS_COLORS.get(est, MUTED)

      screen.blit(
          font_bold.render(ag.get("nombre", "")[:22], True, TEXT),
          (32, row_y + 11),
      )
      screen.blit(
          font_mono.render(ag.get("rol", "")[:15], True, MUTED), (260, row_y + 11)
      )
      screen.blit(font_bold.render(est[:11], True, col_est), (415, row_y + 11))
      screen.blit(
          font_mono.render(ag.get("accion", "")[:32], True, TEXT),
          (535, row_y + 11),
      )

      btn_rect = pygame.Rect(832, row_y + 5, 108, 30)
      draw_button(btn_rect, "Ver Log", mouse_pos)
      if clicked and btn_rect.collidepoint(mouse_pos):
        selected_agent = ag

      row_y += 48

    foot_y = H - 76
    foot_rect = pygame.Rect(28, foot_y, W - 366, 44)
    ws_btn_rect = pygame.Rect(W - 328, foot_y, 152, 44)
    logs_btn_rect = pygame.Rect(W - 168, foot_y, 140, 44)

    pygame.draw.rect(screen, BG, foot_rect, border_radius=5)
    pygame.draw.rect(screen, BORDER, foot_rect, width=1, border_radius=5)
    last_line = f"> {state.get('ultima_linea', '')}"[:66]
    screen.blit(font_mono.render(last_line, True, TEXT), (38, foot_y + 13))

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
    bar_y = 78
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

    lines = read_tail_lines(log_path, max_lines=19)
    ly = log_box.y + 10
    for ln in lines:
      screen.blit(font_mono.render(ln[:105], True, TEXT), (log_box.x + 12, ly))
      ly += 18

  pygame.display.flip()
  clock.tick(30)

pygame.key.stop_text_input()
pygame.quit()
