# Sharelo

Share expenses with the people you live or travel with. Sharelo shows who paid, who owes whom, and where the money goes.
It is a web app you can put on your phone's home screen, and you run it on your own computer or server.

| Expenses | Add in one line | Balances | Insights |
|---|---|---|---|
| ![A list of shared expenses, with the balance on top](frontend/public/landing/expenses-light.webp) | ![The form for a new expense, filled in from one typed line](frontend/public/landing/add-light.webp) | ![Who owes whom, with a button to settle](frontend/public/landing/balances-light.webp) | ![Spending of a month by category](frontend/public/landing/insights-light.webp) |

The pictures show the demo, an invented household.

## What it does

- **Add an expense in seconds.** Type `12.50 bakery`, choose who shares it. It works without internet and is sent later.
- **Groups** for a home, a trip or just you. Friends join by link, without an account.
- **Balances and settling up** with the fewest payments.
- **Other currencies** at the rate of the day, **recurring expenses**, **budgets**, **receipt photos**.
- **Shopping list and pantry**, if you want them; with a key for the Claude API, a receipt photo fills the pantry, and the app suggests meals from what is there.
- **Trips** with dates, a budget per day and a summary at the end.
- **Insights:** by category, person, month and year, and what the running month will cost.
- **Import** from Splitwise and from your bank's CSV or Excel file: [docs/import.md](docs/import.md). **Export** to Excel or CSV.

## Run it on your laptop

You need [Docker](https://docs.docker.com/get-started/get-docker/) with Compose, and git.

1. Get the code and make the settings file:

   ```sh
   git clone https://github.com/Kamran-ov/sharelo.git
   cd sharelo
   cp .env.example .env
   ```

2. Open `.env` and replace `change-me` after `SECRET_KEY=` with a long random text. This prints one:

   ```sh
   python3 -c "import secrets; print(secrets.token_urlsafe(50))"
   ```

3. Build and start. The first time takes a few minutes:

   ```sh
   docker compose -f compose.prod.yml up -d --build
   ```

4. Open <http://localhost:8000>. **Try the demo** works at once, without an account.

5. Make your own account. Nobody can sign up on the page until you allow it, so use this command. It asks for a password:

   ```sh
   docker compose -f compose.prod.yml exec backend python manage.py create_account --email you@example.com --name You
   ```

   Then choose **Sign in** on the page.

If the page does not open, look at `docker compose -f compose.prod.yml logs backend`.
To stop: `docker compose -f compose.prod.yml down`. Your data stays. (`down -v` deletes it.)

To try it on your phone: [docs/testing.md](docs/testing.md#on-your-phone-through-a-tunnel).

## Install it on a server

One Ubuntu server behind a Cloudflare Tunnel, with no open port except SSH. Follow [docs/deploy.md](docs/deploy.md) step by step.
Accounts, email, sign-up and alerts are in [docs/ops.md](docs/ops.md).

## Update

- **Server:** it updates itself within 10 minutes when `main` changes: backup first, then the new version, and back to the old one
  if that does not start. See [docs/deploy.md](docs/deploy.md#8-how-auto-deploy-works).
- **Laptop:** `git pull`, then step 3 again.

## Backup

- **Server:** every night, 14 days are kept, and once a week a backup is restored as a test. A copy outside the server is a setting:
  [docs/deploy.md](docs/deploy.md#7-backups-off-the-server-cloudflare-r2). Restoring: [docs/deploy.md](docs/deploy.md#9-restore-a-backup).
  Moving to another server: [docs/move-server.md](docs/move-server.md).
- **Laptop:** there is no automatic backup. This writes the database to a file (receipt photos are not in it):

  ```sh
  docker compose -f compose.prod.yml exec -T db pg_dump -U sharelo sharelo > sharelo.sql
  ```

## Work on the code

Django and PostgreSQL in `backend/`, React and TypeScript in `frontend/`. How to run the tests and send a change:
[CONTRIBUTING.md](CONTRIBUTING.md). The plan is in [docs/PLAN.md](docs/PLAN.md), the API in [docs/api.md](docs/api.md).

Found a security problem? Please do not open an issue, see [SECURITY.md](SECURITY.md).

## Licence

[MIT](LICENSE). Fonts, icons and packages by others: [third-party-notices.txt](frontend/public/third-party-notices.txt).
