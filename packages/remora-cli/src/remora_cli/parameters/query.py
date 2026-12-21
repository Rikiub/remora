from collections.abc import Generator
from typing import Annotated

from cyclopts import Parameter

from remora_cli.parsers import Query

QueryParameter = Annotated[
    Generator[Query],
    Parameter(
        help="""[green]URLs[/] and [green]queries[/] to process.
- Insert a [green]URL[/] to process.
- Insert a [green]service[/]:[green]query[/] to search and process.
""",
        negative=False,
        allow_leading_hyphen=True,
        converter=lambda type_, tokens: Query.parse(type_, tokens),
    ),
]
