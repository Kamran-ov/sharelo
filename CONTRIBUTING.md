# Contributing

Thank you for looking at Sharelo. It is a personal project, so a reply can take a while, and not every idea will fit.

- **A bug or an idea:** open an issue first. For a bug, say what you did, what you expected and what happened. Use invented
  names and amounts, never real ones.
- **A security problem:** not in an issue, see [SECURITY.md](SECURITY.md).
- **Code:** open a pull request against `develop`, not `main`. Keep it to one thing and add a test for it.

There is no contributor agreement. What you send in is published under the [MIT licence](LICENSE), like the rest.

## Run the tests

You need Docker, or PostgreSQL 16 or newer with Python 3.12 and Node 22.22.2 or newer.

```sh
USE_DOCKER=1 make test    # with Docker
```

Without Docker, in a Python virtual environment:

```sh
make install
make test
```

`make test` needs a database: by default `postgres://sharelo:sharelo@localhost:5432/sharelo`, with a role that may create
databases and extensions. Set `DATABASE_URL` for another one. More in [docs/testing.md](docs/testing.md).

## Good to know

- Money is whole cents everywhere, never a float.
- Rules about money live in `backend/ledger/services/`, not in views and not in the frontend.
- No real figures, names or bank files in tests and docs.
