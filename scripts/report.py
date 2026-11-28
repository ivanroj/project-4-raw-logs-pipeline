"""Builds the dashboard and the charts from the pipeline outputs. No network.

Input:   DATA_DIR/summary.json, decoded.csv and, if present, verify.json
Output:  REPORT_DIR/index.html  one self-contained page: the data is embedded
                                as JSON, there are no external scripts or fonts,
                                and its Content-Security-Policy allows none
         REPORT_DIR/img/*.svg   the charts shown in README.md

The page and the texts inside the charts are in Russian, like README.md.
What this script prints is English, like the output of the other scripts.

REPORT_DIR holds the published dashboard (GitHub Pages serves that folder).
A run on another contract or block range does not overwrite it: its dashboard
goes next to its own data, into DATA_DIR, unless --publish is given.
"""

import argparse
import base64
import hashlib
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime, timezone

from decode import ROOT, column_by_parameter, load_config, load_events, read_rows, write_text

# The page is written as four files and assembled into one: markup, styles and two scripts.
DASHBOARD = ROOT / "scripts" / "dashboard"
PARTS = {"style": "style.css", "core_js": "core.js", "app_js": "app.js"}
PLACEHOLDER = re.compile(r"\{\{([a-z_]+)\}\}")
SANS = "-apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, 'Cascadia Mono', Consolas, 'Liberation Mono', monospace"
PALETTE = ("#ffc247", "#8fd0ff", "#7be3a4", "#ff9a8f", "#d3b3ff", "#7fe3e3")
# How verify.py names the kind of an address -> (what the page and the charts call it, what it means).
KINDS = {
    "contract": ("контракт", "по адресу лежит код"),
    "EOA": ("обычный адрес", "кода нет, адресом управляет ключ"),
    "EOA+7702": ("адрес с EIP-7702", "обычный адрес, владелец которого делегировал исполнение коду контракта"),
}
LOGS = ("лог", "лога", "логов")

# Colours are CSS variables with fallbacks: inside the dashboard the page
# theme sets them, in a standalone file (README) the fallbacks apply.
SVG_STYLE = (
    ".bg{fill:var(--card,#143057)}.t{fill:var(--text,#eaf1f8)}.m{fill:var(--muted,#a9bdd6)}"
    ".g{stroke:var(--grid,#2b4f80)}.up{stroke:var(--flow-up,#8fd0ff)}.down{stroke:var(--flow-down,#d3b3ff)}"
    ".n{fill:var(--card2,#1b3d6b);stroke:var(--text,#eaf1f8);stroke-width:1.5}"
    + "".join(
        f".e{index}{{fill:var(--ev{index},{color})}}.s{index}{{stroke:var(--ev{index},{color})}}"
        for index, color in enumerate(PALETTE)
    )
)


def spaced(number):
    """12345 -> '12 345' with non-breaking spaces."""
    return f"{number:,}".replace(",", "\u00a0")


def percent(value):
    """62.8 -> '62,8 %', the way it is written in Russian."""
    return str(value).replace(".", ",") + "\u00a0%"


def plural(count, forms):
    """The Russian form of a noun for a number: plural(21, LOGS) -> 'лог', plural(3588, LOGS) -> 'логов'."""
    if 11 <= count % 100 <= 14:
        return forms[2]
    if count % 10 == 1:
        return forms[0]
    return forms[1] if 2 <= count % 10 <= 4 else forms[2]


def logs_text(count):
    return f"{spaced(count)} {plural(count, LOGS)}"


def short(address):
    return address[:6] + "\u2026" + address[-4:]


def svg(width, height, label, body):
    """Wraps chart elements into an SVG that works both inline and as a file."""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'role="img" aria-label="{label}" font-family="{SANS}">'
        f"<style>{SVG_STYLE}</style>"
        f'<rect class="bg" width="{width}" height="{height}" rx="3"/>' + "".join(body) + "</svg>\n"
    )


