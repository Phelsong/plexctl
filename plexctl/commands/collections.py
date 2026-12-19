"""Collection management commands for plexctl.

These commands are accessible via `plexctl library collections`.
A deprecated top-level alias `plexctl collections` also exists for
backward compatibility.
"""

import typer
from rich.console import Console
from rich.table import Table

from plexctl.client import PlexClient
from plexctl.commands._helpers import if_empty_print, output_csv, require_confirm
from plexctl.config import load_config
from plexctl.converters import collection_info_to_csv, collection_metadata_to_csv
from plexctl.options import CsvFlag, OutputFile
from plexctl.services.library import LibraryService
from plexctl.utils.live import stream_table

collections_app = typer.Typer(
    name="collections", help="Manage Plex collections.", no_args_is_help=True
)
console = Console()


def _get_service() -> LibraryService:
    """Load config and create a connected LibraryService."""
    config = load_config()
    client = PlexClient(config)
    return LibraryService(client)


# --- List collections --------------------------------------------------------


@collections_app.command("list")
def list_collections(
    section: str | None = typer.Option(
        None, "--section", "-s", help="Section key to filter collections"
    ),
    csv_output: CsvFlag = False,
    output: OutputFile = None,
) -> None:
    """List all collections, optionally filtered by section."""
    service = _get_service()

    section_key = int(section) if section else None
    colls = service.list_collections(section_key=section_key)

    label = f" in section {section}" if section else ""
    if if_empty_print(colls, f"No collections found{label}."):
        return

    if output_csv(colls, collection_info_to_csv, csv_output, output):
        return

    table = Table(title="Collections")
    table.add_column("Key", style="cyan", justify="right")
    table.add_column("Title", style="green")
    table.add_column("Smart", style="yellow")
    table.add_column("Items", style="magenta", justify="right")

    with stream_table(table, console):
        for coll in colls:
            table.add_row(
                coll.key, coll.title, "✓" if coll.smart else "✗", str(coll.content_count)
            )


# --- Get collection ----------------------------------------------------------


@collections_app.command("get")
def get_collection(
    key: str = typer.Argument(help="Collection rating key"),
    csv_output: CsvFlag = False,
    output: OutputFile = None,
) -> None:
    """Get detailed metadata for a collection."""
    service = _get_service()
    print(key)
    coll = service.get_collection(key)

    if coll is None:
        console.print(f"[red]Collection not found: {key}[/red]")
        raise typer.Exit(code=1)

    if output_csv([coll], collection_metadata_to_csv, csv_output, output):
        return

    console.print(f"\n[bold]{coll.title}[/bold]")
    console.print(f"  Key:           {coll.key}")
    console.print(f"  Smart:         {'Yes' if coll.smart else 'No'}")
    console.print(f"  Item Count:    {coll.content_count}")
    if coll.section_title:
        console.print(f"  Section:       {coll.section_title}")
    if coll.content:
        console.print(f"  Filter:        {coll.content}")
    if coll.summary:
        console.print(f"\n  {coll.summary}\n")


# --- Create collection -------------------------------------------------------


def _parse_filter_args(filter_args: list[str]) -> dict[str, str | list[str]]:
    """Parse repeatable ``key=value`` CLI filters into a params dict.

    Repeated keys are collected into lists (so ``-f collection=1
    -f collection=2`` filters on two collections).
    """
    filters: dict[str, str | list[str]] = {}
    for arg in filter_args:
        name, sep, value = arg.partition("=")
        if not sep or not name:
            console.print(f"[red]Invalid filter '{arg}' (expected key=value)[/red]")
            raise typer.Exit(code=1)
        existing = filters.get(name)
        if existing is None:
            filters[name] = value
        elif isinstance(existing, list):
            existing.append(value)
        else:
            filters[name] = [existing, value]
    return filters


@collections_app.command("create")
def create_collection(
    name: str = typer.Argument(help="Collection title"),
    section: str = typer.Option(
        ..., "--section", "-s", help="Section key to create the collection in"
    ),
    smart: bool = typer.Option(False, "--smart", help="Create a smart collection"),
    filter_args: list[str] | None = typer.Option(  # noqa: B008
        None,
        "--filter",
        "-f",
        help="Smart filter as key=value (repeatable), e.g. -f 'title=Squishy'",
    ),
    sort: str | None = typer.Option(None, "--sort", help="Smart sort, e.g. addedAt:desc"),
    limit: int | None = typer.Option(None, "--limit", help="Smart result limit"),
    libtype: str | None = typer.Option(
        None, "--libtype", help="Smart libtype filter (movie, show, episode, ...)"
    ),
    exclude: list[str] | None = typer.Option(  # noqa: B008
        None,
        "--exclude",
        "-e",
        help="Exclude titles containing this value (AND-NOT, repeatable; comma = OR)",
    ),
    uri: str | None = typer.Option(
        None, "--uri", help="Full server:// filter URI (overrides --filter/--sort/--limit)"
    ),
) -> None:
    """Create a new (regular or smart) collection in a library section.

    Examples:
        plexctl library collections create "My Favorites" --section 5
        plexctl library collections create "Squishy Smart" --section 5 --smart -f 'title=Squishy'
        plexctl library collections create "Recent ME" --section 5 --smart \\
            -f unwatched=1 --sort addedAt:desc --limit 20
        plexctl library collections create "Bake Smart" --section 5 --smart \\
            -f collection=104194
        plexctl library collections create "Makeovers" --section 5 --smart \\
            -f 'title=Makeover' -e Thrift -e Dollar
    """
    service = _get_service()
    filters = _parse_filter_args(filter_args) if filter_args else None
    try:
        coll = service.create_collection(
            title=name,
            section_key=section,
            smart=smart,
            filters=filters,
            exclusions=list(exclude) if exclude else None,
            sort=sort,
            limit=limit,
            libtype=libtype,
            uri=uri,
        )
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from None

    smart_note = " (smart)" if coll.smart else ""
    console.print(
        f"[green]✓ Created collection '{coll.title}'{smart_note} (key={coll.key})[/green]"
    )
    if coll.content:
        console.print(f"  Filter: {coll.content}")


