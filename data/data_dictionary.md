# WashDay data dictionary

All rows in this folder are **synthetic**: invented garments, invented wash programs, and made-up but plausible weights, water use and prices. They are not a real wardrobe and not a real utility bill.

## `garments.csv`

One row per garment that needs washing.

| Column | Type | Rule |
|---|---|---|
| `item_id` | text | Unique, not empty, e.g. `ITM_03` |
| `item_name` | text | Not empty, e.g. `white cotton t-shirt` |
| `color_group` | text | One of `white`, `light`, `colour`, `dark` (see below; letter case is ignored) |
| `max_temp_c` | integer | Maximum wash temperature in °C; must be `30`, `40` or `60` |
| `weight_g` | number | Dry weight of one item in grams; must be positive |
| `hand_wash` | yes/no | `yes` means hand wash only; `no` means machine washable |

### Colour groups and wash order

Dark and bright dyes can bleed onto pale clothes. A load may only contain garments from one colour group, and groups must be washed from lightest to darkest so any bleeding matters less:

1. `white` — white and near-white items that may be washed hot.
2. `light` — pale grey, beige, cream, pale blue: light colours that are not white.
3. `colour` — red, green, yellow, purple, orange, teal, coral, pink: bright or mid-tone colours.
4. `dark` — black, charcoal, navy and dark grey.

A machine load is washed at the **lowest `max_temp_c` among its garments**, and only if that temperature has a program in `wash_programs.csv`.

### Hand-wash items

Garments with `hand_wash = yes` are never put in a machine load. They are listed separately as `hand wash` items and their weight is not counted toward machine capacity.

## `wash_programs.csv`

One row per machine program available.

| Column | Type | Rule |
|---|---|---|
| `temp_c` | integer | Unique; must be `30`, `40` or `60` |
| `program_name` | text | Not empty, e.g. `everyday 40` |
| `cost_eur` | number | Cost of one run in EUR; must be zero or more |
| `water_l` | number | Water used by one run in litres; must be positive |

A program is only used if at least one garment needs it. If a garment's temperature has no matching program, the data is rejected.

## Planning rules

- **Capacity:** one machine load holds at most **6000 g** of dry laundry.
- **Packing:** within each colour group, garments are packed in input order into the current load until the next garment would exceed the capacity; then a new load starts. This is a simple first-fit-in-order rule, not an optimiser.
- **Money rounding:** costs are rounded to cents half up (0.125 EUR → 0.13 EUR); sums use `math.fsum` so float noise does not accumulate.
- **Load temperature:** the minimum `max_temp_c` of the garments in the load.
- **Program:** the program whose `temp_c` equals the load temperature.
- **Water and cost:** a load uses the water and cost of its program. Totals are the sum over all loads; nothing is shared between loads.
- **Fill %:** load weight ÷ 6000 g × 100.
- **Loads:** only colour groups that contain machine-washable garments produce loads. A group with none produces no load.
- **Tie-breaking:** when two groups or programs have the same total, the earlier one in wash order (or the lower temperature) comes first.

## Validation errors (exit code 2)

The program stops with `Error: ...` on stderr when:

- a file is missing, unreadable, not valid UTF-8, has no header, or lacks a required column;
- there are no garments or no wash programs;
- a row has the wrong number of fields, or an empty ID, name or program name;
- an `item_id` or `temp_c` is duplicated, or a `temp_c` is not one of `30`, `40`, `60`;
- `color_group` is not one of the four groups;
- `hand_wash` is not `yes` or `no`;
- a weight is not a positive number, or a cost is negative, or water is not positive;
- a garment needs a temperature that has no program;
- `--capacity` is not a positive whole number of grams (the raw text is checked with `Decimal`, so fractional grams and over-precise values are rejected), or the `group` argument is not a known colour group (`white`, `light`, `colour`, `dark`; upper/lower case is ignored).

Non-numeric option values (such as `--capacity abc`) are usage errors and exit with code 1.
