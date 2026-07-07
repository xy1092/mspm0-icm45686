#!/usr/bin/env python3
"""Receive and analyze ICM45686 UART samples.

The MSPM0G3507 test firmware prints lines like:

  n=12 st=0 who=0xE9 A[g]=0.01,-0.02,1.00 G[dps]=0.03,-0.01,0.02 PRY=1.20,0.10,0.00 T=26.50

This tool captures those samples from a Linux serial port, writes CSV, and
generates a Markdown summary for static or dynamic gyro tests.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import glob
import math
import os
import re
import select
import sys
import termios
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, List, Optional, Sequence, TextIO


FLOAT_RE = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
TEXT_SAMPLE_RE = re.compile(
    r"n=(?P<n>\d+)\s+"
    r"st=(?P<status>-?\d+)\s+"
    r"who=(?P<who>0x[0-9A-Fa-f]+|\d+)\s+"
    r"A\[g\]=(?P<ax>{f}),(?P<ay>{f}),(?P<az>{f})\s+"
    r"G\[dps\]=(?P<gx>{f}),(?P<gy>{f}),(?P<gz>{f})\s+"
    r"PRY=(?P<pitch>{f}),(?P<roll>{f}),(?P<yaw>{f})\s+"
    r"T=(?P<temp>{f})".format(f=FLOAT_RE)
)

CSV_FIELDS = [
    "host_iso",
    "host_time_s",
    "elapsed_s",
    "sample_count",
    "status",
    "whoami",
    "ax_g",
    "ay_g",
    "az_g",
    "gx_dps",
    "gy_dps",
    "gz_dps",
    "gyro_mag_dps",
    "accel_mag_g",
    "pitch_deg",
    "roll_deg",
    "yaw_deg",
    "temp_c",
    "raw_line",
]


@dataclass
class Sample:
    host_time_s: float
    elapsed_s: float
    sample_count: int
    status: int
    whoami: int
    ax_g: float
    ay_g: float
    az_g: float
    gx_dps: float
    gy_dps: float
    gz_dps: float
    pitch_deg: float
    roll_deg: float
    yaw_deg: float
    temp_c: float
    raw_line: str = ""

    @property
    def gyro_mag_dps(self) -> float:
        return math.sqrt(
            self.gx_dps * self.gx_dps
            + self.gy_dps * self.gy_dps
            + self.gz_dps * self.gz_dps
        )

    @property
    def accel_mag_g(self) -> float:
        return math.sqrt(self.ax_g * self.ax_g + self.ay_g * self.ay_g + self.az_g * self.az_g)


def baud_to_constant(baud: int) -> int:
    name = f"B{baud}"
    if not hasattr(termios, name):
        supported = sorted(
            int(k[1:]) for k in dir(termios) if k.startswith("B") and k[1:].isdigit()
        )
        raise ValueError(f"Unsupported baud rate {baud}. Supported rates include: {supported}")
    return getattr(termios, name)


class PosixSerial:
    def __init__(self, port: str, baud: int) -> None:
        self.port = port
        self.baud = baud
        self.fd: Optional[int] = None
        self.old_attrs = None

    def __enter__(self) -> "PosixSerial":
        fd = os.open(self.port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        self.fd = fd
        self.old_attrs = termios.tcgetattr(fd)

        attrs = termios.tcgetattr(fd)
        baud_const = baud_to_constant(self.baud)
        attrs[0] = 0
        attrs[1] = 0
        attrs[2] = attrs[2] & ~(termios.PARENB | termios.CSTOPB | termios.CSIZE)
        if hasattr(termios, "CRTSCTS"):
            attrs[2] = attrs[2] & ~termios.CRTSCTS
        attrs[2] = attrs[2] | termios.CS8 | termios.CREAD | termios.CLOCAL
        attrs[3] = 0
        attrs[4] = baud_const
        attrs[5] = baud_const
        attrs[6][termios.VMIN] = 0
        attrs[6][termios.VTIME] = 0

        termios.tcsetattr(fd, termios.TCSANOW, attrs)
        termios.tcflush(fd, termios.TCIOFLUSH)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:  # type: ignore[no-untyped-def]
        if self.fd is not None and self.old_attrs is not None:
            termios.tcsetattr(self.fd, termios.TCSANOW, self.old_attrs)
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def lines(self, stop_after_s: float) -> Iterator[str]:
        assert self.fd is not None
        deadline = None if stop_after_s <= 0 else time.monotonic() + stop_after_s
        buffer = bytearray()

        while True:
            if deadline is not None and time.monotonic() >= deadline:
                break

            timeout = 0.2
            if deadline is not None:
                timeout = max(0.0, min(timeout, deadline - time.monotonic()))

            readable, _, _ = select.select([self.fd], [], [], timeout)
            if not readable:
                continue

            try:
                chunk = os.read(self.fd, 4096)
            except BlockingIOError:
                continue

            if not chunk:
                continue

            buffer.extend(chunk)
            while b"\n" in buffer:
                line_bytes, _, rest = buffer.partition(b"\n")
                buffer = bytearray(rest)
                yield line_bytes.decode("utf-8", errors="replace").strip()

        if buffer:
            yield buffer.decode("utf-8", errors="replace").strip()


def parse_text_sample(line: str, host_time_s: float, elapsed_s: float) -> Optional[Sample]:
    m = TEXT_SAMPLE_RE.fullmatch(line.strip())
    if not m:
        return None

    return Sample(
        host_time_s=host_time_s,
        elapsed_s=elapsed_s,
        sample_count=int(m.group("n")),
        status=int(m.group("status")),
        whoami=int(m.group("who"), 0),
        ax_g=float(m.group("ax")),
        ay_g=float(m.group("ay")),
        az_g=float(m.group("az")),
        gx_dps=float(m.group("gx")),
        gy_dps=float(m.group("gy")),
        gz_dps=float(m.group("gz")),
        pitch_deg=float(m.group("pitch")),
        roll_deg=float(m.group("roll")),
        yaw_deg=float(m.group("yaw")),
        temp_c=float(m.group("temp")),
        raw_line=line,
    )


def parse_data_csv_line(line: str, host_time_s: float, elapsed_s: float) -> Optional[Sample]:
    if not line.startswith("DATA,"):
        return None
    parts = [p.strip() for p in line.split(",")]
    if len(parts) < 14:
        return None
    try:
        return Sample(
            host_time_s=host_time_s,
            elapsed_s=elapsed_s,
            sample_count=int(parts[1]),
            status=int(parts[2]),
            whoami=int(parts[3], 0),
            ax_g=float(parts[4]),
            ay_g=float(parts[5]),
            az_g=float(parts[6]),
            gx_dps=float(parts[7]),
            gy_dps=float(parts[8]),
            gz_dps=float(parts[9]),
            pitch_deg=float(parts[10]),
            roll_deg=float(parts[11]),
            yaw_deg=float(parts[12]),
            temp_c=float(parts[13]),
            raw_line=line,
        )
    except ValueError:
        return None


def parse_sample(line: str, host_time_s: float, elapsed_s: float) -> Optional[Sample]:
    return parse_data_csv_line(line, host_time_s, elapsed_s) or parse_text_sample(
        line, host_time_s, elapsed_s
    )


def detect_default_port() -> Optional[str]:
    ports = sorted(glob.glob("/dev/ttyACM*") + glob.glob("/dev/ttyUSB*"))
    return ports[0] if ports else None


def capture_serial(
    port: str,
    baud: int,
    duration_s: float,
    print_every_s: float,
    quiet: bool,
) -> List[Sample]:
    records: List[Sample] = []
    capture_start_mono = time.monotonic()
    first_host: Optional[float] = None
    last_print = capture_start_mono
    raw_lines = 0

    if not quiet:
        duration_text = "until Ctrl-C" if duration_s <= 0 else f"{duration_s:.1f}s"
        print(f"Capturing {duration_text} from {port} at {baud} baud...")

    try:
        with PosixSerial(port, baud) as serial:
            for line in serial.lines(duration_s):
                raw_lines += 1
                host_time = time.time()
                if first_host is None:
                    first_host = host_time
                elapsed = host_time - first_host
                sample = parse_sample(line, host_time, elapsed)
                if sample is None:
                    if not quiet and raw_lines <= 5:
                        print(f"skip: {line}")
                    continue
                records.append(sample)

                now = time.monotonic()
                if not quiet and print_every_s > 0 and (now - last_print) >= print_every_s:
                    last_print = now
                    print(
                        f"[{sample.elapsed_s:7.2f}s] n={sample.sample_count} "
                        f"G=({sample.gx_dps:+.2f},{sample.gy_dps:+.2f},{sample.gz_dps:+.2f}) dps "
                        f"|G|={sample.gyro_mag_dps:.2f} dps "
                        f"PRY=({sample.pitch_deg:+.2f},{sample.roll_deg:+.2f},{sample.yaw_deg:+.2f})"
                    )
    except KeyboardInterrupt:
        if not quiet:
            print("\nCapture stopped by user.")

    if not quiet:
        print(f"Parsed {len(records)} samples from {raw_lines} received lines.")
    return records


def load_tool_csv(path: Path) -> List[Sample]:
    records: List[Sample] = []
    with path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                records.append(
                    Sample(
                        host_time_s=float(row.get("host_time_s") or 0.0),
                        elapsed_s=float(row.get("elapsed_s") or 0.0),
                        sample_count=int(row["sample_count"]),
                        status=int(row["status"]),
                        whoami=int(row["whoami"], 0),
                        ax_g=float(row["ax_g"]),
                        ay_g=float(row["ay_g"]),
                        az_g=float(row["az_g"]),
                        gx_dps=float(row["gx_dps"]),
                        gy_dps=float(row["gy_dps"]),
                        gz_dps=float(row["gz_dps"]),
                        pitch_deg=float(row["pitch_deg"]),
                        roll_deg=float(row["roll_deg"]),
                        yaw_deg=float(row["yaw_deg"]),
                        temp_c=float(row["temp_c"]),
                        raw_line=row.get("raw_line") or "",
                    )
                )
            except (KeyError, ValueError):
                continue
    normalize_elapsed(records)
    return records


def load_raw_lines(lines: Iterable[str], assume_period_s: float) -> List[Sample]:
    records: List[Sample] = []
    for line in lines:
        elapsed = len(records) * assume_period_s
        sample = parse_sample(line.strip(), elapsed, elapsed)
        if sample is not None:
            sample.elapsed_s = elapsed
            sample.host_time_s = elapsed
            records.append(sample)
    return records


def input_looks_like_tool_csv(path: Path) -> bool:
    if path.suffix.lower() == ".csv":
        return True
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            first = f.readline()
        return first.startswith("host_iso,") or first.startswith("host_time_s,")
    except OSError:
        return False


def normalize_elapsed(records: Sequence[Sample]) -> None:
    if not records:
        return
    first = records[0].elapsed_s
    if any(r.elapsed_s != 0.0 for r in records):
        for r in records:
            r.elapsed_s -= first


def read_input(path_text: str, assume_period_s: float) -> List[Sample]:
    if path_text == "-":
        return load_raw_lines(sys.stdin, assume_period_s)

    path = Path(path_text)
    if input_looks_like_tool_csv(path):
        records = load_tool_csv(path)
        if records:
            return records

    with path.open("r", encoding="utf-8", errors="replace") as f:
        return load_raw_lines(f, assume_period_s)


def host_iso(host_time_s: float) -> str:
    if host_time_s < 1_000_000_000:
        return ""
    return dt.datetime.fromtimestamp(host_time_s).isoformat(timespec="milliseconds")


def write_csv(records: Sequence[Sample], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for r in records:
            writer.writerow(
                {
                    "host_iso": host_iso(r.host_time_s),
                    "host_time_s": f"{r.host_time_s:.6f}",
                    "elapsed_s": f"{r.elapsed_s:.6f}",
                    "sample_count": r.sample_count,
                    "status": r.status,
                    "whoami": f"0x{r.whoami:02X}",
                    "ax_g": f"{r.ax_g:.6f}",
                    "ay_g": f"{r.ay_g:.6f}",
                    "az_g": f"{r.az_g:.6f}",
                    "gx_dps": f"{r.gx_dps:.6f}",
                    "gy_dps": f"{r.gy_dps:.6f}",
                    "gz_dps": f"{r.gz_dps:.6f}",
                    "gyro_mag_dps": f"{r.gyro_mag_dps:.6f}",
                    "accel_mag_g": f"{r.accel_mag_g:.6f}",
                    "pitch_deg": f"{r.pitch_deg:.6f}",
                    "roll_deg": f"{r.roll_deg:.6f}",
                    "yaw_deg": f"{r.yaw_deg:.6f}",
                    "temp_c": f"{r.temp_c:.6f}",
                    "raw_line": r.raw_line,
                }
            )


def series(records: Sequence[Sample], attr: str) -> List[float]:
    return [float(getattr(r, attr)) for r in records]


def quantile(values: Sequence[float], q: float) -> float:
    if not values:
        return math.nan
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil(q * len(ordered)) - 1))
    return ordered[idx]


def calc_stats(values: Sequence[float]) -> dict:
    if not values:
        return {
            "n": 0,
            "mean": math.nan,
            "std": math.nan,
            "rms": math.nan,
            "min": math.nan,
            "max": math.nan,
            "p2p": math.nan,
            "p95_abs": math.nan,
            "peak_abs": math.nan,
        }

    n = len(values)
    mean = sum(values) / n
    var = sum((v - mean) * (v - mean) for v in values) / n
    rms = math.sqrt(sum(v * v for v in values) / n)
    min_v = min(values)
    max_v = max(values)
    abs_values = [abs(v) for v in values]
    return {
        "n": n,
        "mean": mean,
        "std": math.sqrt(var),
        "rms": rms,
        "min": min_v,
        "max": max_v,
        "p2p": max_v - min_v,
        "p95_abs": quantile(abs_values, 0.95),
        "peak_abs": max(abs_values),
    }


def fmt(value: float, digits: int = 3) -> str:
    if math.isnan(value):
        return "n/a"
    return f"{value:.{digits}f}"


def table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> List[str]:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return lines


def duration_s(records: Sequence[Sample]) -> float:
    if len(records) < 2:
        return 0.0
    return max(0.0, records[-1].elapsed_s - records[0].elapsed_s)


def sample_rate_hz(records: Sequence[Sample]) -> float:
    dur = duration_s(records)
    if len(records) < 2 or dur <= 0:
        return math.nan
    return (len(records) - 1) / dur


def sample_period_s(records: Sequence[Sample]) -> float:
    rate = sample_rate_hz(records)
    if math.isnan(rate) or rate <= 0:
        return 0.0
    return 1.0 / rate


def base_summary(records: Sequence[Sample], mode: str) -> List[str]:
    dur = duration_s(records)
    status_counts = Counter(r.status for r in records)
    who_values = sorted({r.whoami for r in records})
    sample_drops = 0
    if len(records) >= 2:
        expected = records[-1].sample_count - records[0].sample_count + 1
        if expected > 0:
            sample_drops = max(0, expected - len(records))

    lines = [
        f"# ICM45686 Gyro {mode.capitalize()} Test Summary",
        "",
        f"- Generated: {dt.datetime.now().isoformat(timespec='seconds')}",
        f"- Samples: {len(records)}",
        f"- Duration: {fmt(dur, 3)} s",
        f"- Host sample rate: {fmt(sample_rate_hz(records), 3)} Hz",
        f"- Sample count range: {records[0].sample_count} to {records[-1].sample_count}",
        f"- Estimated dropped samples: {sample_drops}",
        f"- WHO_AM_I values: {', '.join(f'0x{v:02X}' for v in who_values)}",
        f"- Status counts: {dict(sorted(status_counts.items()))}",
        "",
    ]
    return lines


def add_environment_summary(lines: List[str], records: Sequence[Sample]) -> None:
    accel_mag = [r.accel_mag_g for r in records]
    temp = series(records, "temp_c")
    temp_stats = calc_stats(temp)
    acc_stats = calc_stats(accel_mag)

    lines.extend(
        [
            "## Environment",
            "",
            *table(
                ["Metric", "Value"],
                [
                    ["Accel magnitude mean", f"{fmt(acc_stats['mean'], 4)} g"],
                    ["Accel magnitude std", f"{fmt(acc_stats['std'], 4)} g"],
                    ["Accel magnitude min/max", f"{fmt(acc_stats['min'], 4)} / {fmt(acc_stats['max'], 4)} g"],
                    ["Temperature mean", f"{fmt(temp_stats['mean'], 3)} C"],
                    ["Temperature min/max", f"{fmt(temp_stats['min'], 3)} / {fmt(temp_stats['max'], 3)} C"],
                    ["Temperature delta", f"{fmt(temp[-1] - temp[0], 3)} C" if len(temp) >= 2 else "n/a"],
                ],
            ),
            "",
        ]
    )


def static_summary(records: Sequence[Sample], static_threshold_dps: float) -> str:
    lines = base_summary(records, "static")
    dur = duration_s(records)
    gyro_mag = [r.gyro_mag_dps for r in records]
    active = [g for g in gyro_mag if g >= static_threshold_dps]

    lines.extend(
        [
            "## Static Check",
            "",
            *table(
                ["Metric", "Value"],
                [
                    ["Static threshold", f"{fmt(static_threshold_dps, 2)} dps"],
                    ["Samples above threshold", f"{len(active)} / {len(records)}"],
                    ["Peak gyro magnitude", f"{fmt(max(gyro_mag) if gyro_mag else math.nan, 3)} dps"],
                ],
            ),
            "",
        ]
    )

    rows = []
    for label, attr in [
        ("GX", "gx_dps"),
        ("GY", "gy_dps"),
        ("GZ", "gz_dps"),
    ]:
        st = calc_stats(series(records, attr))
        rows.append(
            [
                label,
                fmt(st["mean"], 5),
                fmt(st["std"], 5),
                fmt(st["rms"], 5),
                fmt(st["p2p"], 5),
                fmt(st["peak_abs"], 5),
            ]
        )

    lines.extend(
        [
            "## Gyro Zero-Rate Stats",
            "",
            *table(
                ["Axis", "Bias mean dps", "Noise std dps", "RMS dps", "Peak-to-peak dps", "Peak abs dps"],
                rows,
            ),
            "",
        ]
    )

    drift_rows = []
    for label, attr in [
        ("Pitch", "pitch_deg"),
        ("Roll", "roll_deg"),
        ("Yaw", "yaw_deg"),
    ]:
        values = series(records, attr)
        delta = values[-1] - values[0] if len(values) >= 2 else math.nan
        rate = delta / dur * 60.0 if dur > 0 else math.nan
        st = calc_stats(values)
        drift_rows.append([label, fmt(values[0], 4), fmt(values[-1], 4), fmt(delta, 4), fmt(rate, 4), fmt(st["p2p"], 4)])

    lines.extend(
        [
            "## Attitude Drift",
            "",
            *table(
                ["Axis", "Start deg", "End deg", "Delta deg", "Drift deg/min", "Peak-to-peak deg"],
                drift_rows,
            ),
            "",
        ]
    )

    add_environment_summary(lines, records)
    return "\n".join(lines) + "\n"


def find_active_segments(records: Sequence[Sample], threshold_dps: float) -> List[dict]:
    segments: List[dict] = []
    current: Optional[dict] = None
    dt_s = sample_period_s(records)

    for r in records:
        mag = r.gyro_mag_dps
        active = mag >= threshold_dps
        if active and current is None:
            current = {
                "start": r.elapsed_s,
                "end": r.elapsed_s,
                "samples": 1,
                "peak": mag,
            }
        elif active and current is not None:
            current["end"] = r.elapsed_s
            current["samples"] += 1
            current["peak"] = max(current["peak"], mag)
        elif not active and current is not None:
            current["duration"] = max(dt_s, current["end"] - current["start"])
            segments.append(current)
            current = None

    if current is not None:
        current["duration"] = max(dt_s, current["end"] - current["start"])
        segments.append(current)

    return segments


def dynamic_summary(records: Sequence[Sample], dynamic_threshold_dps: float) -> str:
    lines = base_summary(records, "dynamic")
    gyro_mag = [r.gyro_mag_dps for r in records]
    mag_stats = calc_stats(gyro_mag)
    segments = find_active_segments(records, dynamic_threshold_dps)
    active_samples = sum(seg["samples"] for seg in segments)
    active_ratio = (active_samples / len(records) * 100.0) if records else math.nan

    lines.extend(
        [
            "## Motion Overview",
            "",
            *table(
                ["Metric", "Value"],
                [
                    ["Dynamic threshold", f"{fmt(dynamic_threshold_dps, 2)} dps"],
                    ["Active samples", f"{active_samples} / {len(records)} ({fmt(active_ratio, 2)}%)"],
                    ["Active segments", str(len(segments))],
                    ["Gyro magnitude mean", f"{fmt(mag_stats['mean'], 3)} dps"],
                    ["Gyro magnitude RMS", f"{fmt(mag_stats['rms'], 3)} dps"],
                    ["Gyro magnitude P95", f"{fmt(mag_stats['p95_abs'], 3)} dps"],
                    ["Gyro magnitude peak", f"{fmt(mag_stats['peak_abs'], 3)} dps"],
                ],
            ),
            "",
        ]
    )

    rows = []
    for label, attr in [
        ("GX", "gx_dps"),
        ("GY", "gy_dps"),
        ("GZ", "gz_dps"),
    ]:
        st = calc_stats(series(records, attr))
        rows.append(
            [
                label,
                fmt(st["mean"], 4),
                fmt(st["rms"], 4),
                fmt(st["p95_abs"], 4),
                fmt(st["peak_abs"], 4),
                fmt(st["p2p"], 4),
            ]
        )

    lines.extend(
        [
            "## Gyro Axis Stats",
            "",
            *table(["Axis", "Mean dps", "RMS dps", "P95 abs dps", "Peak abs dps", "Peak-to-peak dps"], rows),
            "",
        ]
    )

    top_segments = sorted(segments, key=lambda s: s["peak"], reverse=True)[:8]
    if top_segments:
        segment_rows = [
            [
                str(i + 1),
                fmt(seg["start"], 3),
                fmt(seg["end"], 3),
                fmt(seg["duration"], 3),
                str(seg["samples"]),
                fmt(seg["peak"], 3),
            ]
            for i, seg in enumerate(top_segments)
        ]
        lines.extend(
            [
                "## Strongest Motion Segments",
                "",
                *table(["Rank", "Start s", "End s", "Duration s", "Samples", "Peak gyro mag dps"], segment_rows),
                "",
            ]
        )

    attitude_rows = []
    for label, attr in [
        ("Pitch", "pitch_deg"),
        ("Roll", "roll_deg"),
        ("Yaw", "yaw_deg"),
    ]:
        st = calc_stats(series(records, attr))
        attitude_rows.append([label, fmt(st["min"], 3), fmt(st["max"], 3), fmt(st["p2p"], 3)])

    lines.extend(
        [
            "## Attitude Range",
            "",
            *table(["Axis", "Min deg", "Max deg", "Range deg"], attitude_rows),
            "",
        ]
    )

    add_environment_summary(lines, records)
    return "\n".join(lines) + "\n"


def write_summary(
    records: Sequence[Sample],
    path: Path,
    mode: str,
    static_threshold_dps: float,
    dynamic_threshold_dps: float,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if mode == "static":
        text = static_summary(records, static_threshold_dps)
    else:
        text = dynamic_summary(records, dynamic_threshold_dps)
    path.write_text(text, encoding="utf-8")


def default_output_paths(mode: str, out_dir: Path) -> tuple[Path, Path]:
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    base = out_dir / f"gyro_{mode}_{stamp}"
    return base.with_suffix(".csv"), base.with_suffix(".md")


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Capture ICM45686 UART gyro samples and write CSV plus analysis report."
    )
    parser.add_argument("--port", help="Serial port, for example /dev/ttyACM0 or /dev/ttyUSB0.")
    parser.add_argument("--baud", type=int, default=115200, help="Serial baud rate. Default: 115200.")
    parser.add_argument(
        "--mode",
        choices=("static", "dynamic"),
        default="static",
        help="Analysis mode. Static focuses on bias/noise; dynamic focuses on peak/rms motion.",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=60.0,
        help="Capture duration in seconds. Use 0 to run until Ctrl-C. Default: 60.",
    )
    parser.add_argument(
        "--input",
        help="Analyze an existing receiver CSV or raw UART log instead of opening a serial port. Use '-' for stdin.",
    )
    parser.add_argument("--out-dir", default="captures", help="Output directory. Default: captures.")
    parser.add_argument("--csv", dest="csv_path", help="CSV output path.")
    parser.add_argument("--summary", dest="summary_path", help="Markdown summary output path.")
    parser.add_argument(
        "--assume-period",
        type=float,
        default=0.02,
        help="Sample period used for raw log input that has no timestamps. Default: 0.02s.",
    )
    parser.add_argument(
        "--static-threshold-dps",
        type=float,
        default=3.0,
        help="Static-test motion warning threshold using gyro magnitude. Default: 3 dps.",
    )
    parser.add_argument(
        "--dynamic-threshold-dps",
        type=float,
        default=15.0,
        help="Dynamic-test active motion threshold using gyro magnitude. Default: 15 dps.",
    )
    parser.add_argument(
        "--print-every",
        type=float,
        default=1.0,
        help="Progress print interval while receiving serial data. Default: 1s.",
    )
    parser.add_argument("--quiet", action="store_true", help="Reduce console output.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    out_dir = Path(args.out_dir)
    csv_path, summary_path = default_output_paths(args.mode, out_dir)
    if args.csv_path:
        csv_path = Path(args.csv_path)
    if args.summary_path:
        summary_path = Path(args.summary_path)

    if args.input:
        records = read_input(args.input, args.assume_period)
    else:
        port = args.port or detect_default_port()
        if not port:
            print("No serial port found. Pass --port /dev/ttyACM0 or --input uart.log.", file=sys.stderr)
            return 2
        records = capture_serial(
            port=port,
            baud=args.baud,
            duration_s=args.duration,
            print_every_s=args.print_every,
            quiet=args.quiet,
        )

    if not records:
        print("No ICM45686 samples were parsed.", file=sys.stderr)
        return 1

    normalize_elapsed(records)
    write_csv(records, csv_path)
    write_summary(
        records,
        summary_path,
        mode=args.mode,
        static_threshold_dps=args.static_threshold_dps,
        dynamic_threshold_dps=args.dynamic_threshold_dps,
    )

    if not args.quiet:
        print(f"CSV:     {csv_path}")
        print(f"Summary: {summary_path}")
        print(f"Samples: {len(records)}, duration: {fmt(duration_s(records), 3)} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
