from rich.text import Text

BAR_FORMS = ("line", "block", "braille")
BLOCK_FRACTIONS = ("", "▏", "▎", "▍", "▌", "▋", "▊", "▉")
SPARK_LEVELS = "▁▂▃▄▅▆▇█"


def data_bar(value: float, maximum: float, form: str, width: int, filled_color: str, track_color: str) -> Text:
    fraction = 0 if maximum <= 0 else min(1, max(0, value / maximum))
    output = Text()
    if form == "block":
        units = round(width * 8 * fraction)
        filled, remainder = divmod(units, 8)
        output.append("█" * filled, style=filled_color)
        if remainder:
            output.append(BLOCK_FRACTIONS[remainder], style=filled_color)
        output.append("░" * (width - filled - bool(remainder)), style=track_color)
    elif form == "braille":
        units = round(width * 2 * fraction)
        filled, remainder = divmod(units, 2)
        output.append("⣿" * filled, style=filled_color)
        if remainder:
            output.append("⡇", style=filled_color)
        output.append("⣿" * (width - filled - bool(remainder)), style=track_color)
    elif form == "line":
        filled = round(width * fraction)
        output.append("━" * filled, style=filled_color)
        output.append("─" * (width - filled), style=track_color)
    else:
        raise ValueError(f"Unknown bar form: {form}")
    return output


def sparkline(values: list[int], labels: list[str], color: str, axis_color: str, repeat: int = 4) -> Text:
    if len(values) != len(labels) or not values:
        raise ValueError("Sparkline values and labels must be non-empty and equal in length")
    maximum = max(values)
    output = Text()
    for value in values:
        level = 0 if maximum == 0 or value == 0 else max(1, round(value / maximum * (len(SPARK_LEVELS) - 1)))
        output.append(SPARK_LEVELS[level] * repeat, style=color)
    output.append("\n")
    for label in labels:
        output.append(label[:repeat].ljust(repeat), style=axis_color)
    return output
