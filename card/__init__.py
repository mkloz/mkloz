"""Neofetch-style GitHub profile card for mkloz.

Run the tools from the repository root. They need Python 3.11+ and nothing outside
the standard library, except ``card.portrait``, which needs Pillow and NumPy.

Command-line tools:
    card.stats     Fetch the GitHub numbers into ``card/cache/stats.json``.
    card.build     Rebuild ``profile-card.svg`` and the README footer's update stamps.
    card.buttons   Redraw the contact buttons under the card.
    card.portrait  Turn an ASCII-art picture into ``card/portrait.png``.

Library modules:
    content        Load and check ``card/profile.toml``, the words on the card.
    text           Lay out the card's lines: dot leaders, rules, uptime and stats rows.
    svg            Draw the card, the buttons and the update stamps as SVG.
    github         A small GitHub GraphQL client that retries GitHub's transient failures.
"""