# --- Update collection -------------------------------------------------------


@collections_app.command("update")
def update_collection(
    key: str = typer.Argument(help="Collection rating key"),
    title: str | None = typer.Option(None, "--title", "-t", help="New title for the collection"),
    summary: str | None = typer.Option(None, "--summary", help="New summary/description"),
    filter_args: list[str] | None = typer.Option(  # noqa: B008
        None,
        "--filter",
        "-f",
        help="Replace the filter on a smart collection as key=value (repeatable)",
    ),
    sort: str | None = typer.Option(None, "--sort", help="Smart sort, e.g. addedAt:desc"),
    limit: int | None = typer.Option(None, "--limit", help="Smart result limit"),
    libtype: str | None = typer.Option(
        None, "--libtype", help="Smart libtype filter (movie, show, episode, ...)"
    ),
    exclude: list[str] | None = typer.Option(  # noqa: B008
        None,
        "--exclude",
        "-e",
        help="Exclude titles containing this value (AND-NOT, repeatable; comma = OR)",
    ),
) -> None:
    """Update a collection's metadata (and/or a smart collection's filter).

    Examples:
        plexctl library collections update 12345 --title "New Name"
        plexctl library collections update 12345 --summary "Updated description"
        plexctl library collections update 12345 --smart -f unwatched=1 --sort addedAt:desc
    """
    smart_options = (
        bool(filter_args) or sort is not None or limit is not None or libtype is not None
        or bool(exclude)
    )
    if title is None and summary is None and not smart_options:
        console.print(
            "[yellow]Specify at least --title, --summary, or --filter to update.[/yellow]"
        )
        raise typer.Exit(code=1)

    service = _get_service()

    if smart_options:
        if title is not None or summary is not None:
            console.print("[red]Smart filters cannot be combined with --title/--summary.[/red]")
            raise typer.Exit(code=1)
        filters = _parse_filter_args(filter_args) if filter_args else {}
        try:
            result = service.update_smart_filters(
                key,
                filters=filters,
                exclusions=list(exclude) if exclude else None,
                sort=sort,
                limit=limit,
                libtype=libtype,
            )
        except ValueError as exc:
            console.print(f"[red]{exc}[/red]")
            raise typer.Exit(code=1) from None

        if result is None:
            console.print(f"[red]Failed to update collection {key}[/red]")
            raise typer.Exit(code=1)

        console.print(f"[green]✓ Updated filter on '{result.title}'[/green]")
        if result.content:
            console.print(f"  Filter: {result.content}")
        return

    result = service.update_collection(key, title=title, summary=summary)

    if result is None:
        console.print(f"[red]Failed to update collection {key}[/red]")
        raise typer.Exit(code=1)

    console.print(f"[green]✓ Updated collection '{result.title}'[/green]")


# --- Delete collection -------------------------------------------------------


@collections_app.command("delete")
def delete_collection(
    key: str = typer.Argument(help="Collection rating key"),
    confirm: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt."),
) -> None:
    """Delete a collection permanently.

    The collection's member items are not deleted.

    Example:
        plexctl library collections delete 12345 --yes
    """
    require_confirm(confirm, f"delete collection {key}")

    service = _get_service()
    service.delete_collection(key)
    console.print(f"[green]✓ Deleted collection {key}[/green]")


# --- Add items to collection --------------------------------------------------


@collections_app.command("add")
def add_to_collection(
    key: str = typer.Argument(help="Rating key of the collection"),
    items: list[str] = typer.Argument(..., help="Rating keys of items to add"),  # noqa: B008
) -> None:
    """Add items to a collection.

    Example:
        plexctl library collections add 12345 56789 56790
    """
    if not items:
        console.print("[yellow]No items specified.[/yellow]")
        raise typer.Exit(code=1)

    service = _get_service()
    try:
        result = service.add_to_collection(key, items)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from None

    if result is None:
        console.print(f"[red]Collection not found: {key}[/red]")
        raise typer.Exit(code=1)

    console.print(
        f"[green]✓ Added {len(items)} item(s) to "
        f"'{result.title}' (now {result.content_count} items)[/green]"
    )


# --- Remove items from collection ---------------------------------------------


@collections_app.command("remove")
def remove_from_collection(
    key: str = typer.Argument(help="Rating key of the collection"),
    items: list[str] = typer.Argument(..., help="Rating keys of items to remove"),  # noqa: B008
    confirm: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt."),
) -> None:
    """Remove items from a collection.

    Example:
        plexctl library collections remove 12345 56789 --yes
    """
    require_confirm(confirm, f"remove {len(items)} item(s) from collection {key}")

    service = _get_service()
    try:
        service.remove_from_collection(key, items)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from None

    console.print(f"[green]✓ Removed {len(items)} item(s) from collection {key}[/green]")
