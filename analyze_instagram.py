#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "beautifulsoup4>=4.12",
#   "pandas>=2.0",
#   "matplotlib>=3.7",
#   "lxml>=4.9",
# ]
# ///
"""
Instagram export data availability analyzer.

For each user export found in BASE_DIR, extracts the timestamp range
(first and last event) for each data type, then produces:
  - A CSV summary table
  - A Gantt-style chart showing data availability per data type
"""

import re
import sys
from pathlib import Path
from datetime import datetime

import pandas as pd
from bs4 import BeautifulSoup
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.patches as mpatches

BASE_DIR = Path(__file__).parent

DATA_TYPES: list[tuple[str, list[str]]] = [
    ("Comments", [
        "your_instagram_activity/comments/posts_comments_1.html",
        "your_instagram_activity/comments/post_comments_1.html",
    ]),
    ("Saved Posts", [
        "your_instagram_activity/saved/saved_posts.html",
    ]),
    ("Story Polls", [
        "your_instagram_activity/story_interactions/polls.html",
    ]),
    ("Stories Viewed", [
        "your_instagram_activity/story_interactions/stories_viewed.html",
    ]),
    ("Story Likes", [
        "your_instagram_activity/story_interactions/story_likes.html",
    ]),
    ("Liked Comments", [
        "your_instagram_activity/likes/liked_comments.html",
    ]),
    ("Liked Posts", [
        "your_instagram_activity/likes/liked_posts.html",
    ]),
    ("Posts Viewed", [
        "ads_information/ads_and_topics/posts_viewed.html",
    ]),
    ("Videos Watched", [
        "ads_information/ads_and_topics/videos_watched.html",
    ]),
    ("Ads Viewed", [
        "ads_information/ads_and_topics/ads_viewed.html",
    ]),
    ("Ads Clicked", [
        "ads_information/ads_and_topics/ads_clicked.html",
    ]),
    ("Following", [
        "connections/followers_and_following/following.html",
    ]),
    ("Followers", [
        "connections/followers_and_following/followers_1.html",
    ]),
    ("Recently Unfollowed", [
        "connections/followers_and_following/recently_unfollowed_profiles.html",
    ]),
    ("Posts (own)", [
        "your_instagram_activity/media/posts_1.html",
    ]),
    ("Stories (own)", [
        "your_instagram_activity/media/stories.html",
    ]),
    ("Reposts", [
        "your_instagram_activity/media/reposts.html",
    ]),
    ("Recent Searches", [
        "logged_information/recent_searches/recent_searches.html",
    ]),
    ("Profile Searches", [
        "logged_information/recent_searches/profile_searches.html",
    ]),
    ("Word/Phrase Searches", [
        "logged_information/recent_searches/word_or_phrase_searches.html",
    ]),
    ("Interest Categories", [
        "your_instagram_activity/ai/interest_categories.html",
    ]),
]

# Regex matching Instagram export timestamp format: "Apr 18, 2026 7:58 pm"
TS_PATTERN = re.compile(
    r"\b([A-Z][a-z]{2} \d{1,2}, \d{4} \d{1,2}:\d{2} [ap]m)\b"
)
TS_FORMAT = "%b %d, %Y %I:%M %p"

# Discard timestamps outside this window (Meta sometimes exports year 2125/2126 artefacts)
TS_MIN = datetime(2004, 1, 1) 
TS_MAX = datetime(2030, 12, 31)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def extract_username(export_dir: Path) -> str:
    """Derive a human-readable username from the export directory name."""
    name = export_dir.name
    # Pattern: R_XXXX_instagram-USERNAME-YYYY-MM-DD-HASH (optional suffix)
    m = re.search(r"instagram-(.+?)-\d{4}-\d{2}-\d{2}", name)
    if m:
        return m.group(1)
    # Fallback: strip the leading R_XXXX_ prefix
    m2 = re.match(r"R_\w+_(.*)", name)
    if m2:
        return m2.group(1)
    return name


def find_export_dirs(base: Path) -> list[Path]:
    """
    Find all Instagram export root directories.
    An export root contains either start_here.html or
    a your_instagram_activity subdirectory.
    """
    candidates = []
    for child in sorted(base.iterdir()):
        if not child.is_dir():
            continue
        if (child / "start_here.html").exists() or (child / "your_instagram_activity").is_dir():
            candidates.append(child)
    return candidates


def parse_timestamps(html_path: Path) -> list[datetime]:
    """Extract all timestamps from an Instagram HTML export file."""
    try:
        text = html_path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return []
    soup = BeautifulSoup(text, "lxml")
    timestamps: list[datetime] = []
    for string in soup.stripped_strings:
        for match in TS_PATTERN.finditer(string):
            try:
                dt = datetime.strptime(match.group(1), TS_FORMAT)
                if TS_MIN <= dt <= TS_MAX:
                    timestamps.append(dt)
            except ValueError:
                pass
    return timestamps


