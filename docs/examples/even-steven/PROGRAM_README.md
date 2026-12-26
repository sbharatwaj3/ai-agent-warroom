# Even Steven

Reads a plain text file of trip expenses, draws what each person paid and owed,
and lists the fewest payments that settle everything.

```
uv run python src/main.py
```

Without a file it shows an example trip:

```text
An example trip:
  Ana paid 84.50 for dinner
  Ben paid 30 for petrol, for Ana, Ben
  Cleo paid 120 for the cabin, for everyone but Ben
  Dan paid 18.40 for breakfast

Even Steven: 4 expenses, 252.90 in total
█ paid: what they put in   ░ owed: their share

Ana   paid  █████████████████████████████████████                  84.50
      owed  ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░                    80.73
Ben   paid  █████████████                                          30.00
      owed  ░░░░░░░░░░░░░░░░░░                                     40.73
Cleo  paid  ████████████████████████████████████████████████████  120.00
      owed  ░░░░░░░░░░░░░░░░░░░░░░░░░░░░                           65.72
Dan   paid  ████████                                               18.40
      owed  ░░░░░░░░░░░░░░░░░░░░░░░░░░░░                           65.72

To settle up, 3 payments:
  Ben pays 3.77 to Ana.
  Ben pays 6.96 to Cleo.
  Dan pays 47.32 to Cleo.

Your own trip: uv run python src/main.py trip.txt
```

## Your own trip

Write one expense per line in a text file, saved as UTF-8, and add its name:

```
uv run python src/main.py trip.txt
```

`--help` shows a short reminder.

## How to write lines

```
NAME paid AMOUNT for WHAT
NAME paid AMOUNT for WHAT, for NAME, NAME
NAME paid AMOUNT for WHAT, for everyone but NAME
```

- **The comma before `for` and the names matters.** `Ben paid 30 for petrol, for Ana`
  is shared by Ana alone. Without the comma, everyone shares.
- **`everyone` means everybody named anywhere in the file**, also further down.
  Names on lines that were not understood do not count.
- Upper and lower case in names do not matter: `ana` and `Ana` are the same person.
- Write amounts as `84.50` or `84,50`, without a currency sign or thousands separator.
- Leftover cents go one each to the first people sharing that expense.
- Lines that are not understood are left out and listed at the end, with the reason.

## How few payments?

The number of payments is the true minimum as long as at most 16 people with
uneven balances remain after exactly opposite balances are paired. Beyond that
the list is still correct, but may not be the shortest.

## Tests

```
.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider
```

That is the Windows path; on macOS and Linux, Python is at `.venv/bin/python`.
