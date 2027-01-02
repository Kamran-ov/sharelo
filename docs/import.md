# Import expenses

Open **Import**: in the sidebar on a computer, in the groups list's *Menu* on a phone, or in *Settings*. Importing the same thing
again creates nothing twice.

| From | Way |
|---|---|
| Splitwise | with your API key (exact, recommended), or a CSV file |
| A bank | a CSV or Excel file, read with a format you make once |

## Splitwise, with your API key

1. On secure.splitwise.com/apps register an application and copy its API key.
2. *Import* → *Splitwise, with your API key*. Paste it and choose *Fetch my groups*.
3. Tick the groups and pick a target for each: a new Sharelo group, or an existing one.
4. For each group: match the people, check the preview, import.

Import is enabled only when the balances afterwards equal Splitwise's own. The key is used for those requests only and never
stored ([ADR 013](adr/013-splitwise-key-per-request.md)).

**People who already have an account.** A Splitwise person can be matched to a Sharelo account you already share a group with, listed as
"Bea (account · Home)". The new group is then in their list at once. Your matches are remembered for the next import.

## Splitwise, CSV file

1. In Splitwise open the group, then Settings → *Export as spreadsheet*.
2. *Import* → *Splitwise CSV file*, pick the group and upload the file.
3. Match each person to a member, or choose *Add as new person*.
4. Check the preview. Import is enabled only when every balance equals the file's "Total balance" row.

A newer export later adds only the new rows. Rows you edited or deleted in Splitwise after an import are listed and must be deleted
in Sharelo first.

**Expenses somebody paid for themselves.** The file shows them with 0.00 for everybody and does not say who paid. The preview lists them:
choose a person per row, *Assign all* to one person, or *Skip these rows*. If you marked such rows in the description
("Sam- coffee", "Coffee (S)"), turn on *Advanced: description markers* and they are assigned for you. The API import does not have this gap.

More: [api.md](api.md) "Splitwise CSV import", [ADR 006](adr/006-splitwise-csv-row-ids.md).

## Splitwise, on the command line

For a whole group's history in one go. **The first real run is final:** later runs skip rows by their Splitwise id, and nothing is
ever deleted for good. So make a backup first and import into a **new, empty** group.

```sh
cd backend
export SPLITWISE_API_KEY=...
python manage.py import_splitwise --group 555 --into 7 --map 101=21 --map 102=22 --dry-run
python manage.py import_splitwise --group 555 --into 7 --map 101=21 --map 102=22
python manage.py check_splitwise --group 555 --into 7 --map 101=21 --map 102=22
```

- `--group` is the Splitwise id from the group's address, `--into` is our group, `--map` is `<Splitwise user>=<our member>`. Without `--map`
  the command lists both.
- `--dry-run` writes nothing. Read its counts, errors and unknown categories first.
- Missing exchange rates are fetched. If a currency has none, the import refuses and names it.
- In the balance check the line in the group's currency must have no ✗. `= after cent adjustment` is a Splitwise rounding gap
  closed with our one-cent rule. Other currencies are shown but not compared.
- `check_splitwise` only reads. It compares counts, balances and totals and exits 1 on any difference.
  [ops.md](ops.md#what-a-clean-check-prints) says what to do then.

On a server: [ops.md](ops.md#import-splitwise-history-on-the-server).

## A bank file

There are no built-in banks. You make a **format** once per bank, from a sample file:

1. *Settings* → *Bank formats* → *Create format*. Name it and choose a CSV or XLSX file.
2. Say what each column is: date, amount, shop, and so on. Guesses are filled in. The preview shows the result.
   **Save** stays off until every line can be read.
3. *Import* → *Bank file*, pick the group and the format, and upload the file.
4. In the review decide each row: shared, personal or skip. The category and split are already suggested. Nothing is an expense before that.

The same month again, or months that overlap, is safe: rows already there are skipped. If the bank changes its columns, the upload says which
ones, and you can edit the format with that file.

*Remember for this shop* saves your choice for the next file. The list is in the group's settings under *Shop rules*.

On the command line, `--dry-run` prints the counts and totals and writes nothing:

```sh
cd backend
python manage.py stage_bank_file --group 7 --member 21 --format 3 --dry-run bank.csv
```

Details: [api.md](api.md) "Bank imports".
