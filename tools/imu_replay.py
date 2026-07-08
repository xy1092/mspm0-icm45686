#!/usr/bin/env python3
"""Replay ICM45686 logs through host-side attitude filters.

This tool accepts the CSV/raw UART formats handled by gyro_capture.py and runs
the same lightweight complementary and 6-axis Mahony filters used on the target.
It is meant for tuning thresholds before the car is available.
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from gyro_capture import Sample, read_input


RAD_TO_DEG = 57.2957795
DEG_TO_RAD = 0.0174532925
MIN_NORM_SQ = 1.0e-6
TWO_PI = 6.283185307


@dataclass
class AttitudeState:
    pitch_deg: float = 0.0
    roll_deg: float = 0.0
    yaw_deg: float = 0.0
    qw: float = 1.0
    qx: float = 0.0
    qy: float = 0.0
    qz: float = 0.0
    ix: float = 0.0
    iy: float = 0.0
    iz: float = 0.0


@dataclass
class BiasState:
    x_dps: float = 0.0
    y_dps: float = 0.0
    z_dps: float = 0.0
    stationary: bool = False
    stationary_count: int = 0


@dataclass
class LowPassState:
    initialized: bool = False
    ax_g: float = 0.0
    ay_g: float = 0.0
    az_g: float = 0.0
    gx_dps: float = 0.0
    gy_dps: float = 0.0
    gz_dps: float = 0.0


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def lpf_alpha(cutoff_hz: float, dt_s: float) -> float:
    if cutoff_hz <= 0.0 or dt_s <= 0.0:
        return 1.0
    x = TWO_PI * cutoff_hz * dt_s
    return clamp(x / (1.0 + x), 0.0, 1.0)


def lpf_step(prev: float, value: float, cutoff_hz: float, dt_s: float) -> float:
    alpha = lpf_alpha(cutoff_hz, dt_s)
    return prev + alpha * (value - prev)


def apply_lowpass(
    state: LowPassState,
    sample: Sample,
    gx_dps: float,
    gy_dps: float,
    gz_dps: float,
    dt_s: float,
    accel_cutoff_hz: float,
    gyro_cutoff_hz: float,
) -> Tuple[Sample, float, float, float]:
    if not state.initialized:
        state.ax_g = sample.ax_g
        state.ay_g = sample.ay_g
        state.az_g = sample.az_g
        state.gx_dps = gx_dps
        state.gy_dps = gy_dps
        state.gz_dps = gz_dps
        state.initialized = True
    else:
        state.ax_g = lpf_step(state.ax_g, sample.ax_g, accel_cutoff_hz, dt_s)
        state.ay_g = lpf_step(state.ay_g, sample.ay_g, accel_cutoff_hz, dt_s)
        state.az_g = lpf_step(state.az_g, sample.az_g, accel_cutoff_hz, dt_s)
        state.gx_dps = lpf_step(state.gx_dps, gx_dps, gyro_cutoff_hz, dt_s)
        state.gy_dps = lpf_step(state.gy_dps, gy_dps, gyro_cutoff_hz, dt_s)
        state.gz_dps = lpf_step(state.gz_dps, gz_dps, gyro_cutoff_hz, dt_s)

    filtered = replace(
        sample,
        ax_g=state.ax_g,
        ay_g=state.ay_g,
        az_g=state.az_g,
        gx_dps=state.gx_dps,
        gy_dps=state.gy_dps,
        gz_dps=state.gz_dps,
    )
    return filtered, state.gx_dps, state.gy_dps, state.gz_dps


def accel_norm(sample: Sample) -> float:
    return math.sqrt(
        sample.ax_g * sample.ax_g +
        sample.ay_g * sample.ay_g +
        sample.az_g * sample.az_g
    )


def accel_is_trusted(sample: Sample, trust_window_g: float) -> Tuple[bool, float]:
    norm_sq = sample.ax_g * sample.ax_g + sample.ay_g * sample.ay_g + sample.az_g * sample.az_g
    if norm_sq <= MIN_NORM_SQ:
        return False, 0.0
    norm = math.sqrt(norm_sq)
    if trust_window_g <= 0.0:
        return True, norm
    return abs(norm - 1.0) <= trust_window_g, norm


def update_stationary(
    bias: BiasState,
    sample: Sample,
    gx_dps: float,
    gy_dps: float,
    gz_dps: float,
    gyro_threshold_dps: float,
    accel_threshold_g: float,
    hold_samples: int,
) -> None:
    gyro_mag = math.sqrt(gx_dps * gx_dps + gy_dps * gy_dps + gz_dps * gz_dps)
    acc_err = abs(accel_norm(sample) - 1.0)
    instant = gyro_mag <= gyro_threshold_dps and acc_err <= accel_threshold_g
    hold = max(1, hold_samples)
    if instant:
        bias.stationary_count = min(hold, bias.stationary_count + 1)
    else:
        bias.stationary_count = 0
    bias.stationary = bias.stationary_count >= hold


def update_bias(
    bias: BiasState,
    raw_gx_dps: float,
    raw_gy_dps: float,
    raw_gz_dps: float,
    learning_rate: float,
) -> None:
    alpha = clamp(learning_rate, 0.0, 1.0)
    if not bias.stationary or alpha <= 0.0:
        return
    bias.x_dps += (raw_gx_dps - bias.x_dps) * alpha
    bias.y_dps += (raw_gy_dps - bias.y_dps) * alpha
    bias.z_dps += (raw_gz_dps - bias.z_dps) * alpha


def update_complementary(
    state: AttitudeState,
    sample: Sample,
    gx_dps: float,
    gy_dps: float,
    gz_dps: float,
    dt_s: float,
    alpha: float,
    accel_trust_window_g: float,
) -> None:
    gyro_pitch = state.pitch_deg + gx_dps * dt_s
    gyro_roll = state.roll_deg + gy_dps * dt_s
    trusted, _ = accel_is_trusted(sample, accel_trust_window_g)
    if trusted:
        acc_pitch = math.atan2(sample.ay_g, sample.az_g) * RAD_TO_DEG
        acc_roll = math.atan2(
            -sample.ax_g,
            math.sqrt(sample.ay_g * sample.ay_g + sample.az_g * sample.az_g),
        ) * RAD_TO_DEG
        state.pitch_deg = alpha * gyro_pitch + (1.0 - alpha) * acc_pitch
        state.roll_deg = alpha * gyro_roll + (1.0 - alpha) * acc_roll
    else:
        state.pitch_deg = gyro_pitch
        state.roll_deg = gyro_roll
    state.yaw_deg += gz_dps * dt_s


def euler_from_quat(state: AttitudeState) -> None:
    qw, qx, qy, qz = state.qw, state.qx, state.qy, state.qz
    state.pitch_deg = math.atan2(
        2.0 * (qw * qx + qy * qz),
        1.0 - 2.0 * (qx * qx + qy * qy),
    ) * RAD_TO_DEG
    sin_pitch_y = 2.0 * (qw * qy - qz * qx)
    state.roll_deg = math.asin(clamp(sin_pitch_y, -1.0, 1.0)) * RAD_TO_DEG
    state.yaw_deg = math.atan2(
        2.0 * (qw * qz + qx * qy),
        1.0 - 2.0 * (qy * qy + qz * qz),
    ) * RAD_TO_DEG


def update_mahony(
    state: AttitudeState,
    sample: Sample,
    gx_dps: float,
    gy_dps: float,
    gz_dps: float,
    dt_s: float,
    kp: float,
    ki: float,
    accel_trust_window_g: float,
) -> None:
    gx = gx_dps * DEG_TO_RAD
    gy = gy_dps * DEG_TO_RAD
    gz = gz_dps * DEG_TO_RAD
    trusted, norm = accel_is_trusted(sample, accel_trust_window_g)
    if trusted:
        ax = sample.ax_g / norm
        ay = sample.ay_g / norm
        az = sample.az_g / norm
        halfvx = state.qx * state.qz - state.qw * state.qy
        halfvy = state.qw * state.qx + state.qy * state.qz
        halfvz = state.qw * state.qw - 0.5 + state.qz * state.qz
        halfex = ay * halfvz - az * halfvy
        halfey = az * halfvx - ax * halfvz
        halfez = ax * halfvy - ay * halfvx
        if ki > 0.0:
            state.ix += ki * halfex * dt_s
            state.iy += ki * halfey * dt_s
            state.iz += ki * halfez * dt_s
            gx += state.ix
            gy += state.iy
            gz += state.iz
        else:
            state.ix = 0.0
            state.iy = 0.0
            state.iz = 0.0
        gx += kp * halfex
        gy += kp * halfey
        gz += kp * halfez

    gx *= 0.5 * dt_s
    gy *= 0.5 * dt_s
    gz *= 0.5 * dt_s

    qw, qx, qy, qz = state.qw, state.qx, state.qy, state.qz
    state.qw += -qx * gx - qy * gy - qz * gz
    state.qx += qw * gx + qy * gz - qz * gy
    state.qy += qw * gy - qx * gz + qz * gx
    state.qz += qw * gz + qx * gy - qy * gx

    norm_sq = state.qw * state.qw + state.qx * state.qx + state.qy * state.qy + state.qz * state.qz
    if norm_sq > MIN_NORM_SQ:
        inv_norm = 1.0 / math.sqrt(norm_sq)
        state.qw *= inv_norm
        state.qx *= inv_norm
        state.qy *= inv_norm
        state.qz *= inv_norm
    else:
        state.qw, state.qx, state.qy, state.qz = 1.0, 0.0, 0.0, 0.0
        state.ix = state.iy = state.iz = 0.0

    euler_from_quat(state)


def sample_dt(records: Sequence[Sample], index: int, assume_period_s: float, max_dt_s: float) -> float:
    if index <= 0:
        return assume_period_s
    dt_s = records[index].elapsed_s - records[index - 1].elapsed_s
    if dt_s <= 0.0:
        dt_s = assume_period_s
    if max_dt_s > 0.0:
        dt_s = min(dt_s, max_dt_s)
    return dt_s


def default_output_path(input_path: str) -> Path:
    if input_path == "-":
        return Path("captures/imu_replay.csv")
    path = Path(input_path)
    return path.with_name(path.stem + "_replay.csv")


def run_replay(records: Sequence[Sample], args: argparse.Namespace) -> List[dict]:
    comp = AttitudeState()
    mahony = AttitudeState()
    bias = BiasState(args.bias_x, args.bias_y, args.bias_z)
    sample_lpf = LowPassState()
    rows: List[dict] = []

    for i, sample in enumerate(records):
        dt_s = sample_dt(records, i, args.assume_period, args.max_dt)
        raw_gx = sample.gx_dps
        raw_gy = sample.gy_dps
        raw_gz = sample.gz_dps
        gx = raw_gx - bias.x_dps
        gy = raw_gy - bias.y_dps
        gz = raw_gz - bias.z_dps
        filtered_sample, gx, gy, gz = apply_lowpass(
            sample_lpf,
            sample,
            gx,
            gy,
            gz,
            dt_s,
            args.accel_lpf,
            args.gyro_lpf,
        )

        update_stationary(
            bias,
            filtered_sample,
            gx,
            gy,
            gz,
            args.stationary_gyro,
            args.stationary_accel,
            args.stationary_hold,
        )
        if args.bias_auto:
            old_bias_x = bias.x_dps
            old_bias_y = bias.y_dps
            old_bias_z = bias.z_dps
            update_bias(bias, raw_gx, raw_gy, raw_gz, args.bias_learn)
            gx -= bias.x_dps - old_bias_x
            gy -= bias.y_dps - old_bias_y
            gz -= bias.z_dps - old_bias_z

        update_complementary(comp, filtered_sample, gx, gy, gz, dt_s, args.alpha, args.accel_window)
        update_mahony(mahony, filtered_sample, gx, gy, gz, dt_s, args.mahony_kp, args.mahony_ki, args.accel_window)

        rows.append(
            {
                "elapsed_s": sample.elapsed_s,
                "dt_s": dt_s,
                "stationary": 1 if bias.stationary else 0,
                "bias_x_dps": bias.x_dps,
                "bias_y_dps": bias.y_dps,
                "bias_z_dps": bias.z_dps,
                "filtered_ax_g": filtered_sample.ax_g,
                "filtered_ay_g": filtered_sample.ay_g,
                "filtered_az_g": filtered_sample.az_g,
                "filtered_gx_dps": gx,
                "filtered_gy_dps": gy,
                "filtered_gz_dps": gz,
                "input_pitch_deg": sample.pitch_deg,
                "input_roll_deg": sample.roll_deg,
                "input_yaw_deg": sample.yaw_deg,
                "comp_pitch_deg": comp.pitch_deg,
                "comp_roll_deg": comp.roll_deg,
                "comp_yaw_deg": comp.yaw_deg,
                "mahony_pitch_deg": mahony.pitch_deg,
                "mahony_roll_deg": mahony.roll_deg,
                "mahony_yaw_deg": mahony.yaw_deg,
                "mahony_qw": mahony.qw,
                "mahony_qx": mahony.qx,
                "mahony_qy": mahony.qy,
                "mahony_qz": mahony.qz,
            }
        )
    return rows


def drift(rows: Sequence[dict], key: str) -> float:
    if len(rows) < 2:
        return 0.0
    return float(rows[-1][key]) - float(rows[0][key])


def print_summary(records: Sequence[Sample], rows: Sequence[dict]) -> None:
    duration = records[-1].elapsed_s - records[0].elapsed_s if len(records) > 1 else 0.0
    stationary = sum(int(row["stationary"]) for row in rows)
    ratio = (stationary / len(rows)) if rows else 0.0
    print(f"Samples: {len(records)}")
    print(f"Duration: {duration:.3f} s")
    print(f"Stationary samples: {stationary} ({ratio * 100.0:.1f}%)")
    if rows:
        last = rows[-1]
        print(
            "Final bias dps: "
            f"{last['bias_x_dps']:+.5f}, {last['bias_y_dps']:+.5f}, {last['bias_z_dps']:+.5f}"
        )
        print(
            "Yaw drift deg: "
            f"input={drift(rows, 'input_yaw_deg'):+.3f}, "
            f"comp={drift(rows, 'comp_yaw_deg'):+.3f}, "
            f"mahony={drift(rows, 'mahony_yaw_deg'):+.3f}"
        )


def write_rows(rows: Sequence[dict], path: Path) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    key: f"{value:.9f}" if isinstance(value, float) else value
                    for key, value in row.items()
                }
            )


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Replay ICM45686 CSV/raw logs through complementary and Mahony filters."
    )
    parser.add_argument("--input", required=True, help="gyro_capture CSV/raw log, or '-' for stdin.")
    parser.add_argument("--output", help="Replay CSV output path.")
    parser.add_argument("--assume-period", type=float, default=0.02, help="Fallback sample period.")
    parser.add_argument("--max-dt", type=float, default=0.25, help="Clamp dt to this value; 0 disables.")
    parser.add_argument("--alpha", type=float, default=0.98, help="Complementary filter alpha.")
    parser.add_argument("--accel-lpf", type=float, default=0.0, help="Accel low-pass cutoff Hz; 0 disables.")
    parser.add_argument("--gyro-lpf", type=float, default=0.0, help="Gyro low-pass cutoff Hz; 0 disables.")
    parser.add_argument("--accel-window", type=float, default=0.0, help="Accel trust window in g; 0 disables.")
    parser.add_argument("--mahony-kp", type=float, default=2.0, help="Mahony proportional gain.")
    parser.add_argument("--mahony-ki", type=float, default=0.0, help="Mahony integral gain.")
    parser.add_argument("--bias-x", type=float, default=0.0, help="Initial X gyro bias dps.")
    parser.add_argument("--bias-y", type=float, default=0.0, help="Initial Y gyro bias dps.")
    parser.add_argument("--bias-z", type=float, default=0.0, help="Initial Z gyro bias dps.")
    parser.add_argument("--bias-auto", action="store_true", help="Enable stationary gyro bias learning.")
    parser.add_argument("--bias-learn", type=float, default=0.01, help="Bias learning rate when stationary.")
    parser.add_argument("--stationary-gyro", type=float, default=1.5, help="Stationary gyro threshold dps.")
    parser.add_argument("--stationary-accel", type=float, default=0.08, help="Stationary accel error threshold g.")
    parser.add_argument("--stationary-hold", type=int, default=5, help="Samples required before stationary.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    records = read_input(args.input, args.assume_period)
    if not records:
        print("No ICM45686 samples were parsed.", file=sys.stderr)
        return 1

    output = Path(args.output) if args.output else default_output_path(args.input)
    rows = run_replay(records, args)
    write_rows(rows, output)
    print_summary(records, rows)
    print(f"Replay CSV: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
