# Author: Dina Torabi (https://github.com/Dinameat)
# Copyright (c) 2026 Dina Torabi. Licensed under GPL-3.0-or-later (see LICENSE).
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import wash_day as wd

PROGRAM_HEADER = "temp_c,program_name,cost_eur,water_l"
GARMENT_HEADER = "item_id,item_name,color_group,max_temp_c,weight_g,hand_wash"


def _write(path: Path, header: str, rows: list[str], *, encoding: str = "utf-8") -> None:
    path.write_text("\n".join([header, *rows]) + "\n", encoding=encoding)


def _run(argv: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = wd.main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


class WashDayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.programs_path = self.dir / "wash_programs.csv"
        self.garments_path = self.dir / "garments.csv"
        self._default_programs()
        self._default_garments()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _default_programs(self) -> None:
        _write(
            self.programs_path,
            PROGRAM_HEADER,
            [
                "30,delicate 30,0.35,45",
                "40,everyday 40,0.50,55",
                "60,heavy 60,0.80,70",
            ],
        )

    def _default_garments(self) -> None:
        _write(
            self.garments_path,
            GARMENT_HEADER,
            [
                "g1,white cotton robe,white,60,1000,no",
                "g2,white linen shirt,white,40,500,no",
                "g3,light blue top,light,30,400,no",
                "g4,black lace bra,dark,30,800,yes",
            ],
        )

    def _args(self, *extra: str) -> list[str]:
        return [
            "--garments",
            str(self.garments_path),
            "--programs",
            str(self.programs_path),
            *extra,
        ]

    def _assert_data_error(self, argv_extra: tuple[str, ...], needle: str) -> None:
        code, out, err = _run(self._args(*argv_extra))
        self.assertEqual(code, 2, f"expected data error, got stdout={out!r} stderr={err!r}")
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("Error: "), err)
        self.assertIn(needle, err)

    # --- shipped synthetic dataset ---------------------------------------
    def test_shipped_dataset_summary(self) -> None:
        code, out, err = _run(["summary", "--json"])
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["garments"], 49)
        self.assertEqual(payload["machine_items"], 46)
        self.assertEqual(payload["hand_wash_items"], 3)
        self.assertEqual(payload["total_weight_kg"], 18.72)
        self.assertEqual(payload["machine_weight_kg"], 18.43)
        self.assertEqual(payload["hand_wash_weight_g"], 290.0)
        self.assertEqual(payload["loads"], 5)
        self.assertEqual(payload["total_water_l"], 255.0)
        self.assertEqual(payload["total_cost_eur"], 2.2)
        self.assertEqual(payload["water_per_kg_l"], 13.84)
        self.assertEqual(payload["fullest_load"]["load"], 2)
        self.assertEqual(payload["fullest_load"]["color_group"], "light")
        self.assertEqual(payload["fullest_load"]["weight_g"], 5690.0)
        self.assertEqual(payload["fullest_load"]["fill_pct"], 94.83)
        self.assertEqual(payload["fullest_load"]["program"], "delicate 30")
        self.assertEqual(
            [row["color_group"] for row in payload["wash_order"]],
            ["white", "light", "colour", "dark"],
        )
        self.assertEqual(
            [(row["temp_c"], row["loads"], row["water_l"], row["cost_eur"]) for row in payload["programs"]],
            [(30, 2, 90.0, 0.7), (40, 3, 165.0, 1.5), (60, 0, 0.0, 0.0)],
        )

    def test_shipped_dataset_text(self) -> None:
        code, out, err = _run(["summary"])
        self.assertEqual(code, 0, err)
        self.assertIn(
            "Garments: 49 (46 machine, 3 hand wash) | Total weight: 18.72 kg", out
        )
        self.assertIn("Loads: 5 | Water: 255.0 L | Estimated cost: 2.20 EUR", out)
        self.assertIn(
            "Fullest load: #2 light — 5690 g (94.8% full, delicate 30)", out
        )
        self.assertIn("Wash order: white → light → colour → dark", out)

    def test_shipped_dataset_loads(self) -> None:
        code, out, err = _run(["loads", "--json"])
        self.assertEqual(code, 0, err)
        loads = json.loads(out)
        self.assertEqual(
            [(r["load"], r["color_group"], r["temp_c"], r["items"], r["weight_g"]) for r in loads],
            [
                (1, "white", 40, 7, 1970.0),
                (2, "light", 30, 12, 5690.0),
                (3, "colour", 30, 9, 2920.0),
                (4, "dark", 40, 11, 5660.0),
                (5, "dark", 40, 7, 2190.0),
            ],
        )
        code_t, out_t, _ = _run(["loads"])
        self.assertEqual(code_t, 0)
        self.assertIn("#1 white — 40 C everyday 40: 7 items, 1970 g (32.8% full), 55.0 L, 0.50 EUR", out_t)

    def test_shipped_dataset_group(self) -> None:
        code, out, err = _run(["group", "colour", "--json"])
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["garments"], 10)
        self.assertEqual(payload["machine_items"], 9)
        self.assertEqual(payload["hand_wash_items"], 1)
        self.assertEqual(payload["hand_wash"][0]["item_id"], "ITM_49")
        self.assertEqual(payload["loads"], 1)
        self.assertEqual(payload["load_details"][0]["load"], 3)

        code_t, out_t, _ = _run(["group", "dark"])
        self.assertEqual(code_t, 0)
        self.assertIn("dark — 19 items (18 machine, 1 hand wash)", out_t)
        self.assertIn("ITM_47  black lace bra — 80 g", out_t)

    def test_shipped_dataset_programs_text(self) -> None:
        code, out, _ = _run(["programs"])
        self.assertEqual(code, 0)
        self.assertIn("30 C (delicate 30): loads=2, water=90.0 L, cost=0.70 EUR", out)
        self.assertIn("60 C (heavy 60): loads=0, water=0.0 L, cost=0.00 EUR", out)

    # --- planning rules -------------------------------------------------
    def test_minimum_temperature_and_totals(self) -> None:
        code, out, err = _run(self._args("summary", "--json"))
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["loads"], 2)
        self.assertEqual(payload["total_water_l"], 100.0)
        self.assertEqual(payload["total_cost_eur"], 0.85)
        self.assertEqual(payload["total_weight_kg"], 2.7)
        self.assertEqual(payload["machine_weight_kg"], 1.9)
        self.assertEqual(payload["water_per_kg_l"], 52.63)
        self.assertEqual(payload["fullest_load"]["weight_g"], 1500.0)
        self.assertEqual(payload["fullest_load"]["fill_pct"], 25.0)

        code_l, out_l, _ = _run(self._args("loads", "--json"))
        loads = json.loads(out_l)
        self.assertEqual(code_l, 0)
        # g1 (60 C) and g2 (40 C) share a load -> washed at the lower 40 C.
        self.assertEqual(loads[0]["temp_c"], 40)
        self.assertEqual(loads[0]["program"], "everyday 40")
        self.assertEqual(loads[1]["temp_c"], 30)
        self.assertEqual(loads[1]["color_group"], "light")

    def test_capacity_splits_loads(self) -> None:
        # Capacity 1200 g: g1 (1000 g) alone, then g2 (500 g) alone.
        code, out, err = _run(self._args("--capacity", "1200", "loads", "--json"))
        self.assertEqual(code, 0, err)
        loads = json.loads(out)
        self.assertEqual([r["weight_g"] for r in loads], [1000.0, 500.0, 400.0])
        self.assertEqual(loads[0]["fill_pct"], 83.33)
        # Capacity flag also works after the subcommand.
        code_b, out_b, _ = _run(self._args("loads", "--capacity", "1200", "--json"))
        self.assertEqual(code_b, 0)
        self.assertEqual(len(json.loads(out_b)), 3)

    def test_exact_capacity_fit_does_not_split(self) -> None:
        _write(self.garments_path, GARMENT_HEADER, ["g1,a,white,40,3000,no", "g2,b,white,40,3000,no"])
        code, out, _ = _run(self._args("loads", "--json"))
        self.assertEqual(code, 0)
        loads = json.loads(out)
        self.assertEqual(len(loads), 1)
        self.assertEqual(loads[0]["fill_pct"], 100.0)

    def test_float_noise_does_not_split_a_full_load(self) -> None:
        # Decimal weights that add up to exactly the whole-gram capacity must not split
        # because of binary floating-point noise (e.g. 0.1 + 0.2 = 0.30000000000000004).
        programs = {40: wd.WashProgram(40, "everyday 40", 0.5, 55.0)}
        garments = [
            wd.Garment("g1", "a", "white", 40, 0.1, False),
            wd.Garment("g2", "b", "white", 40, 0.2, False),
        ]
        self.assertEqual(len(wd.plan_loads(garments, programs, 0.3)), 1)
        _write(self.garments_path, GARMENT_HEADER, ["g1,a,white,40,100.1,no", "g2,b,white,40,199.9,no"])
        code, out, _ = _run(self._args("--capacity", "300", "loads", "--json"))
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(out)), 1)

    def test_hand_wash_only_gives_no_loads(self) -> None:
        _write(self.garments_path, GARMENT_HEADER, ["g4,black lace bra,dark,30,800,yes"])
        code, out, err = _run(self._args("summary", "--json"))
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["loads"], 0)
        self.assertEqual(payload["total_water_l"], 0.0)
        self.assertEqual(payload["total_cost_eur"], 0.0)
        self.assertIsNone(payload["fullest_load"])
        self.assertIsNone(payload["water_per_kg_l"])
        code_t, out_t, _ = _run(self._args("loads"))
        self.assertEqual(code_t, 0)
        self.assertEqual(out_t.strip(), "No machine loads (every garment is hand wash).")

    def test_group_with_only_hand_wash(self) -> None:
        _write(self.garments_path, GARMENT_HEADER, ["g4,black lace bra,dark,30,800,yes"])
        code, out, err = _run(self._args("group", "dark", "--json"))
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["loads"], 0)
        self.assertEqual(payload["hand_wash_items"], 1)
        self.assertEqual(payload["hand_wash"][0]["item_id"], "g4")

    def test_hand_wash_flag_is_case_insensitive(self) -> None:
        _write(self.garments_path, GARMENT_HEADER, ["g1,a,white,40,1000,YES", "g2,b,white,40,1000,No"])
        code, out, err = _run(self._args("summary", "--json"))
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["hand_wash_items"], 1)
        self.assertEqual(payload["machine_items"], 1)

    def test_group_name_is_case_insensitive(self) -> None:
        for spelling in ("WHITE", " Light ", "DaRk"):
            with self.subTest(group=spelling):
                code, out, err = _run(self._args("group", spelling))
                self.assertEqual(code, 0, err)
                self.assertIn(spelling.strip().lower() + " —", out)

    def test_colour_group_in_csv_is_case_insensitive(self) -> None:
        _write(self.garments_path, GARMENT_HEADER, ["g1,a,White,40,1000,no"])
        code, out, err = _run(self._args("summary", "--json"))
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["fullest_load"]["color_group"], "white")

    def test_capacity_edge_numbers(self) -> None:
        # Whole numbers written with a decimal part are accepted; fractional grams are not.
        self.assertEqual(wd.validate_capacity_g("6000"), 6000.0)
        self.assertEqual(wd.validate_capacity_g("6000.0"), 6000.0)
        self.assertEqual(wd.validate_capacity_g("1e15"), 1e15)
        for bad in ("6000.5", "0.1", "1e-9", "-6000", "0", "nan", "inf", "1e400"):
            with self.subTest(capacity=bad):
                with self.assertRaises(wd.WashDataError):
                    wd.validate_capacity_g(bad)
        # Checked from the raw text, so digits a float would round away still count.
        with self.assertRaises(wd.WashDataError):
            wd.validate_capacity_g("6000.0000000000000001")
        code, _, err = _run(self._args("summary", "--capacity", "6000.0000000000000001"))
        self.assertEqual(code, 2)
        self.assertIn("Invalid --capacity value", err)
        # Integers beyond 2**53 are whole numbers in decimal and accepted.
        self.assertEqual(wd.validate_capacity_g(str(2**53 + 1)), float(2**53 + 1))

    def test_money_rounds_half_up(self) -> None:
        self.assertEqual(wd.round_money(0.125), 0.13)
        self.assertEqual(wd.round_money(0.1 * 3 * 0.35), 0.11)  # 0.105 EUR -> 0.11, not 0.10
        # A real value just below half a cent must stay down; noise tolerance is 9 digits, not 6.
        self.assertEqual(wd.round_money(0.1249996), 0.12)
        _write(self.programs_path, PROGRAM_HEADER, ["40,odd price,0.35,55"])
        _write(self.garments_path, GARMENT_HEADER, ["g1,a,white,40,1000,no"])
        code, out, err = _run(self._args("summary", "--json"))
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["total_cost_eur"], 0.35)
        self.assertEqual(json.loads(out)["programs"][0]["cost_eur"], 0.35)

    def test_weight_sums_do_not_accumulate_float_noise(self) -> None:
        # Ten items of 0.1 g: naive float sum gives 0.9999999999999999 -> rounds to 1.0 anyway,
        # but 0.7 + 0.1 style weights must give the exact decimal total.
        rows = [f"g{i},item {i},white,40,0.1,no" for i in range(10)]
        _write(self.garments_path, GARMENT_HEADER, rows)
        code, out, err = _run(self._args("summary", "--json"))
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["machine_weight_kg"], 0.0)  # 1 g = 0.001 kg -> 0.00
        self.assertEqual(payload["hand_wash_weight_g"], 0.0)
        self.assertEqual(payload["fullest_load"]["weight_g"], 1.0)

    # --- usage errors (exit code 1) -------------------------------------
    def test_unknown_command_exits_1(self) -> None:
        code, _, err = _run(self._args("nope"))
        self.assertEqual(code, 1)
        self.assertIn("invalid choice", err)

    def test_missing_command_exits_1(self) -> None:
        code, _, _ = _run(self._args())
        self.assertEqual(code, 1)

    def test_non_numeric_capacity_is_usage_error(self) -> None:
        code, _, err = _run(self._args("summary", "--capacity", "abc"))
        self.assertEqual(code, 1)
        self.assertIn("invalid number", err)

    def test_help_exits_0(self) -> None:
        code, out, _ = _run(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("summary", out)

    # --- data errors (exit code 2) --------------------------------------
    def test_invalid_capacity_values(self) -> None:
        for bad in ("0", "-100", "5500.5", "nan", "inf"):
            with self.subTest(capacity=bad):
                self._assert_data_error(("summary", "--capacity", bad), "Invalid --capacity value")

    def test_unknown_or_absent_group(self) -> None:
        self._assert_data_error(("group", "purple"), "Unknown colour group: 'purple'")
        _write(self.garments_path, GARMENT_HEADER, ["g1,a,white,40,1000,no"])
        self._assert_data_error(("group", "dark"), "No garments in colour group 'dark'")

    def test_item_heavier_than_capacity(self) -> None:
        self._assert_data_error(("summary", "--capacity", "500"), "more than the load capacity")

    def test_missing_program_for_needed_temperature(self) -> None:
        _write(self.programs_path, PROGRAM_HEADER, ["30,delicate 30,0.35,45"])
        self._assert_data_error(("summary",), "No wash program for 40 C")

    def test_missing_files(self) -> None:
        self.garments_path.unlink()
        self._assert_data_error(("summary",), "Missing garments file")
        self._default_garments()
        self.programs_path.unlink()
        self._assert_data_error(("summary",), "Missing wash programs file")

    def test_missing_columns(self) -> None:
        _write(self.programs_path, "temp_c,program_name,cost_eur", ["40,everyday 40,0.50"])
        self._assert_data_error(("summary",), "missing required columns: water_l")
        self._default_programs()
        _write(self.garments_path, "item_id,item_name,color_group", ["g1,a,white"])
        self._assert_data_error(("summary",), "missing required columns: max_temp_c, weight_g, hand_wash")

    def test_empty_files(self) -> None:
        self.garments_path.write_text("", encoding="utf-8")
        self._assert_data_error(("summary",), "missing CSV header")
        self._default_garments()
        _write(self.garments_path, GARMENT_HEADER, [])
        self._assert_data_error(("summary",), "no garments found")
        self._default_garments()
        _write(self.programs_path, PROGRAM_HEADER, [])
        self._assert_data_error(("summary",), "no wash programs found")

    def test_duplicates_and_empty_ids(self) -> None:
        _write(self.programs_path, PROGRAM_HEADER, ["40,a,0.5,55", "40,b,0.5,55"])
        self._assert_data_error(("summary",), "duplicate temp_c 40")
        self._default_programs()
        _write(self.garments_path, GARMENT_HEADER, ["g1,a,white,40,100,no", "g1,b,white,40,100,no"])
        self._assert_data_error(("summary",), "duplicate item_id 'g1'")
        _write(self.garments_path, GARMENT_HEADER, [" ,a,white,40,100,no"])
        self._assert_data_error(("summary",), "empty item_id")

    def test_empty_text_fields(self) -> None:
        _write(self.garments_path, GARMENT_HEADER, ["g1, ,white,40,100,no"])
        self._assert_data_error(("summary",), "empty item_name")
        _write(self.programs_path, PROGRAM_HEADER, ["40, ,0.5,55"])
        self._assert_data_error(("summary",), "empty program_name")

    def test_invalid_categories_and_temperatures(self) -> None:
        _write(self.garments_path, GARMENT_HEADER, ["g1,a,purple,40,100,no"])
        self._assert_data_error(("summary",), "invalid color_group 'purple'")
        _write(self.garments_path, GARMENT_HEADER, ["g1,a,white,50,100,no"])
        self._assert_data_error(("summary",), "max_temp_c must be one of 30, 40, 60")
        _write(self.garments_path, GARMENT_HEADER, ["g1,a,white,40,100,maybe"])
        self._assert_data_error(("summary",), "hand_wash must be 'yes' or 'no'")
        self._default_garments()
        _write(self.programs_path, PROGRAM_HEADER, ["90,hot,0.5,55"])
        self._assert_data_error(("summary",), "temp_c must be one of 30, 40, 60")

    def test_invalid_numbers(self) -> None:
        _write(self.garments_path, GARMENT_HEADER, ["g1,a,white,40,0,no"])
        self._assert_data_error(("summary",), "weight_g must be positive")
        _write(self.garments_path, GARMENT_HEADER, ["g1,a,white,40,-5,no"])
        self._assert_data_error(("summary",), "weight_g must be positive")
        _write(self.garments_path, GARMENT_HEADER, ["g1,a,white,40,nan,no"])
        self._assert_data_error(("summary",), "invalid weight_g 'nan'")
        _write(self.garments_path, GARMENT_HEADER, ["g1,a,white,40,abc,no"])
        self._assert_data_error(("summary",), "invalid weight_g 'abc'")
        self._default_garments()
        _write(self.programs_path, PROGRAM_HEADER, ["40,a,-0.1,55"])
        self._assert_data_error(("summary",), "negative cost_eur")
        _write(self.programs_path, PROGRAM_HEADER, ["40,a,0.5,0"])
        self._assert_data_error(("summary",), "water_l must be positive")
        _write(self.programs_path, PROGRAM_HEADER, ["40,a,inf,55"])
        self._assert_data_error(("summary",), "invalid cost_eur 'inf'")

    def test_free_program_costs_zero(self) -> None:
        _write(self.programs_path, PROGRAM_HEADER, ["40,free cycle,0,55"])
        _write(self.garments_path, GARMENT_HEADER, ["g1,a,white,40,1000,no"])
        code, out, err = _run(self._args("summary", "--json"))
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["total_cost_eur"], 0.0)

    def test_malformed_rows(self) -> None:
        _write(self.garments_path, GARMENT_HEADER, ["g1,a,white,40,100"])
        self._assert_data_error(("summary",), "malformed row")
        self._default_garments()
        _write(self.programs_path, PROGRAM_HEADER, ["40,a,0.5,55,extra"])
        self._assert_data_error(("summary",), "malformed row")

    def test_bom_and_extra_columns_are_tolerated(self) -> None:
        _write(self.garments_path, GARMENT_HEADER, ["g1,a,white,40,1000,no"], encoding="utf-8-sig")
        _write(
            self.programs_path,
            PROGRAM_HEADER + ",notes",
            ["40,everyday 40,0.50,55,ignored"],
        )
        code, out, err = _run(self._args("summary"))
        self.assertEqual(code, 0, err)
        self.assertIn("Garments: 1", out)

    def test_invalid_utf8_is_a_data_error(self) -> None:
        self.garments_path.write_bytes(
            b"item_id,item_name,color_group,max_temp_c,weight_g,hand_wash\ng1,\xff\xfe,white,40,100,no\n"
        )
        self._assert_data_error(("summary",), "not valid UTF-8")


if __name__ == "__main__":
    unittest.main()