def resolve_path(export_dir: Path, candidates: list[str]) -> Path | None:
    """Return the first candidate path that exists."""
    for rel in candidates:
        p = export_dir / rel
        if p.exists():
            return p
    return None


# ---------------------------------------------------------------------------
# Main analysis
# ---------------------------------------------------------------------------


def analyze(base_dir: Path) -> pd.DataFrame:
    export_dirs = find_export_dirs(base_dir)
    if not export_dirs:
        sys.exit(f"No Instagram exports found under {base_dir}")

    print(f"Found {len(export_dirs)} export(s):")
    for d in export_dirs:
        print(f"  {d.name}")
    print()

    rows = []
    for export_dir in export_dirs:
        username = extract_username(export_dir)
        for label, candidates in DATA_TYPES:
            html_path = resolve_path(export_dir, candidates)
            if html_path is None:
                rows.append({
                    "User": username,
                    "Data Type": label,
                    "Earliest": pd.NaT,
                    "Latest": pd.NaT,
                    "Count": 0,
                    "Span (days)": None,
                    "Available": False,
                })
                continue

            timestamps = parse_timestamps(html_path)
            if not timestamps:
                rows.append({
                    "User": username,
                    "Data Type": label,
                    "Earliest": pd.NaT,
                    "Latest": pd.NaT,
                    "Count": 0,
                    "Span (days)": None,
                    "Available": True,  # file exists but no timestamps
                })
                continue

            earliest = min(timestamps)
            latest = max(timestamps)
            span = (latest - earliest).days
            rows.append({
                "User": username,
                "Data Type": label,
                "Earliest": pd.Timestamp(earliest),
                "Latest": pd.Timestamp(latest),
                "Count": len(timestamps),
                "Span (days)": span,
                "Available": True,
            })
            print(
                f"  [{username}] {label}: {earliest.strftime('%Y-%m-%d')} → "
                f"{latest.strftime('%Y-%m-%d')}  ({len(timestamps)} entries)"
            )

    df = pd.DataFrame(rows)
    return df


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------


def aggregate(df: pd.DataFrame) -> pd.DataFrame:
    """
    Collapse per-user rows into one row per Data Type.
    Averages are computed only over users that have valid data (Earliest notna).
    Dates are averaged as ordinal numbers then converted back to Timestamps.
    """
    rows = []
    # Preserve the order defined in DATA_TYPES
    dtype_order = [label for label, _ in DATA_TYPES]

    total_users = df["User"].nunique()

    for dtype in dtype_order:
        subset = df[df["Data Type"] == dtype]
        with_data = subset[subset["Earliest"].notna()]

        n = len(with_data)
        if n == 0:
            rows.append({
                "Data Type": dtype,
                "Avg Earliest": pd.NaT,
                "Avg Latest": pd.NaT,
                "Avg Count": None,
                "Avg Span (days)": None,
                "Users with Data": 0,
                "Total Users": total_users,
            })
            continue

        avg_earliest = datetime.fromordinal(int(with_data["Earliest"].apply(lambda t: t.toordinal()).mean()))
        avg_latest = datetime.fromordinal(int(with_data["Latest"].apply(lambda t: t.toordinal()).mean()))

        rows.append({
            "Data Type": dtype,
            "Avg Earliest": pd.Timestamp(avg_earliest),
            "Avg Latest": pd.Timestamp(avg_latest),
            "Avg Count": round(with_data["Count"].mean(), 1),
            "Avg Span (days)": round(with_data["Span (days)"].mean(), 1),
            "Users with Data": n,
            "Total Users": total_users,
        })

    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Visualizations
# ---------------------------------------------------------------------------

BAR_COLOR = "#4C72B0"
SPAN_COLOR = "#DD8452"


def plot_gantt(agg: pd.DataFrame, output_path: Path) -> None:
    """
    Aggregated Gantt chart: one bar per Data Type showing avg earliest → avg latest.
    A thin error-whisker is omitted for simplicity; the bar center label shows avg span.
    """
    plot_df = agg[agg["Avg Earliest"].notna()].copy()
    if plot_df.empty:
        print("No date ranges to plot.")
        return

    fig_height = max(5, len(plot_df) * 0.55)
    fig, ax = plt.subplots(figsize=(13, fig_height))

    for y, (_, row) in enumerate(plot_df.iterrows()):
        start = mdates.date2num(row["Avg Earliest"].to_pydatetime())
        end = mdates.date2num(row["Avg Latest"].to_pydatetime())
        width = max(end - start, 1)
        ax.barh(y, width, left=start, height=0.6, color=BAR_COLOR, alpha=0.82,
                edgecolor="white", linewidth=0.5)
        # annotate with avg span
        span = row["Avg Span (days)"]
        n = row["Users with Data"]
        label = f"{int(span)}d  (n={n})" if pd.notna(span) else f"(n={n})"
        ax.text(end + 5, y, label, va="center", fontsize=7.5, color="#333")

    ax.set_yticks(range(len(plot_df)))
    ax.set_yticklabels(plot_df["Data Type"].tolist(), fontsize=9)
    ax.invert_yaxis()

    ax.xaxis_date()
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    plt.xticks(rotation=35, ha="right", fontsize=8)

    ax.set_xlabel("Date (averages across users with data)", fontsize=10)
    ax.set_title("Average Data Availability Range by Type\n(bar = avg earliest → avg latest; n = users contributing)", fontsize=11, pad=10)
    ax.grid(axis="x", linestyle="--", alpha=0.35)
    plt.tight_layout()
    fig.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"\nGantt chart saved → {output_path}")


