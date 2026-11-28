"""Records the demo of the project: docs/demo.mp4, docs/demo.gif and the screenshots in docs/img.

The script runs the commands of the README in a fresh clone, records what
they print and when, and then draws the session frame by frame: a terminal
first, the dashboard after it. The commands and their output are real;
pauses longer than a second are shortened and the colours are added here.

This is a tool for the documentation, not a part of the pipeline. Unlike the
pipeline it needs Pillow, ffmpeg and Chrome or Edge, and it takes the fonts of
Windows (FONTS below). Start it from Git Bash:

    python tools/record_demo.py
"""

import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
REPOSITORY = "https://github.com/ivanroj/project-4-raw-logs-pipeline.git"
FOLDER = "project-4-raw-logs-pipeline"
WIDTH, HEIGHT, FPS = 1280, 720, 30
PAGE_HEIGHT = 12000  # taller than the dashboard: one screenshot holds the whole page
MAX_PAUSE = 1.0
FONTS = Path("C:/Windows/Fonts")
BROWSERS = (
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
)

BACKGROUND, PANEL, BAR, LINE_COLOR = "#080b11", "#0f1420", "#161d2b", "#263041"
TEXT, MUTED, ACCENT = "#e6edf3", "#8b949e", "#7c5cff"
CYAN, GREEN, RED, YELLOW, BLUE, PURPLE = "#22d3ee", "#3fb950", "#f85149", "#fbbf24", "#60a5fa", "#c084fc"
TAGS = {"[pipeline]": CYAN, "[fetch]": BLUE, "[decode]": YELLOW, "[verify]": GREEN, "[report]": PURPLE, "[check]": CYAN}
GOOD = ("OK", "all checks passed", "working tree clean", "ready")
BAD = ("MISMATCH", "FAIL", "ERROR", "BUSY")

# (caption, command, seconds to keep the result on the screen)
STEPS = [
    ("Шаг 1. Клонируем репозиторий", f"git clone {REPOSITORY}", 1.5),
    ("Шаг 1. Переходим в папку проекта", f"cd {FOLDER}", 0.8),
    ("Шаг 2. Проверяем окружение: Foundry, Python, порт и оба RPC", "bash scripts/check_env.sh", 3.0),
    ("Шаг 3. Запускаем весь пайплайн одной командой", "bash scripts/run_pipeline.sh", 4.0),
    ("Шаг 4. Тесты декодера: сеть для них не нужна", "python -m unittest discover -s tests", 2.5),
    ("Шаг 5. Повторяемость: файлы после запуска те же, что в репозитории", "git status", 3.0),
    ("Шаг 6. Результат: таблица, одна строка на лог", "head -n 3 data/decoded.csv", 3.5),
    ("Шаг 7. Открываем дашборд в браузере", "start docs/index.html", 1.2),
]
# While a command runs, a line that starts like this changes the caption.
MARKERS = [
    ("[pipeline] starting Anvil", "Anvil поднимает локальный форк сети Sepolia"),
    ("[fetch]", "cast logs выгружает сырые логи контракта в data/raw_logs.json"),
    ("[decode]", "decode.py декодирует логи по ABI: получается таблица decoded.csv"),
    ("[verify] 1/3", "verify.py: изменение ETH на контракте равно Deposit минус Withdrawal"),
    ("[verify] 2/3", "verify.py: балансы десяти адресов сходятся с суммами из таблицы"),
    ("[verify] 3/3", "verify.py: cast сам декодирует выборку логов и получает то же самое"),
    ("[report]", "report.py собирает дашборд docs/index.html"),
    ("[pipeline] done", "Готово: код возврата 0, все проверки сошлись"),
]
# (id of a section or of a block of the page, seconds, caption, which screenshot: 0 as opened, 1 after three clicks)
TOUR = [
    ("overview", 2.6, "Дашборд открыт: на первом экране один лог по байтам", 0),
    ("strip", 4.4, "Слова по 32 байта, под каждым — что получил из него декодер", 0),
    ("events", 3.4, "События по типам и активность по часам", 0),
    ("addresses", 3.2, "Самые активные адреса: кто это и в каких событиях участвует", 0),
    ("flows", 3.0, "Кто кому переводит токены", 0),
    ("checks", 4.2, "Проверки: таблица сверена с состоянием сети", 0),
    ("logs", 3.6, "Все логи: клик по адресу оставляет в таблице только его логи", 1),
    ("inspect", 4.6, "Клик по строке: из каких байтов сырого лога получено каждое поле", 1),
    ("decoder", 4.6, "Декодер в браузере: неверный лог отвергается, как и в decode.py", 1),
]
CLICKS = (
    "document.querySelector('#top-table a.addr').click();"
    "document.querySelectorAll('#rows tr')[2].click();"
    "document.querySelectorAll('#breakers button')[1].click();"
)
POSITIONS = (
    "document.title = JSON.stringify(Object.fromEntries("
    "[...document.querySelectorAll('main section, #inspect, #strip')]"
    ".map((node) => [node.id, Math.round(node.getBoundingClientRect().top)])));"
)
# The window of the screenshot is as tall as the whole page, so the page cannot tell which section is on the
# screen. The picture shows its top, where the first section is the current one.
FIRST_SECTION = (
    "setTimeout(() => document.querySelectorAll('#nav a')"
    ".forEach((link, index) => link.toggleAttribute('aria-current', index === 0)), 1000);"
)


