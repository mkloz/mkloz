# Profile card

The code behind the card at the top of the profile README. It draws `profile-card.svg`:
an ASCII-art portrait beside a neofetch-style readout, with live GitHub stats and an
age that counts up every day.

A GitHub Actions workflow, [`update-card.yml`](../.github/workflows/update-card.yml),
rebuilds the card at 00:23 UTC every day, whenever `card/` changes on `main`, and from
the **Run workflow** button. Its runs never add a contributor to the repository. On pull
requests it does a dry run: it fetches the stats and builds the card, but commits nothing.

## Changing the card

| To change | Edit | Then |
| --- | --- | --- |
| The words | `profile.toml` | Push. The workflow rebuilds the card. |
| The contact buttons | `BUTTONS` in `buttons.py` | Run `python -m card.buttons` and commit `assets/contacts/`. |
| The portrait | Your ASCII-art picture | Run `python -m card.portrait picture.png` and commit `portrait.png`. |
| Colours and sizes | `config.py` | Push. Redraw the buttons too if their colours changed. |

To recount commits and lines of code from scratch, run the workflow by hand with
**Recount commits and lines of code from scratch** ticked.

## How it works

| Module | Does |
| --- | --- |
| `stats.py` | Fetches the numbers from GitHub's GraphQL API into `cache/stats.json`. Commits and lines of code come from walking each repository's default branch for your commits. `cache/loc.json` keeps the counts per repository, so a repository is only walked again after it gets new commits. |
| `build.py` | Builds `profile-card.svg` and the two "Last update" stamps in the README footer, one per GitHub theme. |
| `content.py` | Loads and checks `profile.toml`. |
| `text.py` | Lays out the right-hand text: dot leaders, rules, the age, the stats rows. |
| `svg.py` | Draws the card, the stamps and the buttons with `xml.etree`, so all text is escaped. |
| `github.py` | A small GraphQL client. It retries GitHub's temporary failures with backoff. |
| `buttons.py`, `portrait.py` | The tools for the buttons and the portrait. |

The tools run from the repository root with Python 3.12 or later and need nothing
outside the standard library. `card.portrait` is the exception: it needs Pillow and NumPy.
Run any tool with `--help` for its options.

`profile-card.svg` embeds CardMono, a subset of DejaVu Sans Mono renamed as its licence
asks ([`font/LICENSE-DejaVu.txt`](font/LICENSE-DejaVu.txt)). The portrait is
`portrait.png`, white characters on black. The card uses it as a mask, so it can take
any colour.

## Development

```sh
python -m venv .venv && . .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install --group dev   # ruff, mypy, pytest, Pillow and NumPy

ruff check && ruff format --check   # lint and formatting, every ruff rule
mypy                                # strict type checking
pytest                              # the tests in card/tests
```

The [Checks workflow](../.github/workflows/checks.yml) runs the same commands on every
pull request: the tests on Python 3.12 and 3.14.

To try a change without touching the real files, build into another folder. To build
the card as it would look at a given moment, pass `--now`:

```sh
python -m card.build --out-dir /tmp/card --now 2026-11-21T09:00:00Z
```