def plot_span_bars(agg: pd.DataFrame, output_path: Path) -> None:
    """
    Horizontal bar chart: avg span in days per data type,
    annotated with number of users contributing.
    """
    plot_df = agg[agg["Avg Span (days)"].notna()].copy()
    if plot_df.empty:
        print("No span data to plot.")
        return

    plot_df = plot_df.sort_values("Avg Span (days)", ascending=True)

    fig_height = max(5, len(plot_df) * 0.55)
    fig, ax = plt.subplots(figsize=(11, fig_height))

    bars = ax.barh(range(len(plot_df)), plot_df["Avg Span (days)"],
                   color=SPAN_COLOR, alpha=0.85, edgecolor="white", linewidth=0.5)

    for y, (_, row) in enumerate(plot_df.iterrows()):
        span = row["Avg Span (days)"]
        n = row["Users with Data"]
        ax.text(span + 10, y, f"{int(span)} days  (n={n})",
                va="center", fontsize=7.5, color="#333")

    ax.set_yticks(range(len(plot_df)))
    ax.set_yticklabels(plot_df["Data Type"].tolist(), fontsize=9)
    ax.set_xlabel("Average span (days)", fontsize=10)
    ax.set_title("Average Data Coverage Span by Type\n(only users with available data counted)", fontsize=11, pad=10)
    ax.grid(axis="x", linestyle="--", alpha=0.35)
    plt.tight_layout()
    fig.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Span bar chart saved → {output_path}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    print("=" * 60)
    print("Instagram Export Analyzer")
    print("=" * 60)

    df = analyze(BASE_DIR)
    agg = aggregate(df)

    # Save aggregated table
    csv_path = BASE_DIR / "instagram_data_availability.csv"
    agg_display = agg.copy()
    agg_display["Avg Earliest"] = agg_display["Avg Earliest"].dt.strftime("%Y-%m-%d").fillna("")
    agg_display["Avg Latest"] = agg_display["Avg Latest"].dt.strftime("%Y-%m-%d").fillna("")
    agg_display.to_csv(csv_path, index=False)
    print(f"\nAggregated table saved → {csv_path}")

    # Pretty-print to console
    print("\n--- Aggregated Summary (averages over users with data) ---")
    with pd.option_context("display.max_rows", None, "display.max_columns", None,
                           "display.width", 130):
        print(agg_display.to_string(index=False))

    # Charts
    plot_gantt(agg, BASE_DIR / "instagram_gantt.png")
    plot_span_bars(agg, BASE_DIR / "instagram_span_bars.png")

    # Following count statistics
    print_following_stats(df)

    # Save per-user following lists
    save_following_handles(BASE_DIR)


def save_following_handles(base_dir: Path) -> None:
    """Extract every followed handle from each user's following.html and save to CSV."""
    export_dirs = find_export_dirs(base_dir)
    rows = []
    for export_dir in export_dirs:
        username = extract_username(export_dir)
        html_path = resolve_path(export_dir, ["connections/followers_and_following/following.html"])
        if html_path is None:
            continue
        try:
            text = html_path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        soup = BeautifulSoup(text, "lxml")
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if "instagram.com/_u/" in href:
                handle = href.rstrip("/").rsplit("/", 1)[-1]
                rows.append({"User": username, "Following Handle": handle})

    if not rows:
        print("\nNo following handles found.")
        return

    out_path = base_dir / "instagram_following_handles.csv"
    pd.DataFrame(rows).to_csv(out_path, index=False)
    print(f"\nFollowing handles saved → {out_path}  ({len(rows)} rows)")


def print_following_stats(df: pd.DataFrame) -> None:
    """Print mean / median / std-dev of the number of accounts each user follows."""
    import numpy as np

    following = df[(df["Data Type"] == "Following") & (df["Count"] > 0)]["Count"]

    print("\n--- Following count statistics (users with data only) ---")
    if following.empty:
        print("  No following data found.")
        return

    print(f"  Users with following data : {len(following)}")
    print(f"  Mean                      : {following.mean():.1f}")
    print(f"  Median                    : {following.median():.1f}")
    print(f"  Std dev                   : {following.std(ddof=1):.1f}")
    print(f"  Min                       : {following.min()}")
    print(f"  Max                       : {following.max()}")


if __name__ == "__main__":
    main()
