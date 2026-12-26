#!/usr/bin/env python3
"""WashDay: educational CLI for planning laundry loads from a synthetic wardrobe.

Reads a synthetic garment list (colour group, maximum wash temperature, weight,
hand-wash flag) and a synthetic list of wash programs (temperature, cost, water),
then plans machine loads, water use and cost. Standard library only.

Author: Dina Torabi (https://github.com/Dinameat)
Copyright (c) 2026 Dina Torabi. Licensed under GPL-3.0-or-later (see LICENSE).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, NoReturn

EXIT_OK = 0
EXIT_USAGE = 1
EXIT_DATA_ERROR = 2

GARMENT_COLUMNS = (
    "item_id",
    "item_name",
    "color_group",
    "max_temp_c",
    "weight_g",
    "hand_wash",
)
PROGRAM_COLUMNS = ("temp_c", "program_name", "cost_eur", "water_l")

# Lightest to darkest: dark dyes can bleed onto pale clothes, so wash in this order.
COLOR_ORDER = ("white", "light", "colour", "dark")
ALLOWED_TEMPS = (30, 40, 60)
DEFAULT_CAPACITY_G = 6000.0
G_PER_KG = 1000.0


class WashDataError(Exception):
    """Raised when input CSVs or option values break the documented rules (exit code 2)."""


class WashArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that uses the documented usage exit code (1, not argparse's 2)."""

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        self.exit(EXIT_USAGE, f"{self.prog}: error: {message}\n")


@dataclass(frozen=True)
class Garment:
    item_id: str
    item_name: str
    color_group: str
    max_temp_c: int
    weight_g: float
    hand_wash: bool


@dataclass(frozen=True)
class WashProgram:
    temp_c: int
    program_name: str
    cost_eur: float
    water_l: float


@dataclass(frozen=True)
class Load:
    load_number: int
    color_group: str
    temp_c: int
    program: WashProgram
    items: tuple[Garment, ...]
    weight_g: float


# --------------------------------------------------------------------------- #
# Parsing helpers
# --------------------------------------------------------------------------- #
def _parse_finite_float(raw: str, field: str, context: str) -> float:
    value = raw.strip()
    if not value or "_" in value:
        raise WashDataError(f"{context}: invalid {field} {raw!r}")
    try:
        number = float(value)
    except ValueError as exc:
        raise WashDataError(f"{context}: invalid {field} {raw!r}") from exc
    if not math.isfinite(number):
        raise WashDataError(f"{context}: invalid {field} {raw!r}")
    return number


def _parse_positive_float(raw: str, field: str, context: str) -> float:
    number = _parse_finite_float(raw, field, context)
    if number <= 0:
        raise WashDataError(f"{context}: {field} must be positive, got {raw.strip()!r}")
    return number


def _parse_non_negative_float(raw: str, field: str, context: str) -> float:
    number = _parse_finite_float(raw, field, context)
    if number < 0:
        raise WashDataError(f"{context}: negative {field} {raw.strip()!r}")
    return number


def _parse_choice_int(raw: str, field: str, context: str, allowed: tuple[int, ...]) -> int:
    text = raw.strip()
    if not text or "_" in text:
        raise WashDataError(
            f"{context}: {field} must be one of {', '.join(str(a) for a in allowed)}, got {raw!r}"
        )
    try:
        number = int(text)
    except ValueError as exc:
        raise WashDataError(
            f"{context}: {field} must be one of {', '.join(str(a) for a in allowed)}, got {raw!r}"
        ) from exc
    if number not in allowed:
        raise WashDataError(
            f"{context}: {field} must be one of {', '.join(str(a) for a in allowed)}, got {raw!r}"
        )
    return number


def capacity_arg(text: str) -> str:
    """argparse type for --capacity: reject non-numeric text as a usage error (exit 1).

    The raw string is kept so validate_capacity_g can check it with Decimal
    before any float conversion rounds it.
    """
    cleaned = text.strip()
    try:
        Decimal(cleaned)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"invalid number: {text!r}") from None
    return cleaned


