"""CLI entry point for plane-cli."""

from __future__ import annotations

import time

import click
from rich.console import Console
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn

from .config import load_config, PlaneConfig
from .api import PlaneClient, PlaneAPIError

console = Console()


class Context:
    """CLI context holding config and client."""

    def __init__(self):
        self.config: PlaneConfig | None = None
        self.client: PlaneClient | None = None
        self.verbose: bool = False

    def load(self):
        if self.config is None:
            try:
                self.config = load_config()
                self.client = PlaneClient(self.config, verbose=self.verbose)
            except (FileNotFoundError, ValueError) as e:
                console.print(f"[red]Error:[/red] {e}")
                raise SystemExit(1)

    def get_workspace(self, workspace: str | None) -> str:
        """Get workspace from arg or config default."""
        if workspace:
            return workspace
        self.load()
        if self.config.workspace:
            return self.config.workspace
        console.print("[red]Error:[/red] --workspace is required (or set 'workspace' in ~/.plane.yaml)")
        raise SystemExit(1)

    def get_project(self, project: str | None) -> str:
        """Get project from arg or config default."""
        if project:
            return project
        self.load()
        if self.config.project:
            return self.config.project
        console.print("[red]Error:[/red] --project is required (or set 'project' in ~/.plane.yaml)")
        raise SystemExit(1)

    def get_client(self) -> PlaneClient:
        """Get or create API client."""
        self.load()
        return self.client


pass_context = click.make_pass_decorator(Context, ensure=True)


@click.group()
@click.version_option()
@click.option("--verbose", "-v", is_flag=True, help="Show debug output")
@click.pass_context
def main(ctx, verbose: bool):
    """Plane CLI - Bulk operations for Plane project management."""
    ctx.ensure_object(Context)
    ctx.obj.verbose = verbose


@main.group("list")
def list_cmd():
    """List resources."""
    pass


@list_cmd.command("workspaces")
@pass_context
def list_workspaces(ctx: Context):
    """List all workspaces."""
    client = ctx.get_client()
    try:
        workspaces = client.list_workspaces()
        table = Table(title="Workspaces")
        table.add_column("Slug", style="cyan")
        table.add_column("Name")

        for ws in workspaces:
            table.add_row(ws.get("slug", ""), ws.get("name", ""))

        console.print(table)
    except PlaneAPIError as e:
        console.print(f"[red]API Error:[/red] {e}")
        raise SystemExit(1)


@list_cmd.command("projects")
@click.option("--workspace", "-w", help="Workspace slug (uses config default if not set)")
@pass_context
def list_projects(ctx: Context, workspace: str | None):
    """List all projects in a workspace."""
    workspace = ctx.get_workspace(workspace)
    client = ctx.get_client()
    try:
        projects = client.list_projects(workspace)
        table = Table(title=f"Projects in {workspace}")
        table.add_column("ID", style="cyan")
        table.add_column("Name")
        table.add_column("Identifier")

        for proj in projects:
            table.add_row(
                proj.get("id", ""),
                proj.get("name", ""),
                proj.get("identifier", ""),
            )

        console.print(table)
    except PlaneAPIError as e:
        console.print(f"[red]API Error:[/red] {e}")
        raise SystemExit(1)


@list_cmd.command("states")
@click.option("--workspace", "-w", help="Workspace slug (uses config default if not set)")
@click.option("--project", "-p", help="Project ID (uses config default if not set)")
@pass_context
def list_states(ctx: Context, workspace: str | None, project: str | None):
    """List all states for a project."""
    workspace = ctx.get_workspace(workspace)
    project = ctx.get_project(project)
    client = ctx.get_client()
    try:
        states = client.list_states(workspace, project)
        table = Table(title="States")
        table.add_column("ID", style="cyan")
        table.add_column("Name")
        table.add_column("Group")
        table.add_column("Color")

        for state in states:
            table.add_row(
                state.get("id", ""),
                state.get("name", ""),
                state.get("group", ""),
                state.get("color", ""),
            )

        console.print(table)
    except PlaneAPIError as e:
        console.print(f"[red]API Error:[/red] {e}")
        raise SystemExit(1)