def kind_shape(kind, x, y, size, title=""):
    """The kind of an address as a shape: square = contract, circle = ordinary address, diamond = delegated."""
    inner = f"<title>{title}</title>" if title else ""
    if kind in ("EOA", ""):
        return f'<circle class="n" cx="{x:.1f}" cy="{y:.1f}" r="{size / 2:.1f}">{inner}</circle>'
    turn = f' transform="rotate(45 {x:.1f} {y:.1f})"' if kind == "EOA+7702" else ""
    corner = f'x="{x - size / 2:.1f}" y="{y - size / 2:.1f}" width="{size}" height="{size}"'
    return f'<rect class="n" {corner}{turn}>{inner}</rect>'


def text(x, y, content, css="t", size=13, anchor="start", weight=400, mono=False):
    family = f' font-family="{MONO}"' if mono else ""
    return (
        f'<text class="{css}" x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" '
        f'text-anchor="{anchor}"{family}>{content}</text>'
    )


def chart_events(summary, colors):
    """Donut: the share of every event type among the logs."""
    total = summary["totals"]["logs"]
    radius, circumference = 74, 2 * math.pi * 74
    body, offset = [], 0.0
    for item in summary["events"]:
        length = circumference * item["logs"] / total
        visible = max(length - 2.5, 0.5)
        body.append(
            f'<circle class="s{colors[item["event"]]}" cx="130" cy="125" r="{radius}" fill="none" stroke-width="30" '
            f'stroke-dasharray="{visible:.3f} {circumference - visible:.3f}" stroke-dashoffset="{-offset:.3f}" '
            f'transform="rotate(-90 130 125)"><title>{item["event"]}: {logs_text(item["logs"])}, '
            f'{percent(item["share_percent"])}</title></circle>'
        )
        offset += length
    body.append(text(130, 122, spaced(total), size=28, anchor="middle", weight=700))
    body.append(text(130, 144, plural(total, LOGS), css="m", size=13, anchor="middle"))
    for row, item in enumerate(summary["events"]):
        y = 250 / 2 - 19 * len(summary["events"]) + 38 * row + 19
        body.append(f'<rect class="e{colors[item["event"]]}" x="262" y="{y - 11:.1f}" width="14" height="14" rx="4"/>')
        body.append(text(286, y + 1, item["event"], size=15, weight=600))
        body.append(text(470, y + 1, spaced(item["logs"]), size=15, anchor="end", weight=600))
        body.append(text(540, y + 1, percent(item["share_percent"]), css="m", size=13, anchor="end"))
    return svg(560, 250, "Логи по типам событий", body)


