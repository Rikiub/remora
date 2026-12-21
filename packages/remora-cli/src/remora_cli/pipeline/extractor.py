from collections.abc import AsyncIterable, Iterable

from loguru import logger
from pydantic import AnyUrl

import remora
from remora.exceptions import RemoraError
from remora.models import ExtractResult, Search
from remora_cli.parsers import Query, SearchTarget
from remora_cli.ui.rich import CONSOLE


async def extract_queries(
    queries: Iterable[Query],
    client: remora.Client,
) -> AsyncIterable[tuple[SearchTarget, ExtractResult | Search]]:
    for query in queries:
        try:
            if (
                query.target == "url"
                and (cookies := client._session.network_options.cookies)
                and (url_host := AnyUrl(query.entry).host)
                and cookies.get_expired_cookies(url_host)
            ):
                logger.warning(
                    f"The given cookies for the domain '{url_host}' are expired. "
                    "It could do unexpected behaviour. "
                    "Please update your cookies file the next time."
                )

            with CONSOLE.status("Searching[blink]...[/]"):
                if query.target == "url":
                    logger.info('Extract URL: "{url}"', url=query.entry, icon="🔎")
                    result = await client.extract(query.entry)

                    if result.type == "playlist":
                        logger.info(
                            'Playlist title: "{title}"',
                            title=result.title,
                            icon="🔎",
                        )

                else:
                    logger.info(
                        'Search from {extractor}: "{query}"',
                        extractor=query.target,
                        query=query.entry,
                        icon="🔎",
                    )

                    result = await client.extract_search(query.entry, query.target)

                    if not result.entries.medias():
                        logger.warning("No results found")
                        raise SystemExit()

                await logger.complete()
            yield query.target, result
        except RemoraError as error:
            logger.error("{message}", message=str(error))