def font(name, size):
    try:
        return ImageFont.truetype(str(FONTS / name), size)
    except OSError:
        sys.exit(f"font {FONTS / name} not found: the demo is drawn with the fonts of Windows")


MONO, MONO_BOLD = font("consola.ttf", 20), font("consolab.ttf", 20)
SANS, SANS_BOLD, SMALL = font("segoeui.ttf", 26), font("seguisb.ttf", 24), font("segoeui.ttf", 17)
TITLE = font("segoeuib.ttf", 60)
CELL, LINE = MONO.getlength("M"), 27
COLUMNS = int((WIDTH - 2 * 44) // CELL)
ROWS = (HEIGHT - 2 * 18 - 44 - 76) // LINE


def run(command, folder):
    """Runs a command in bash and returns [(seconds since the start, text)] as the output arrives.

    The full path matters on Windows: a bare "bash" would start the one of WSL from System32.
    """
    bash = shutil.which("bash") or sys.exit("bash not found: start this script from Git Bash")
    pipes = {"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT}
    process = subprocess.Popen([bash, "-c", command], cwd=folder, **pipes)
    started, events = time.monotonic(), []
    while True:
        chunk = os.read(process.stdout.fileno(), 65536)
        if not chunk:
            break
        events.append((time.monotonic() - started, chunk.decode("utf-8", errors="replace").replace("\r\n", "\n")))
    if process.wait() != 0:
        sys.exit(f"`{command}` failed, the demo is not recorded:\n" + "".join(text for _, text in events))
    return events


def record_session(folder):
    """Runs STEPS one after another; `cd` only changes the folder, `start` is shown but not run."""
    session = []
    for caption, command, hold in STEPS:
        events = []
        if command.startswith("cd "):
            folder = folder / command[3:]
        elif not command.startswith("start "):
            print(f"[demo] $ {command}")
            events = run(command, folder)
        session.append({"caption": caption, "command": command, "events": events, "hold": hold})
    return session, folder


def browser():
    found = [path for path in BROWSERS if Path(path).exists()]
    if found:
        return found[0]
    return shutil.which("google-chrome") or sys.exit("Chrome or Edge is needed for the screenshots")


def capture(page, work, name, script=""):
    """Returns (full-page screenshot, {section id: y}) of the page after `script` has run in it.

    The script is added to a copy of the page. The copy goes without the Content-Security-Policy,
    which exists to stop exactly this: a script that the page was not built with.
    """
    source = work / f"{name}.html"
    text = re.sub(r'<meta http-equiv="Content-Security-Policy"[^>]*>', "", page.read_text(encoding="utf-8"))
    extra = f"<script>{script}{POSITIONS}{FIRST_SECTION}</script></body>"
    source.write_text(text.replace("</body>", extra), encoding="utf-8")
    common = [
        browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
        f"--user-data-dir={work / 'profile'}", f"--window-size={WIDTH},{PAGE_HEIGHT}", "--virtual-time-budget=4000",
    ]
    address = source.as_uri() + "?theme=dark"
    dump = subprocess.run(common + ["--dump-dom", address], capture_output=True, check=True)
    title = re.search(r"<title>(.*?)</title>", dump.stdout.decode("utf-8"), re.S).group(1)
    positions = json.loads(title.replace("&quot;", '"'))
    target = work / f"{name}.png"
    subprocess.run(common + [f"--screenshot={target}", address], capture_output=True, check=True)
    return Image.open(target).convert("RGB"), positions


class Terminal:
    """The text of a terminal window: lines that wrap at COLUMNS."""

    def __init__(self):
        self.lines, self.folder = [""], "~/projects"

    def write(self, text):
        for char in text:
            if char == "\n":
                self.lines.append("")
            elif char == "\r":
                self.lines[-1] = ""
            else:
                if len(self.lines[-1]) >= COLUMNS:
                    self.lines.append("")
                self.lines[-1] += char


def segments(line):
    """Splits a line into (text, colour, font): the prompt, the [tag] of a script and words like OK."""
    if line.startswith("$ "):
        return [("$ ", GREEN, MONO_BOLD), (line[2:], TEXT, MONO_BOLD)]
    head = [(tag, colour, MONO_BOLD) for tag, colour in TAGS.items() if line.startswith(tag)]
    rest = line[len(head[0][0]):] if head else line
    words = "|".join(GOOD + BAD)
    parts = [part for part in re.split(rf"\b({words})\b", rest) if part]
    return head + [(part, GREEN if part in GOOD else RED if part in BAD else TEXT, MONO) for part in parts]


def backdrop():
    """Dark background with two soft glows, the same mood as the dashboard."""
    glow = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
    draw = ImageDraw.Draw(glow)
    draw.ellipse((-260, -320, 520, 300), fill="#2a1f66")
    draw.ellipse((820, -300, 1500, 260), fill="#0b3a4a")
    return glow.filter(ImageFilter.GaussianBlur(140))


BACKDROP = backdrop()


def caption_bar(image, caption):
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((18, HEIGHT - 70, WIDTH - 18, HEIGHT - 16), 14, fill="#1b1540", outline=ACCENT, width=2)
    draw.text((40, HEIGHT - 43), caption, font=SANS_BOLD, fill="#ffffff", anchor="lm")


def draw_terminal(terminal, caption):
    image = BACKDROP.copy()
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((18, 18, WIDTH - 18, HEIGHT - 82), 14, fill=PANEL, outline=LINE_COLOR, width=1)
    draw.rounded_rectangle((18, 18, WIDTH - 18, 62), 14, fill=BAR)
    draw.rectangle((18, 48, WIDTH - 18, 62), fill=BAR)
    for index, colour in enumerate((RED, YELLOW, GREEN)):
        draw.ellipse((36 + 24 * index, 33, 50 + 24 * index, 47), fill=colour)
    draw.text((WIDTH / 2, 40), f"Git Bash    {terminal.folder}", font=SMALL, fill=MUTED, anchor="mm")
    visible = terminal.lines[-ROWS:]
    for row, line in enumerate(visible):
        x, y = 44.0, 76 + LINE * row
        for text, colour, face in segments(line):
            draw.text((x, y), text, font=face, fill=colour)
            x += CELL * len(text)
    cursor_x = 44 + CELL * len(visible[-1])
    cursor_y = 76 + LINE * (len(visible) - 1)
    draw.rectangle((cursor_x, cursor_y, cursor_x + CELL - 1, cursor_y + 22), fill=MUTED)
    caption_bar(image, caption)
    return image


def draw_card(title, lines, note):
    image = BACKDROP.copy()
    draw = ImageDraw.Draw(image)
    draw.text((WIDTH / 2, 220), title, font=TITLE, fill="#ffffff", anchor="mm")
    for row, line in enumerate(lines):
        draw.text((WIDTH / 2, 330 + 44 * row), line, font=SANS, fill=TEXT, anchor="mm")
    draw.text((WIDTH / 2, HEIGHT - 70), note, font=SMALL, fill=MUTED, anchor="mm")
    return image


def draw_page(page, top, caption):
    """A browser window that shows the part of the page screenshot below `top`."""
    image = Image.new("RGB", (WIDTH, HEIGHT), BAR)
    view = page.crop((0, int(top), WIDTH, int(top) + HEIGHT - 44))
    image.paste(view, (0, 44))
    draw = ImageDraw.Draw(image)
    for index, colour in enumerate((RED, YELLOW, GREEN)):
        draw.ellipse((18 + 24 * index, 15, 32 + 24 * index, 29), fill=colour)
    draw.rounded_rectangle((110, 8, WIDTH - 18, 36), 14, fill=BACKGROUND)
    draw.text((128, 22), f"{FOLDER}/docs/index.html", font=SMALL, fill=MUTED, anchor="lm")
    caption_bar(image, caption)
    return image


class Film:
    """Sends frames to ffmpeg, which encodes them into an MP4 file."""

    def __init__(self, target):
        command = [
            "ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{WIDTH}x{HEIGHT}",
            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "27", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(target),
        ]
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE)
        self.seconds = 0.0

    def show(self, image, seconds):
        """Keeps one picture on the screen for the given time (at least one frame)."""
        frames, picture = max(1, round(seconds * FPS)), image.tobytes()
        for _ in range(frames):
            self.process.stdin.write(picture)
        self.seconds += frames / FPS

    def close(self):
        self.process.stdin.close()
        if self.process.wait() != 0:
            sys.exit("ffmpeg failed")


def play_terminal(film, session):
    terminal = Terminal()
    for step in session:
        caption, command = step["caption"], step["command"]
        terminal.write("$ ")
        film.show(draw_terminal(terminal, caption), 1.0)
        for char in command:
            terminal.write(char)
            film.show(draw_terminal(terminal, caption), 0.034 if len(command) > 40 else 0.067)
        film.show(draw_terminal(terminal, caption), 0.35)
        terminal.write("\n")
        if command.startswith("cd "):
            terminal.folder += "/" + command[3:]
        previous = 0.0
        for moment, text in step["events"]:
            film.show(draw_terminal(terminal, caption), min(moment - previous, MAX_PAUSE))
            previous = moment
            terminal.write(text)
            for line in text.split("\n"):
                caption = next((new for start, new in MARKERS if line.startswith(start)), caption)
        film.show(draw_terminal(terminal, caption), step["hold"])


def play_tour(film, pages):
    """Scrolls through the dashboard: stops at every section of TOUR, glides between them."""
    limit = pages[0][0].height - (HEIGHT - 44)
    top = 0.0
    for section, seconds, caption, which in TOUR:
        page, positions = pages[which]
        target = float(min(max(positions[section] - 76, 0), limit))
        steps = round(0.9 * FPS) if target != top else 0
        for step in range(1, steps + 1):
            eased = 0.5 - 0.5 * math.cos(math.pi * step / steps)
            film.show(draw_page(page, top + (target - top) * eased, caption), 1 / FPS)
        top = target
        film.show(draw_page(page, top, caption), seconds)


def export(video, pages, terminal_seconds):
    """The GIF for README (the terminal part only, smaller and slower than the video) and the screenshots."""
    palette = (
        "split[a][b];[a]palettegen=max_colors=64:stats_mode=diff[p];"
        "[b][p]paletteuse=dither=none:diff_mode=rectangle"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-t", f"{terminal_seconds:.2f}", "-i", str(video),
         "-vf", f"fps=8,scale=880:-1:flags=lanczos,{palette}", str(video.with_suffix(".gif"))],
        check=True,
    )
    (page, positions), (clicked, clicked_positions) = pages
    images = video.parent / "img"
    page.crop((0, 0, WIDTH, positions["activity"] - 10)).save(images / "dashboard.png", optimize=True)
    page.crop((0, 0, WIDTH, 640)).save(images / "social-preview.png", optimize=True)
    top = clicked_positions["logs"] - 20
    clicked.crop((0, top, WIDTH, clicked_positions["decoder"] - 10)).save(images / "explorer.png", optimize=True)