def validate_capacity_g(capacity: str | float) -> float:
    """Capacity must be a positive whole number of grams.

    Parsed with Decimal from the original text, so a value like
    "6000.0000000000000001" is rejected instead of being rounded to 6000.0
    by a float conversion first.
    """
    text = capacity if isinstance(capacity, str) else str(capacity)
    try:
        exact = Decimal(text.strip())
    except InvalidOperation:
        raise WashDataError(
            f"Invalid --capacity value: {capacity!r} (must be a positive whole number of grams)"
        ) from None
    if not exact.is_finite() or exact <= 0 or exact != exact.to_integral_value():
        raise WashDataError(
            f"Invalid --capacity value: {capacity!r} (must be a positive whole number of grams)"
        )
    value = float(exact)
    if not math.isfinite(value):
        # e.g. "1e400" is a whole decimal number but too large to use as a capacity.
        raise WashDataError(
            f"Invalid --capacity value: {capacity!r} (must be a positive whole number of grams)"
        )
    return value


def validate_color_group(group: str) -> str:
    """Accept the four groups in any letter case, e.g. WHITE, Light or dark."""
    cleaned = group.strip().lower()
    if cleaned not in COLOR_ORDER:
        raise WashDataError(
            f"Unknown colour group: {group!r} (choose from {', '.join(COLOR_ORDER)})"
        )
    return cleaned


