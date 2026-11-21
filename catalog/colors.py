"""Colour names -> swatch colours for the little dots on the product page."""

COLORS = {
    "black": "#1d1d1f",
    "white": "#ffffff",
    "grey": "#8e8e93",
    "gray": "#8e8e93",
    "silver": "#c7c7cc",
    "red": "#d70015",
    "blue": "#0a4fb4",
    "royal blue": "#1457c6",
    "navy": "#14274e",
    "green": "#2f8f4e",
    "olive": "#6b6b2e",
    "yellow": "#f2c230",
    "gold": "#c9a227",
    "orange": "#f08a24",
    "pink": "#f0a3b8",
    "purple": "#7a4cc2",
    "brown": "#6f4a32",
    "tan": "#b98b5e",
    "beige": "#d9c3a0",
    "cream": "#f2ead8",
    "nude": "#e3b99a",
    "burgundy": "#6d1a2b",
    "multi": "#bdbdc2",
}


def color_hex(name):
    return COLORS.get((name or "").strip().lower(), "#c7c7cc")