def main():
    target = ROOT / "docs" / "demo.mp4"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
        work = Path(work)
        session, clone = record_session(work)
        pages = [capture(clone / "docs" / "index.html", work, "opened"),
                 capture(clone / "docs" / "index.html", work, "clicked", CLICKS)]
        film = Film(target)
        film.show(draw_card(
            "Пайплайн сырых event-логов",
            ["Запуск с нуля: от git clone до таблицы и дашборда",
             "Нужны Git Bash, Foundry (anvil и cast) и Python 3.8+"],
            "Команды и их вывод настоящие. Паузы длиннее секунды сокращены.",
        ), 3.5)
        play_terminal(film, session)
        terminal_seconds = film.seconds
        play_tour(film, pages)
        film.show(draw_card(
            "Готово",
            ["Одна команда: bash scripts/run_pipeline.sh",
             "Результат: data/decoded.csv, data/summary.json и docs/index.html",
             "github.com/ivanroj/project-4-raw-logs-pipeline"],
            "Все числа в таблице сверены с состоянием сети.",
        ), 4.0)
        film.close()
        export(target, pages, terminal_seconds)
    print(f"[demo] saved docs/demo.mp4 ({film.seconds:.0f} s), docs/demo.gif and three screenshots in docs/img")


if __name__ == "__main__":
    main()
