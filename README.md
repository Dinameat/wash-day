# WashDay

**Created by Dina Torabi** — GitHub: [@Dinameat](https://github.com/Dinameat)

> **Attribution:** This project was designed and built by Dina Torabi. If you reuse or adapt the code, please keep this credit and link back to [@Dinameat/wash-day](https://github.com/Dinameat/wash-day). Released under the [GNU GPL v3.0 or later](LICENSE): modified versions must stay open source under the same license and keep the author's name.

A small, educational Python CLI project that plans laundry day from a **synthetic** wardrobe: which items go in which machine load, in what order, how much water and money it costs, and what has to be hand-washed.

> **Status:** v0.1.0 working. `wash_day.py` and 36 unit tests are in place and passing. All data is made up for practice, not a real wardrobe, real wash programs or real utility prices. Standard library only, Python 3.9+.

## Why this project
Capsule Mixer chose outfits from a wardrobe; WearLedger looked at what was actually worn; FabricYield estimated fabric before cutting. WashDay looks after the clothes: a wardrobe only lasts if it is washed without ruining it.

It practises rule-based planning (colour grouping, temperature limits, capacity packing), unit conversion (grams to kilograms, litres per kilogram), aggregation, tests and honest documentation.

## What it does
A command-line program reads the two CSVs and prints a short text report (or JSON with `--json`).

```text
$ python3 wash_day.py summary
Garments: 49 (46 machine, 3 hand wash) | Total weight: 18.72 kg
Loads: 5 | Water: 255.0 L | Estimated cost: 2.20 EUR
Fullest load: #2 light — 5690 g (94.8% full, delicate 30)
Wash order: white → light → colour → dark
```

```text
$ python3 wash_day.py loads
#1 white — 40 C everyday 40: 7 items, 1970 g (32.8% full), 55.0 L, 0.50 EUR
#2 light — 30 C delicate 30: 12 items, 5690 g (94.8% full), 45.0 L, 0.35 EUR
#3 colour — 30 C delicate 30: 9 items, 2920 g (48.7% full), 45.0 L, 0.35 EUR
#4 dark — 40 C everyday 40: 11 items, 5660 g (94.3% full), 55.0 L, 0.50 EUR
#5 dark — 40 C everyday 40: 7 items, 2190 g (36.5% full), 55.0 L, 0.50 EUR
```

```text
$ python3 wash_day.py programs
30 C (delicate 30): loads=2, water=90.0 L, cost=0.70 EUR
40 C (everyday 40): loads=3, water=165.0 L, cost=1.50 EUR
60 C (heavy 60): loads=0, water=0.0 L, cost=0.00 EUR
```

```text
$ python3 wash_day.py group colour
colour — 10 items (9 machine, 1 hand wash) | machine weight 2920 g | loads 1 | water 45.0 L | cost 0.35 EUR
Loads:
  #3 colour — 30 C delicate 30: 9 items, 2920 g (48.7% full), 45.0 L, 0.35 EUR
Hand wash:
  ITM_49  red silk camisole — 90 g
```

Commands:
- `summary` — totals, loads, water, cost, the fullest load and the wash order.
- `loads` — every machine load, in wash order.
- `programs` — how many loads each wash program runs, with its water and cost.
- `group GROUP` — one colour group (`white`, `light`, `colour` or `dark`; letter case is ignored): loads, water, cost and hand-wash items.

Flags: `--garments PATH`, `--programs PATH` (defaults: `data/garments.csv` and `data/wash_programs.csv` next to the script), `--capacity 6000` (load capacity in grams, default 6000, must be a positive whole number), `--json` (machine-readable output for any command). Flags work before or after the command name.

Exit codes: `0` success, `1` CLI usage error (unknown command, bad flag, non-numeric `--capacity`), `2` data/CSV error (message on stderr, starting with `Error:`).

## How the plan is calculated
- **Colour groups:** a load only contains one colour group, and groups are washed from lightest to darkest (`white`, `light`, `colour`, `dark`) so any dye that bleeds matters less.
- **Hand wash:** garments with `hand_wash = yes` never enter a machine load; they are listed separately and not counted toward capacity or water.
- **Packing:** within a group, garments are packed in file order into the current load until the next garment would push it over the capacity (default 6000 g); then a new load starts. This is a simple first-fit-in-order rule, not an optimiser.
- **Temperature:** a load is washed at the lowest `max_temp_c` among its garments, using the program with that temperature.
- **Water and cost:** each load uses its program's water (litres) and cost (EUR); totals are the sum over all loads, using `math.fsum` so floating-point noise does not pile up. Costs are rounded to cents half up (0.125 EUR → 0.13 EUR).
- **Fill %:** load weight ÷ capacity × 100.
- **Water per kg:** total litres ÷ machine-washable weight in kg.
- **Ties:** the fullest load keeps the earliest load if two are equal.

## Synthetic dataset
`data/garments.csv` (49 invented garments: 46 machine-washable and 3 hand-wash)

| Column | Meaning | Example |
|---|---|---|
| `item_id` | Short unique ID | `ITM_03` |
| `item_name` | Garment name | `white cotton t-shirt` |
| `color_group` | `white`, `light`, `colour` or `dark` | `white` |
| `max_temp_c` | Highest safe wash temperature: `30`, `40` or `60` | `60` |
| `weight_g` | Dry weight of one item in grams | `180` |
| `hand_wash` | `yes` (hand wash only) or `no` | `no` |

`data/wash_programs.csv` (3 invented programs)

| Column | Meaning | Example |
|---|---|---|
| `temp_c` | Wash temperature: `30`, `40` or `60` | `40` |
| `program_name` | Program name | `everyday 40` |
| `cost_eur` | Cost of one run in EUR | `0.50` |
| `water_l` | Water used by one run in litres | `55` |

See `data/data_dictionary.md` for definitions and validation rules.

## Validation
The program stops with exit code `2` and a clear message on stderr when:
- a file is missing, is not valid UTF-8, has no header, or lacks a required column;
- there are no garments or no wash programs;
- a row has the wrong number of fields, or an empty ID, item name or program name;
- an `item_id` or `temp_c` is duplicated;
- `color_group` is not one of the four groups (letter case is ignored), `max_temp_c` or `temp_c` is not 30/40/60, or `hand_wash` is not `yes`/`no`;
- a weight is not a positive number, a cost is negative (zero is allowed, e.g. a free cycle), or water is not positive;
- a garment needs a temperature that has no program, or weighs more than the capacity;
- `--capacity` is not a positive whole number of grams (parsed from the raw text with `Decimal`, so `6000.0000000000000001` is rejected instead of being rounded to 6000; non-numeric `--capacity` is a usage error, exit `1`);
- the `group` argument names an unknown colour group or one with no garments in the data.

Files saved from Excel with a UTF-8 BOM are read correctly, and extra columns beyond the required ones are ignored.

## Folder layout
```text
wash-day/
├── data/
│   ├── garments.csv
│   ├── wash_programs.csv
│   └── data_dictionary.md
├── tests/
│   └── test_wash_day.py
├── .github/workflows/tests.yml
├── wash_day.py
├── pyproject.toml
├── README.md
├── LICENSE
├── NOTICE
└── .gitignore
```

## How to run and test
```bash
cd wash-day
python3 wash_day.py summary
python3 wash_day.py loads
python3 wash_day.py programs
python3 wash_day.py group "dark"
python3 wash_day.py summary --capacity 5000 --json
python3 -m unittest discover -s tests -v
```
No installation or third-party packages are needed: run `wash_day.py` directly with Python 3.9 or newer. `pyproject.toml` is included so it can optionally be installed with `pip install .`, which adds a `wash-day` command.

## Limitations
- One flat capacity and one flat temperature per load; real machines also care about fabric bulk and drum volume.
- First-fit in file order, not an optimal packing: reordering garments in the CSV can change the number of loads.
- One percentage-free model: no detergent, energy, drying or ironing costs; no water temperature or cycle time.
- No colour-fastness test: the four colour groups are a simplifying rule of thumb.
- Data is synthetic and small; this is not a laundry or utility planning tool.

## Author & License
Created by **Dina Torabi** ([@Dinameat](https://github.com/Dinameat)). Licensed under the [GNU General Public License v3.0 or later](LICENSE) (GPL-3.0-or-later). You may use, modify and share it, including commercially, but any copy or modified version must keep the copyright notice and credit to Dina Torabi, and anything you distribute based on it must stay under the same GPL license with its source code available. You may not claim you wrote it or remove the author's name.
