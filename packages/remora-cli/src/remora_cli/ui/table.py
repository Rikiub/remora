from rich import box
from rich.highlighter import ReprHighlighter
from rich.table import Table

_hlt = ReprHighlighter()


def dict_to_table(data: dict) -> Table:
    table = Table(title=None, show_header=False, box=box.ROUNDED)
    table.add_column("Field", style="cyan", no_wrap=True)
    table.add_column("Value")

    for key, value in data.items():
        if isinstance(value, dict):
            table.add_row(key, _gen_table(value))
        elif isinstance(value, list):
            table.add_row(key, _gen_list_output(value))
        else:
            table.add_row(key, _hlt(str(value)))

    return table


def _gen_table(data: dict) -> Table:
    table = Table(show_header=False, box=box.ROUNDED, padding=(0, 1))
    table.add_column("K", style="bold yellow", no_wrap=True)
    table.add_column("V")

    for k, v in data.items():
        if isinstance(v, dict):
            table.add_row(k, _gen_table(v))
        elif isinstance(v, list):
            table.add_row(k, _gen_list_output(v))
        else:
            # Handle long strings/URLs so they don't break the table
            value = str(v)

            if len(value) > 80:
                value = f"{value[:77]}..."

            table.add_row(k, _hlt(value))

    return table


def _gen_list_output(data_list: list):
    """Helper to decide how to show a list."""

    if not data_list:
        return _hlt("[]")

    # If it's a list of dicts, stack them as nested tables
    if isinstance(data_list[0], dict):
        # We use a Grid or a transparent table to stack the nested dict tables
        stack = Table.grid(padding=(1, 0))
        for item in data_list:
            stack.add_row(_gen_table(item))
        return stack

    # Otherwise, just return the highlighted string representation
    return _hlt(str(data_list))