def round_money(value: float) -> float:
    """Round EUR to cents, half up (0.125 -> 0.13), ignoring binary float noise.

    round(value, 9) first turns 0.1 * 3 * 0.35 = 0.10499999999999999 into 0.105,
    while keeping genuine fractions such as 0.1249996 intact (-> 0.12).
    """
    return float(Decimal(str(round(value, 9))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


# --------------------------------------------------------------------------- #
# CSV loading and validation
# --------------------------------------------------------------------------- #
def _open_csv(path: Path, label: str):
    if not path.exists():
        raise WashDataError(f"Missing {label} file: {path}")
    try:
        return path.open("r", encoding="utf-8-sig", newline="")
    except OSError as exc:
        raise WashDataError(f"{path}: cannot open file ({exc})") from exc


def _validate_columns(fieldnames: list[str] | None, expected: tuple[str, ...], path: Path) -> None:
    if not fieldnames:
        raise WashDataError(f"{path}: missing CSV header")
    missing = [col for col in expected if col not in fieldnames]
    if missing:
        raise WashDataError(f"{path}: missing required columns: {', '.join(missing)}")


def _check_row_shape(row: dict[Any, Any], expected: tuple[str, ...], context: str) -> None:
    if None in row or any(v is None for v in row.values()):
        raise WashDataError(
            f"{context}: malformed row (expected {len(expected)} columns: {', '.join(expected)})"
        )


def load_programs(path: Path) -> dict[int, WashProgram]:
    programs: dict[int, WashProgram] = {}
    try:
        with _open_csv(path, "wash programs") as handle:
            reader = csv.DictReader(handle)
            _validate_columns(reader.fieldnames, PROGRAM_COLUMNS, path)
            for row_num, row in enumerate(reader, start=2):
                context = f"{path}:{row_num}"
                _check_row_shape(row, PROGRAM_COLUMNS, context)
                temp_c = _parse_choice_int(row["temp_c"], "temp_c", context, ALLOWED_TEMPS)
                if temp_c in programs:
                    raise WashDataError(f"{context}: duplicate temp_c {temp_c}")
                program_name = row["program_name"].strip()
                if not program_name:
                    raise WashDataError(f"{context}: empty program_name for {temp_c} C")
                cost_eur = _parse_non_negative_float(row["cost_eur"], "cost_eur", context)
                water_l = _parse_positive_float(row["water_l"], "water_l", context)
                programs[temp_c] = WashProgram(
                    temp_c=temp_c,
                    program_name=program_name,
                    cost_eur=cost_eur,
                    water_l=water_l,
                )
    except UnicodeDecodeError as exc:
        raise WashDataError(f"{path}: not valid UTF-8 ({exc.reason})") from exc
    except csv.Error as exc:
        raise WashDataError(f"{path}: malformed CSV ({exc})") from exc
    except OSError as exc:
        raise WashDataError(f"{path}: cannot read file ({exc})") from exc
    if not programs:
        raise WashDataError(f"{path}: no wash programs found")
    return programs


def load_garments(path: Path) -> list[Garment]:
    garments: list[Garment] = []
    seen_ids: set[str] = set()
    try:
        with _open_csv(path, "garments") as handle:
            reader = csv.DictReader(handle)
            _validate_columns(reader.fieldnames, GARMENT_COLUMNS, path)
            for row_num, row in enumerate(reader, start=2):
                context = f"{path}:{row_num}"
                _check_row_shape(row, GARMENT_COLUMNS, context)
                item_id = row["item_id"].strip()
                if not item_id:
                    raise WashDataError(f"{context}: empty item_id")
                if item_id in seen_ids:
                    raise WashDataError(f"{context}: duplicate item_id {item_id!r}")
                item_name = row["item_name"].strip()
                if not item_name:
                    raise WashDataError(f"{context}: empty item_name for {item_id}")
                color_group = row["color_group"].strip().lower()
                if color_group not in COLOR_ORDER:
                    raise WashDataError(
                        f"{context}: invalid color_group {row['color_group']!r} for {item_id} "
                        f"(must be one of {', '.join(COLOR_ORDER)})"
                    )
                max_temp_c = _parse_choice_int(
                    row["max_temp_c"], "max_temp_c", context, ALLOWED_TEMPS
                )
                weight_g = _parse_positive_float(row["weight_g"], "weight_g", context)
                hand_raw = row["hand_wash"].strip().lower()
                if hand_raw not in ("yes", "no"):
                    raise WashDataError(
                        f"{context}: hand_wash must be 'yes' or 'no', got {row['hand_wash']!r}"
                    )
                seen_ids.add(item_id)
                garments.append(
                    Garment(
                        item_id=item_id,
                        item_name=item_name,
                        color_group=color_group,
                        max_temp_c=max_temp_c,
                        weight_g=weight_g,
                        hand_wash=hand_raw == "yes",
                    )
                )
    except UnicodeDecodeError as exc:
        raise WashDataError(f"{path}: not valid UTF-8 ({exc.reason})") from exc
    except csv.Error as exc:
        raise WashDataError(f"{path}: malformed CSV ({exc})") from exc
    except OSError as exc:
        raise WashDataError(f"{path}: cannot read file ({exc})") from exc
    if not garments:
        raise WashDataError(f"{path}: no garments found")
    return garments


# --------------------------------------------------------------------------- #
# Planning
# --------------------------------------------------------------------------- #
def plan_loads(
    garments: list[Garment], programs: dict[int, WashProgram], capacity_g: float
) -> list[Load]:
    """Pack machine-washable garments into loads, one colour group at a time.

    Within a group, garments are packed in input order into the current load until
    the next garment would exceed the capacity. Each load is washed at the lowest
    max_temp_c among its garments, using the matching program.
    """
    loads: list[Load] = []
    for group in COLOR_ORDER:
        current: list[Garment] = []
        current_weight = 0.0
        for garment in garments:
            if garment.color_group != group or garment.hand_wash:
                continue
            if garment.weight_g > capacity_g:
                raise WashDataError(
                    f"{garment.item_id} ({garment.item_name}) weighs "
                    f"{garment.weight_g:g} g, more than the load capacity of {capacity_g:g} g"
                )
            if current and current_weight + garment.weight_g > capacity_g + 1e-9:
                loads.append(_make_load(len(loads) + 1, group, current, programs))
                current = []
                current_weight = 0.0
            current.append(garment)
            current_weight += garment.weight_g
        if current:
            loads.append(_make_load(len(loads) + 1, group, current, programs))
    return loads


def _make_load(
    load_number: int,
    group: str,
    items: list[Garment],
    programs: dict[int, WashProgram],
) -> Load:
    temp_c = min(item.max_temp_c for item in items)
    if temp_c not in programs:
        raise WashDataError(
            f"No wash program for {temp_c} C (needed by load #{load_number}, {group} group)"
        )
    return Load(
        load_number=load_number,
        color_group=group,
        temp_c=temp_c,
        program=programs[temp_c],
        items=tuple(items),
        weight_g=math.fsum(item.weight_g for item in items),
    )


# --------------------------------------------------------------------------- #
# Report builders (JSON-ready, rounded once at the end)
# --------------------------------------------------------------------------- #
def _load_row(load: Load, capacity_g: float) -> dict[str, Any]:
    return {
        "load": load.load_number,
        "color_group": load.color_group,
        "temp_c": load.temp_c,
        "program": load.program.program_name,
        "items": len(load.items),
        "weight_g": round(load.weight_g, 1),
        "fill_pct": round(load.weight_g / capacity_g * 100.0, 2),
        "water_l": round(load.program.water_l, 1),
        "cost_eur": round_money(load.program.cost_eur),
    }


def _program_rows(loads: list[Load], programs: dict[int, WashProgram]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for temp_c in sorted(programs):
        program = programs[temp_c]
        used = [load for load in loads if load.temp_c == temp_c]
        rows.append(
            {
                "temp_c": temp_c,
                "program_name": program.program_name,
                "loads": len(used),
                "water_l": round(len(used) * program.water_l, 1),
                "cost_eur": round_money(len(used) * program.cost_eur),
            }
        )
    return rows


def _group_rows(loads: list[Load]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for group in COLOR_ORDER:
        group_loads = [load for load in loads if load.color_group == group]
        if not group_loads:
            continue
        rows.append(
            {
                "color_group": group,
                "loads": len(group_loads),
                "weight_g": round(math.fsum(load.weight_g for load in group_loads), 1),
                "water_l": round(math.fsum(load.program.water_l for load in group_loads), 1),
                "cost_eur": round_money(math.fsum(load.program.cost_eur for load in group_loads)),
            }
        )
    return rows


def build_summary(
    garments: list[Garment], programs: dict[int, WashProgram], capacity_g: float
) -> dict[str, Any]:
    loads = plan_loads(garments, programs, capacity_g)
    machine = [g for g in garments if not g.hand_wash]
    hand = [g for g in garments if g.hand_wash]
    machine_weight = math.fsum(g.weight_g for g in machine)
    hand_weight = math.fsum(g.weight_g for g in hand)
    total_weight = machine_weight + hand_weight
    total_water = math.fsum(load.program.water_l for load in loads)
    total_cost = math.fsum(load.program.cost_eur for load in loads)

    fullest: dict[str, Any] | None = None
    if loads:
        best = loads[0]
        for load in loads[1:]:
            if load.weight_g > best.weight_g + 1e-9:
                best = load
        fullest = {
            "load": best.load_number,
            "color_group": best.color_group,
            "temp_c": best.temp_c,
            "program": best.program.program_name,
            "weight_g": round(best.weight_g, 1),
            "fill_pct": round(best.weight_g / capacity_g * 100.0, 2),
        }

    return {
        "garments": len(garments),
        "machine_items": len(machine),
        "hand_wash_items": len(hand),
        "capacity_g": round(capacity_g, 1),
        "machine_weight_kg": round(machine_weight / G_PER_KG, 2),
        "hand_wash_weight_g": round(hand_weight, 1),
        "total_weight_kg": round(total_weight / G_PER_KG, 2),
        "loads": len(loads),
        "total_water_l": round(total_water, 1),
        "total_cost_eur": round_money(total_cost),
        "water_per_kg_l": round(total_water / (machine_weight / G_PER_KG), 2)
        if machine_weight > 0
        else None,
        "fullest_load": fullest,
        "wash_order": _group_rows(loads),
        "programs": _program_rows(loads, programs),
    }


def build_loads(
    garments: list[Garment], programs: dict[int, WashProgram], capacity_g: float
) -> list[dict[str, Any]]:
    loads = plan_loads(garments, programs, capacity_g)
    return [_load_row(load, capacity_g) for load in loads]


def build_programs(
    garments: list[Garment], programs: dict[int, WashProgram], capacity_g: float
) -> list[dict[str, Any]]:
    loads = plan_loads(garments, programs, capacity_g)
    return _program_rows(loads, programs)


def build_group_report(
    garments: list[Garment], programs: dict[int, WashProgram], capacity_g: float, group: str
) -> dict[str, Any]:
    group = validate_color_group(group)
    loads = plan_loads(garments, programs, capacity_g)
    group_garments = [g for g in garments if g.color_group == group]
    if not group_garments:
        raise WashDataError(
            f"No garments in colour group {group!r} "
            f"(available: {', '.join(_groups_present(garments))})"
        )
    group_loads = [load for load in loads if load.color_group == group]
    machine = [g for g in group_garments if not g.hand_wash]
    hand = [g for g in group_garments if g.hand_wash]
    return {
        "color_group": group,
        "garments": len(group_garments),
        "machine_items": len(machine),
        "hand_wash_items": len(hand),
        "machine_weight_g": round(math.fsum(g.weight_g for g in machine), 1),
        "hand_wash_weight_g": round(math.fsum(g.weight_g for g in hand), 1),
        "loads": len(group_loads),
        "water_l": round(math.fsum(load.program.water_l for load in group_loads), 1),
        "cost_eur": round_money(math.fsum(load.program.cost_eur for load in group_loads)),
        "load_details": [_load_row(load, capacity_g) for load in group_loads],
        "hand_wash": [
            {
                "item_id": g.item_id,
                "item_name": g.item_name,
                "weight_g": round(g.weight_g, 1),
            }
            for g in hand
        ],
    }


def _groups_present(garments: list[Garment]) -> list[str]:
    return [group for group in COLOR_ORDER if any(g.color_group == group for g in garments)]


# --------------------------------------------------------------------------- #
# Text rendering
# --------------------------------------------------------------------------- #
def _num(value: float) -> str:
    """Format a measurement without a pointless trailing .0 (5690.0 -> 5690, 12.5 -> 12.5)."""
    return f"{value:.4f}".rstrip("0").rstrip(".")


def _load_line(row: dict[str, Any]) -> str:
    return (
        f"#{row['load']} {row['color_group']} — {row['temp_c']} C {row['program']}: "
        f"{row['items']} items, {_num(row['weight_g'])} g ({row['fill_pct']:.1f}% full), "
        f"{row['water_l']:.1f} L, {row['cost_eur']:.2f} EUR"
    )


def _program_line(row: dict[str, Any]) -> str:
    return (
        f"{row['temp_c']} C ({row['program_name']}): loads={row['loads']}, "
        f"water={row['water_l']:.1f} L, cost={row['cost_eur']:.2f} EUR"
    )


def render_text(command: str, payload: Any) -> str:
    if command == "summary":
        fullest = payload["fullest_load"]
        if fullest is None:
            fullest_line = "Fullest load: none"
        else:
            fullest_line = (
                f"Fullest load: #{fullest['load']} {fullest['color_group']} — "
                f"{_num(fullest['weight_g'])} g ({fullest['fill_pct']:.1f}% full, "
                f"{fullest['program']})"
            )
        order = " → ".join(row["color_group"] for row in payload["wash_order"]) or "none"
        lines = [
            f"Garments: {payload['garments']} ({payload['machine_items']} machine, "
            f"{payload['hand_wash_items']} hand wash) | Total weight: "
            f"{payload['total_weight_kg']:.2f} kg",
            f"Loads: {payload['loads']} | Water: {payload['total_water_l']:.1f} L "
            f"| Estimated cost: {payload['total_cost_eur']:.2f} EUR",
            fullest_line,
            f"Wash order: {order}",
        ]
        return "\n".join(lines)

    if command == "loads":
        if not payload:
            return "No machine loads (every garment is hand wash)."
        return "\n".join(_load_line(row) for row in payload)

    if command == "programs":
        if not payload:
            return "No wash programs."
        return "\n".join(_program_line(row) for row in payload)

    if command == "group":
        lines = [
            f"{payload['color_group']} — {payload['garments']} items "
            f"({payload['machine_items']} machine, {payload['hand_wash_items']} hand wash) "
            f"| machine weight {_num(payload['machine_weight_g'])} g | loads {payload['loads']} "
            f"| water {payload['water_l']:.1f} L | cost {payload['cost_eur']:.2f} EUR",
            "Loads:",
        ]
        if payload["load_details"]:
            for row in payload["load_details"]:
                lines.append("  " + _load_line(row))
        else:
            lines.append("  none")
        if payload["hand_wash"]:
            lines.append("Hand wash:")
            for item in payload["hand_wash"]:
                lines.append(
                    f"  {item['item_id']}  {item['item_name']} — {_num(item['weight_g'])} g"
                )
        return "\n".join(lines)

    raise ValueError(f"Unknown command: {command}")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _add_common_options(
    parser: argparse.ArgumentParser, default_dir: Path, *, top_level: bool
) -> None:
    """Add --garments/--programs/--capacity/--json so they work before or after the subcommand."""
    hidden_default = argparse.SUPPRESS
    parser.add_argument(
        "--garments",
        type=Path,
        default=default_dir / "data" / "garments.csv" if top_level else hidden_default,
        help="Path to garments.csv",
    )
    parser.add_argument(
        "--programs",
        type=Path,
        default=default_dir / "data" / "wash_programs.csv" if top_level else hidden_default,
        help="Path to wash_programs.csv",
    )
    parser.add_argument(
        "--capacity",
        type=capacity_arg,
        default=str(int(DEFAULT_CAPACITY_G)) if top_level else hidden_default,
        help="Load capacity in grams (default: 6000)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        default=False if top_level else hidden_default,
        help="Output machine-readable JSON",
    )


def build_parser(default_dir: Path) -> argparse.ArgumentParser:
    parser = WashArgumentParser(
        prog="wash_day.py",
        description="Plan laundry loads, water and cost from a synthetic wardrobe.",
    )
    _add_common_options(parser, default_dir, top_level=True)

    common = argparse.ArgumentParser(add_help=False)
    _add_common_options(common, default_dir, top_level=False)

    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser(
        "summary", parents=[common], help="Totals, loads, water, cost, fullest load"
    )
    subparsers.add_parser("loads", parents=[common], help="Every machine load, in wash order")
    group_parser = subparsers.add_parser(
        "group", parents=[common], help="One colour group: loads, water, cost, hand wash"
    )
    group_parser.add_argument("group", help="Colour group: white, light, colour or dark")
    subparsers.add_parser(
        "programs", parents=[common], help="How often each wash program is used"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    script_dir = Path(__file__).resolve().parent
    parser = build_parser(script_dir)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # --help (0) or usage error (1, set by WashArgumentParser)
        return exc.code if isinstance(exc.code, int) else EXIT_USAGE

    try:
        capacity_g = validate_capacity_g(args.capacity)
        programs = load_programs(args.programs)
        garments = load_garments(args.garments)

        if args.command == "summary":
            payload: Any = build_summary(garments, programs, capacity_g)
        elif args.command == "loads":
            payload = build_loads(garments, programs, capacity_g)
        elif args.command == "group":
            payload = build_group_report(garments, programs, capacity_g, args.group)
        elif args.command == "programs":
            payload = build_programs(garments, programs, capacity_g)
        else:
            return EXIT_USAGE
    except WashDataError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_DATA_ERROR

    if args.as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(render_text(args.command, payload))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