@list_cmd.command("work-items")
@click.option("--workspace", "-w", help="Workspace slug (uses config default if not set)")
@click.option("--project", "-p", help="Project ID (uses config default if not set)")
@click.option("--state", "-s", help="Filter by state name or ID")
@click.option("--limit", "-l", type=int, default=50, help="Max items to show")
@pass_context
def list_work_items(ctx: Context, workspace: str | None, project: str | None, state: str | None, limit: int):
    """List work items in a project."""
    workspace = ctx.get_workspace(workspace)
    project = ctx.get_project(project)
    client = ctx.get_client()
    try:
        table = Table(title="Work Items")
        table.add_column("ID", style="cyan")
        table.add_column("Sequence", style="dim")
        table.add_column("Name")
        table.add_column("State")

        count = 0
        for item in client.list_work_items(workspace, project, state=state):
            if count >= limit:
                break
            table.add_row(
                item.get("id", ""),
                str(item.get("sequence_id", "")),
                item.get("name", "")[:50],
                item.get("state", {}).get("name", "") if isinstance(item.get("state"), dict) else str(item.get("state", "")),
            )
            count += 1

        console.print(table)
        if count == limit:
            console.print(f"[dim]Showing first {limit} items. Use --limit to see more.[/dim]")
    except PlaneAPIError as e:
        console.print(f"[red]API Error:[/red] {e}")
        raise SystemExit(1)


@main.group()
def archive():
    """Archive operations."""
    pass


@archive.command("work-items")
@click.option("--workspace", "-w", help="Workspace slug (uses config default if not set)")
@click.option("--project", "-p", help="Project ID (uses config default if not set)")
@click.option("--state", "-s", required=True, help="State name or ID to filter by")
@click.option("--dry-run", is_flag=True, help="Show what would be archived without making changes")
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt")
@pass_context
def archive_work_items(ctx: Context, workspace: str | None, project: str | None, state: str, dry_run: bool, yes: bool):
    """Bulk archive work items matching a state."""
    workspace = ctx.get_workspace(workspace)
    project = ctx.get_project(project)
    client = ctx.get_client()

    try:
        # First, collect all matching work items
        console.print(f"[cyan]Fetching work items with state {state}...[/cyan]")
        items = list(client.list_work_items(workspace, project, state=state))

        if not items:
            console.print("[yellow]No work items found matching the criteria.[/yellow]")
            return

        # Show what will be archived
        table = Table(title=f"Work Items to Archive ({len(items)} total)")
        table.add_column("ID", style="cyan")
        table.add_column("Sequence")
        table.add_column("Name")

        for item in items:
            table.add_row(
                item.get("id", ""),
                str(item.get("sequence_id", "")),
                item.get("name", "")[:60],
            )

        console.print(table)

        if dry_run:
            console.print("[yellow]Dry run - no changes made.[/yellow]")
            return

        # Confirm
        if not yes:
            if not click.confirm(f"Archive {len(items)} work items?"):
                console.print("[yellow]Cancelled.[/yellow]")
                return

        # Archive each item with rate limiting (60 req/min = 1 req/sec)
        success = 0
        failed = 0
        delay = 1.1  # seconds between requests to stay under rate limit

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task(f"Archiving {len(items)} work items...", total=len(items))

            for i, item in enumerate(items):
                item_id = item.get("id")
                try:
                    client.archive_work_item(workspace, project, item_id)
                    success += 1
                except PlaneAPIError as e:
                    console.print(f"[red]Failed to archive {item_id}:[/red] {e}")
                    failed += 1
                progress.advance(task)

                # Throttle requests to avoid rate limiting (skip delay after last item)
                if i < len(items) - 1:
                    time.sleep(delay)

        console.print(f"\n[green]Archived: {success}[/green]")
        if failed:
            console.print(f"[red]Failed: {failed}[/red]")

    except PlaneAPIError as e:
        console.print(f"[red]API Error:[/red] {e}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