def nice_top(value):
    """Axis limit and tick step for a maximum value: 261 -> (300, 100)."""
    magnitude = 10 ** (len(str(value)) - 1)
    for step in (magnitude // 5 or 1, magnitude // 2 or 1, magnitude, 2 * magnitude, 5 * magnitude):
        if value <= 5 * step:
            break
    return math.ceil(value / step) * step, step


def chart_hours(rows, summary, colors):
    """Stacked bars: logs per hour (UTC), split by event type."""
    names = [item["event"] for item in summary["events"]]
    counts = Counter((row["timestamp_utc"][:13], row["event"]) for row in rows if row["timestamp_utc"])
    hours = sorted({hour for hour, _ in counts})
    width, height, left, top, bottom = 860, 300, 50, 44, 266
    body = []
    for column, name in enumerate(names):
        body.append(f'<rect class="e{colors[name]}" x="{left + 118 * column}" y="14" width="12" height="12" rx="3"/>')
        body.append(text(left + 118 * column + 18, 25, name, css="m", size=12))
    if not hours:
        body.append(text(width / 2, height / 2, "в логах нет поля blockTimestamp", css="m", anchor="middle"))
        return svg(width, height, "Логи по часам", body)
    limit, step = nice_top(max(sum(counts[hour, name] for name in names) for hour in hours))
    for tick in range(0, limit + 1, step):
        y = bottom - (bottom - top) * tick / limit
        body.append(f'<line class="g" x1="{left}" x2="{width - 14}" y1="{y:.1f}" y2="{y:.1f}" stroke-width="1"/>')
        body.append(text(left - 8, y + 4, str(tick), css="m", size=11, anchor="end", mono=True))
    band = (width - 14 - left) / len(hours)
    for column, hour in enumerate(hours):
        x, y = left + band * column + band * 0.16, float(bottom)
        parts = ", ".join(f"{name} {counts[hour, name]}" for name in names if counts[hour, name])
        total = sum(counts[hour, name] for name in names)
        day = f"{hour[8:10]}.{hour[5:7]}.{hour[:4]}"
        body.append(f"<g><title>{day}, час с {hour[-2:]}:00 UTC: {logs_text(total)} ({parts})</title>")
        for name in names:
            bar = (bottom - top) * counts[hour, name] / limit
            if bar:
                y -= bar
                size = f'width="{band * 0.68:.1f}" height="{bar:.1f}"'
                body.append(f'<rect class="e{colors[name]}" x="{x:.1f}" y="{y:.1f}" {size}/>')
        body.append("</g>")
        body.append(text(x + band * 0.34, bottom + 17, hour[-2:], css="m", size=11, anchor="middle", mono=True))
    return svg(width, height, "Логи по часам, UTC", body)


def chart_top_addresses(rows, summary, kinds, colors):
    """Horizontal bars: logs of the most active addresses, split by event type."""
    top = summary["top_addresses"]
    names = [item["event"] for item in summary["events"]]
    wanted = {item["address"] for item in top}
    counts = Counter()
    for row in rows:
        for address in {row["from"], row["to"]} & wanted:
            counts[address, row["event"]] += 1
    width, left, line = 860, 300, 32
    scale = (width - left - 70) / top[0]["logs"]
    body = []
    for rank, item in enumerate(top):
        y = 22 + line * rank
        address, x = item["address"], float(left)
        body.append(text(34, y + 15, str(rank + 1), css="m", size=12, anchor="end", mono=True))
        body.append(text(46, y + 15, short(address), size=13, mono=True))
        kind = kinds.get(address, "")
        if kind:
            body.append(kind_shape(kind, 171, y + 10, 8))
            body.append(text(182, y + 14, KINDS[kind][0], css="m", size=11))
        parts = ", ".join(f"{name} {counts[address, name]}" for name in names if counts[address, name])
        body.append(f"<g><title>{address}: {logs_text(item['logs'])} ({parts})</title>")
        for name in names:
            bar = scale * counts[address, name]
            if bar:
                body.append(
                    f'<rect class="e{colors[name]}" x="{x:.1f}" y="{y}" width="{bar:.1f}" height="20" rx="2"/>'
                )
                x += bar
        body.append("</g>")
        body.append(text(x + 8, y + 15, spaced(item["logs"]), size=13, weight=600))
    return svg(width, 34 + line * len(top), "Самые активные адреса", body)


def flow_event(events, summary):
    """The event that moves tokens between two addresses: the most frequent one with both a from and a to."""
    two_sided = {
        event["name"] for event in events if {"from", "to"} <= {parameter["column"] for parameter in event["inputs"]}
    }
    return next((item["event"] for item in summary["events"] if item["event"] in two_sided), None)


def chart_flows(rows, summary, kinds, event):
    """Arc diagram: who sends tokens to whom among the most active addresses.

    Arcs above the axis go from left to right, arcs below go back; the width
    grows with the number of logs.
    """
    top = [item["address"] for item in summary["top_addresses"]]
    place = {address: index for index, address in enumerate(top)}
    pairs = Counter(
        (row["from"], row["to"])
        for row in rows
        if row["event"] == event and row["from"] in place and row["to"] in place and row["from"] != row["to"]
    )
    width, height, axis = 860, 330, 152
    body = []
    if not pairs:
        body.append(text(width / 2, height / 2, "между этими адресами нет переводов", css="m", anchor="middle"))
        return svg(width, height, "Потоки токенов", body)
    gap = (width - 120) / max(len(top) - 1, 1)
    largest = max(pairs.values())
    for (sender, receiver), logs in sorted(pairs.items(), key=lambda item: (-item[1], item[0])):
        x1, x2 = 60 + gap * place[sender], 60 + gap * place[receiver]
        distance = abs(place[receiver] - place[sender])
        direction = "up" if x1 < x2 else "down"
        arc = f"M{x1:.1f} {axis} A{abs(x2 - x1) / 2:.1f} {min(118, 24 + 14 * distance)} 0 0 1 {x2:.1f} {axis}"
        body.append(
            f'<path class="{direction}" d="{arc}" fill="none" '
            f'stroke-width="{1.5 + 10.5 * logs / largest:.2f}" stroke-opacity="0.6" '
            f'stroke-linecap="round"><title>№ {place[sender] + 1} {short(sender)} → № {place[receiver] + 1} '
            f"{short(receiver)}: {logs_text(logs)} {event}</title></path>"
        )
    for address, index in place.items():
        x = 60 + gap * index
        kind = kinds.get(address, "")
        title = f"{address}, {KINDS[kind][0]}" if kind else address
        body.append(kind_shape(kind, x, axis, 26 if kind == "EOA+7702" else 30, title))
        body.append(text(x, axis + 4.5, str(index + 1), size=13, anchor="middle", weight=700))
        body.append(text(x, height - 14, short(address), css="m", size=10.5, anchor="middle", mono=True))
    return svg(width, height, f"Логи {event} между самыми активными адресами", body)


def load_verification(data_dir):
    """verify.json, but only if it was made for the decoded.csv that is in the folder now."""
    path = data_dir / "verify.json"
    if not path.exists():
        return None
    verification = json.loads(path.read_text(encoding="utf-8"))
    digest = hashlib.sha256((data_dir / "decoded.csv").read_bytes()).hexdigest()
    return verification if verification.get("decoded_csv_sha256") == digest else None


def page_data(summary, rows, verification, events):
    """Everything the page needs, packed compactly: addresses and transaction hashes are stored once."""
    names = [event["name"] for event in events]
    addresses = sorted({row[column] for row in rows for column in ("from", "to")} - {""}, key=str.lower)
    address_index = {address: index for index, address in enumerate(addresses)}
    transactions, transaction_index, packed = [], {}, []
    for row in rows:
        if row["tx_hash"] not in transaction_index:
            transaction_index[row["tx_hash"]] = len(transactions)
            transactions.append(row["tx_hash"])
        seconds = None
        if row["timestamp_utc"]:
            moment = datetime.strptime(row["timestamp_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            seconds = int(moment.timestamp())
        packed.append([
            row["block"], seconds, transaction_index[row["tx_hash"]], row["log_index"],
            names.index(row["event"]), address_index.get(row["from"], -1), address_index.get(row["to"], -1),
            str(row["amount_raw"]),
        ])
    return {
        "summary": summary,
        "verification": verification,
        "abi": events,
        "kinds": KINDS,
        "addresses": addresses,
        "transactions": transactions,
        "rows": packed,
    }


def dataset_id(summary):
    parameters = summary["parameters"]
    return f"{parameters['chain_id']} {parameters['contract']} {parameters['from_block']}-{parameters['to_block']}"


def choose_folder(report_dir, data_dir, dataset, publish):
    """REPORT_DIR, unless the dashboard that is already there belongs to another dataset."""
    page = report_dir / "index.html"
    if publish or not page.exists():
        return report_dir
    marker = re.search(r"<!-- dataset: (.*?) -->", page.read_text(encoding="utf-8")[:2000])
    return report_dir if marker and marker.group(1) == dataset else data_dir


def render(template, values):
    """Replaces every {{name}} of the template in one pass; a missing or an unknown placeholder is an error.

    One pass matters: the text that is put into the page is not searched for placeholders again.
    """
    names = set(PLACEHOLDER.findall(template))
    if names - set(values):
        raise ValueError(f"the page template has placeholders without a value: {sorted(names - set(values))}")
    if set(values) - names:
        raise ValueError(f"{sorted(set(values) - names)} is not in the page template")
    return PLACEHOLDER.sub(lambda match: values[match.group(1)], template)


def content_security_policy(page):
    """The policy of a finished page: nothing from the network, only the inline scripts and styles it has now.

    Every block is named by its SHA-256, so a text that gets into the page by mistake cannot run as a script.
    The JSON block with the data is not a script for the browser and needs no entry.
    """
    def sources(tag):
        blocks = re.findall(rf'<{tag}(?: id="[a-z]+")?>(.*?)</{tag}>', page, re.S)
        digests = {base64.b64encode(hashlib.sha256(block.encode("utf-8")).digest()).decode("ascii") for block in blocks}
        return " ".join(f"'sha256-{digest}'" for digest in sorted(digests))

    return (
        f"default-src 'none'; script-src {sources('script')}; style-src {sources('style')}; "
        "img-src data:; base-uri 'none'; form-action 'none'"
    )


def build(config):
    """Returns {relative file name: text} for the dashboard of the data in DATA_DIR."""
    data_dir = ROOT / config["DATA_DIR"]
    for name in ("summary.json", "decoded.csv"):
        if not (data_dir / name).exists():
            raise ValueError(f"{data_dir / name} not found: run scripts/decode.py first")
    summary = json.loads((data_dir / "summary.json").read_text(encoding="utf-8"))
    rows = read_rows(data_dir / "decoded.csv")
    verification = load_verification(data_dir)
    events = list(load_events(ROOT / config["ABI_FILE"], column_by_parameter(config)).values())
    colors = {event["name"]: index % len(PALETTE) for index, event in enumerate(events)}
    kinds = {item["address"]: item["kind"] for item in verification["token_balances"]} if verification else {}

    charts = {
        "events": chart_events(summary, colors),
        "hours": chart_hours(rows, summary, colors),
        "top_addresses": chart_top_addresses(rows, summary, kinds, colors),
        "flows": chart_flows(rows, summary, kinds, flow_event(events, summary)),
    }
    data = json.dumps(page_data(summary, rows, verification, events), separators=(",", ":"))
    values = {name: (DASHBOARD / file).read_text(encoding="utf-8") for name, file in PARTS.items()}
    values.update({f"chart_{name}": chart for name, chart in charts.items()})
    values["dataset"] = dataset_id(summary)
    values["data_json"] = data.replace("<", r"\u003c")
    files = {f"img/{name}.svg": chart for name, chart in charts.items()}
    template = (DASHBOARD / "page.html").read_text(encoding="utf-8")
    draft = render(template, dict(values, csp=""))
    files["index.html"] = render(template, dict(values, csp=content_security_policy(draft)))
    return files, summary, verification


def main():
    parser = argparse.ArgumentParser(description="Build the dashboard and the charts from the data in DATA_DIR.")
    parser.add_argument(
        "--publish", action="store_true",
        help="write into REPORT_DIR even if the dashboard there was built for another contract or block range",
    )
    arguments = parser.parse_args()

    config = load_config()
    files, summary, verification = build(config)
    report_dir, data_dir = ROOT / config["REPORT_DIR"], ROOT / config["DATA_DIR"]
    folder = choose_folder(report_dir, data_dir, dataset_id(summary), arguments.publish)
    (folder / "img").mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        write_text(folder / name, content)

    shown = config["REPORT_DIR"] if folder == report_dir else config["DATA_DIR"]
    if folder != report_dir:
        print(f"[report] {config['REPORT_DIR']}/index.html shows another dataset and is left as it is")
        print("[report] to replace it, run: python scripts/report.py --publish")
    if verification is None:
        print("[report] WARNING: no verify.json for this decoded.csv, the dashboard marks the checks as not run")
    print(f"[report] saved {shown}/index.html and {len(files) - 1} charts in {shown}/img")
    print(f"[report] open {shown}/index.html in a browser")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as error:
        sys.exit(f"ERROR: {error}")
