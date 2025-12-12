import json
import typer
from pathlib import Path
from rich.console import Console
from rich.table import Table

app = typer.Typer()
console = Console()

@app.command()
def compare(baseline_dir: Path, new_run_dir: Path):
    """Compare stats between two runs."""

    baseline_stats = _load_stats(baseline_dir)
    new_stats = _load_stats(new_run_dir)

    table = Table(title="Run Comparison")
    table.add_column("Metric", style="cyan")
    table.add_column("Baseline", style="magenta")
    table.add_column("New Run", style="green")
    table.add_column("Delta", style="yellow")

    # Calculate metrics
    baseline_success = _calculate_success_rate(baseline_stats)
    new_success = _calculate_success_rate(new_stats)

    baseline_avg_duration = _calculate_avg(baseline_stats, "duration_sec")
    new_avg_duration = _calculate_avg(new_stats, "duration_sec")

    # Assuming "cost" is in stats
    baseline_avg_cost = _calculate_avg(baseline_stats, "cost")
    new_avg_cost = _calculate_avg(new_stats, "cost")

    table.add_row("Success Rate", f"{baseline_success:.1f}%", f"{new_success:.1f}%", f"{new_success - baseline_success:+.1f}%")
    table.add_row("Avg Duration (s)", f"{baseline_avg_duration:.1f}", f"{new_avg_duration:.1f}", f"{new_avg_duration - baseline_avg_duration:+.1f}")
    table.add_row("Avg Cost ($)", f"{baseline_avg_cost:.2f}", f"{new_avg_cost:.2f}", f"{new_avg_cost - baseline_avg_cost:+.2f}")

    console.print(table)

    # Compare individual instances
    _compare_instances(baseline_stats, new_stats)

def _load_stats(directory: Path) -> dict[str, dict]:
    stats = {}
    for stats_file in directory.glob("**/stats.json"):
        try:
            data = json.loads(stats_file.read_text())
            stats[data["instance_id"]] = data
        except Exception:
            pass
    return stats

def _calculate_success_rate(stats: dict[str, dict]) -> float:
    if not stats:
        return 0.0
    success = sum(1 for s in stats.values() if s.get("status") == "success")
    return (success / len(stats)) * 100

def _calculate_avg(stats: dict[str, dict], key: str) -> float:
    values = [s.get(key, 0) for s in stats.values() if key in s]
    if not values:
        return 0.0
    return sum(values) / len(values)

def _compare_instances(baseline: dict[str, dict], new_run: dict[str, dict]):
    table = Table(title="Status Changes")
    table.add_column("Instance", style="cyan")
    table.add_column("Baseline Status", style="magenta")
    table.add_column("New Status", style="green")

    common_ids = set(baseline.keys()) & set(new_run.keys())

    for iid in common_ids:
        b_status = baseline[iid].get("status", "unknown")
        n_status = new_run[iid].get("status", "unknown")

        if b_status != n_status:
            table.add_row(iid, b_status, n_status)

    if table.row_count > 0:
        console.print(table)
    else:
        console.print("No status changes found for common instances.")

if __name__ == "__main__":
    app()
