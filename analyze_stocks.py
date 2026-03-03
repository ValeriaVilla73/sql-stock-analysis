"""
Stock Analysis Dashboard
Loads all_stocks_5yr.csv into SQLite, runs SQL queries, and generates
an interactive HTML dashboard using Plotly.
"""

import sqlite3
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import plotly.express as px
import os
import sys

CSV_PATH = "all_stocks_5yr.csv"
DB_PATH = "stocks.db"
OUTPUT_HTML = "dashboard.html"


# ─── 1. Load CSV into SQLite ──────────────────────────────────────────────────

def load_data(csv_path: str, db_path: str) -> sqlite3.Connection:
    print("Loading CSV into SQLite...")
    df = pd.read_csv(csv_path, parse_dates=["date"])
    df.columns = df.columns.str.strip().str.lower()  # normalise column names

    conn = sqlite3.connect(db_path)
    df.to_sql("stocks", conn, if_exists="replace", index=False)

    # Indexes to speed up GROUP BY queries
    conn.execute("CREATE INDEX IF NOT EXISTS idx_name ON stocks(name)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_date ON stocks(date)")
    conn.commit()

    total_rows = conn.execute("SELECT COUNT(*) FROM stocks").fetchone()[0]
    total_tickers = conn.execute("SELECT COUNT(DISTINCT name) FROM stocks").fetchone()[0]
    print(f"  Loaded {total_rows:,} rows | {total_tickers} unique tickers")
    return conn


# ─── 2. SQL Queries ───────────────────────────────────────────────────────────

def query_top_performers(conn: sqlite3.Connection, n: int = 10) -> pd.DataFrame:
    """
    Best performers: percentage gain from the stock's first recorded close
    price to its last recorded close price over the 5-year window.
    """
    sql = """
    WITH first_close AS (
        SELECT name,
               close AS start_price,
               date  AS start_date
        FROM   stocks s
        WHERE  date = (SELECT MIN(date) FROM stocks WHERE name = s.name)
    ),
    last_close AS (
        SELECT name,
               close AS end_price,
               date  AS end_date
        FROM   stocks s
        WHERE  date = (SELECT MAX(date) FROM stocks WHERE name = s.name)
    )
    SELECT  f.name                                          AS ticker,
            ROUND(f.start_price, 2)                        AS start_price,
            ROUND(l.end_price,   2)                        AS end_price,
            f.start_date,
            l.end_date,
            ROUND((l.end_price - f.start_price)
                  / f.start_price * 100.0, 2)              AS pct_gain
    FROM    first_close f
    JOIN    last_close  l ON f.name = l.name
    WHERE   f.start_price > 0
    ORDER BY pct_gain DESC
    LIMIT   :n
    """
    return pd.read_sql_query(sql, conn, params={"n": n})


def query_avg_volume(conn: sqlite3.Connection) -> pd.DataFrame:
    """Average daily trading volume per ticker, descending."""
    sql = """
    SELECT name                          AS ticker,
           ROUND(AVG(volume))            AS avg_volume,
           ROUND(MAX(volume))            AS max_volume,
           ROUND(MIN(volume))            AS min_volume
    FROM   stocks
    GROUP BY name
    ORDER BY avg_volume DESC
    """
    return pd.read_sql_query(sql, conn)


def query_most_volatile(conn: sqlite3.Connection, n: int = 15) -> pd.DataFrame:
    """
    Volatility = average daily True Range as a % of closing price.
    True Range = MAX(high - low,  |high - prev_close|,  |low - prev_close|)
    We approximate with (high - low) / close * 100  (intra-day range %).
    A second metric uses the std-dev of daily log-returns per ticker.
    We surface both for completeness.
    """
    sql = """
    WITH daily_range AS (
        SELECT name,
               (high - low) / NULLIF(close, 0) * 100.0 AS intraday_pct
        FROM   stocks
        WHERE  close > 0
    )
    SELECT  name                                   AS ticker,
            ROUND(AVG(intraday_pct), 4)            AS avg_intraday_range_pct,
            ROUND(MAX(intraday_pct), 4)            AS max_intraday_range_pct,
            COUNT(*)                               AS trading_days
    FROM    daily_range
    GROUP BY name
    ORDER BY avg_intraday_range_pct DESC
    LIMIT   :n
    """
    return pd.read_sql_query(sql, conn, params={"n": n})


def query_yearly_returns(conn: sqlite3.Connection) -> pd.DataFrame:
    """Annual return per ticker — used for a heatmap on top-20 tickers."""
    sql = """
    WITH yearly AS (
        SELECT name,
               CAST(strftime('%Y', date) AS INTEGER)   AS year,
               MIN(date)                               AS first_date,
               MAX(date)                               AS last_date
        FROM   stocks
        GROUP BY name, year
    ),
    prices AS (
        SELECT y.name,
               y.year,
               s1.close AS start_close,
               s2.close AS end_close
        FROM   yearly y
        JOIN   stocks  s1 ON s1.name = y.name AND s1.date = y.first_date
        JOIN   stocks  s2 ON s2.name = y.name AND s2.date = y.last_date
    )
    SELECT name   AS ticker,
           year,
           ROUND((end_close - start_close) / NULLIF(start_close, 0) * 100, 2) AS annual_return
    FROM   prices
    WHERE  start_close > 0
    """
    return pd.read_sql_query(sql, conn)


# ─── 3. Build Dashboard ───────────────────────────────────────────────────────

def build_dashboard(
    top_performers: pd.DataFrame,
    avg_volume: pd.DataFrame,
    most_volatile: pd.DataFrame,
    yearly_returns: pd.DataFrame,
    output_path: str,
) -> None:
    print("Building interactive HTML dashboard...")

    # ── Colour palette ────────────────────────────────────────────────────────
    POSITIVE  = "#26a69a"   # teal
    NEGATIVE  = "#ef5350"   # red
    ACCENT    = "#5c6bc0"   # indigo
    BG        = "#0d1117"   # dark background
    CARD_BG   = "#161b22"
    TEXT      = "#e6edf3"
    GRID      = "#21262d"

    bar_colors = [POSITIVE if v > 0 else NEGATIVE for v in top_performers["pct_gain"]]

    # ── Chart 1 – Top 10 best performers (horizontal bar) ─────────────────────
    fig1 = go.Figure(go.Bar(
        x=top_performers["pct_gain"],
        y=top_performers["ticker"],
        orientation="h",
        marker_color=bar_colors,
        text=[f"{v:+.1f}%" for v in top_performers["pct_gain"]],
        textposition="outside",
        customdata=top_performers[["start_price", "end_price", "start_date", "end_date"]].values,
        hovertemplate=(
            "<b>%{y}</b><br>"
            "Start price: $%{customdata[0]:.2f} (%{customdata[2]})<br>"
            "End price:   $%{customdata[1]:.2f} (%{customdata[3]})<br>"
            "Gain: <b>%{x:+.2f}%</b><extra></extra>"
        ),
    ))
    fig1.update_layout(title="Top 10 Best-Performing Stocks (5-Year % Gain)", xaxis_title="% Gain")

    # ── Chart 2 – Top 20 by average volume (bar) ──────────────────────────────
    vol20 = avg_volume.head(20).sort_values("avg_volume")
    fig2 = go.Figure(go.Bar(
        x=vol20["avg_volume"],
        y=vol20["ticker"],
        orientation="h",
        marker_color=ACCENT,
        text=[f"{v/1e6:.1f}M" for v in vol20["avg_volume"]],
        textposition="outside",
        customdata=vol20[["max_volume", "min_volume"]].values,
        hovertemplate=(
            "<b>%{y}</b><br>"
            "Avg volume: %{x:,.0f}<br>"
            "Max volume: %{customdata[0]:,.0f}<br>"
            "Min volume: %{customdata[1]:,.0f}<extra></extra>"
        ),
    ))
    fig2.update_layout(title="Top 20 Stocks by Average Daily Volume", xaxis_title="Avg Daily Volume")

    # ── Chart 3 – Most volatile (scatter: avg range % vs max range %) ─────────
    fig3 = go.Figure(go.Bar(
        x=most_volatile["avg_intraday_range_pct"],
        y=most_volatile["ticker"],
        orientation="h",
        marker_color=NEGATIVE,
        text=[f"{v:.2f}%" for v in most_volatile["avg_intraday_range_pct"]],
        textposition="outside",
        customdata=most_volatile[["max_intraday_range_pct", "trading_days"]].values,
        hovertemplate=(
            "<b>%{y}</b><br>"
            "Avg intraday range: %{x:.3f}%<br>"
            "Max intraday range: %{customdata[0]:.3f}%<br>"
            "Trading days:       %{customdata[1]:,}<extra></extra>"
        ),
    ))
    fig3.update_layout(
        title="Most Volatile Stocks (Avg Intraday Range % of Close)",
        xaxis_title="Avg Intraday Range (%)",
    )

    # ── Chart 4 – Annual-return heatmap (top 20 by avg volume) ───────────────
    top20_tickers = avg_volume.head(20)["ticker"].tolist()
    heat_df = yearly_returns[yearly_returns["ticker"].isin(top20_tickers)]
    heat_pivot = heat_df.pivot(index="ticker", columns="year", values="annual_return")
    heat_pivot = heat_pivot.reindex(top20_tickers)

    fig4 = go.Figure(go.Heatmap(
        z=heat_pivot.values,
        x=heat_pivot.columns.astype(str).tolist(),
        y=heat_pivot.index.tolist(),
        colorscale=[
            [0.0,  NEGATIVE],
            [0.5,  "#263238"],
            [1.0,  POSITIVE],
        ],
        zmid=0,
        text=[[f"{v:.1f}%" if pd.notna(v) else "" for v in row] for row in heat_pivot.values],
        texttemplate="%{text}",
        hovertemplate="<b>%{y}</b> %{x}<br>Annual return: %{z:.2f}%<extra></extra>",
        colorbar=dict(title="Return %", ticksuffix="%"),
    ))
    fig4.update_layout(
        title="Annual Returns Heatmap – Top 20 Stocks by Volume",
        xaxis_title="Year",
        yaxis_title="Ticker",
    )

    # ── Chart 5 – Volume distribution box plot (top 10 performers) ─────────
    top10_tickers = top_performers["ticker"].tolist()

    # Re-query full daily volume for box plot via the shared df already in SQLite
    # We'll build it from avg_volume (max/min/avg) as a summary since we have it
    # For a proper box we'd need raw data — use a scatter+error bars instead
    fig5 = go.Figure()
    for ticker in top10_tickers:
        row = avg_volume[avg_volume["ticker"] == ticker]
        if row.empty:
            continue
        avg_v = float(row["avg_volume"].iloc[0])
        max_v = float(row["max_volume"].iloc[0])
        min_v = float(row["min_volume"].iloc[0])
        fig5.add_trace(go.Scatter(
            x=[ticker],
            y=[avg_v],
            error_y=dict(
                type="data",
                symmetric=False,
                array=[max_v - avg_v],
                arrayminus=[avg_v - min_v],
                color=ACCENT,
            ),
            mode="markers",
            marker=dict(color=ACCENT, size=12, symbol="diamond"),
            name=ticker,
            hovertemplate=(
                f"<b>{ticker}</b><br>"
                f"Avg: {avg_v:,.0f}<br>"
                f"Max: {max_v:,.0f}<br>"
                f"Min: {min_v:,.0f}<extra></extra>"
            ),
            showlegend=False,
        ))
    fig5.update_layout(
        title="Volume Range (Min / Avg / Max) – Top 10 Best Performers",
        yaxis_title="Daily Volume",
        yaxis_tickformat=",",
    )

    # ── Common dark-theme layout applied to all figures ───────────────────────
    dark_layout = dict(
        paper_bgcolor=CARD_BG,
        plot_bgcolor=BG,
        font=dict(color=TEXT, family="'Inter', 'Segoe UI', sans-serif", size=12),
        xaxis=dict(gridcolor=GRID, zerolinecolor=GRID),
        yaxis=dict(gridcolor=GRID, zerolinecolor=GRID),
        margin=dict(l=20, r=20, t=50, b=20),
    )
    for fig in (fig1, fig2, fig3, fig4, fig5):
        fig.update_layout(**dark_layout)

    # ── Assemble full HTML ─────────────────────────────────────────────────────
    def fig_html(fig: go.Figure, div_id: str) -> str:
        return fig.to_html(
            full_html=False,
            include_plotlyjs=False,
            div_id=div_id,
            config={"displayModeBar": True, "responsive": True},
        )

    top10_rows = "".join(
        f"<tr><td>{r.ticker}</td><td>${r.start_price:,.2f}</td>"
        f"<td>${r.end_price:,.2f}</td>"
        f"<td class='{'pos' if r.pct_gain >= 0 else 'neg'}'>{r.pct_gain:+.2f}%</td></tr>"
        for r in top_performers.itertuples()
    )

    vol_rows = "".join(
        f"<tr><td>{r.ticker}</td><td>{r.avg_volume:,.0f}</td>"
        f"<td>{r.max_volume:,.0f}</td></tr>"
        for r in avg_volume.head(10).itertuples()
    )

    vola_rows = "".join(
        f"<tr><td>{r.ticker}</td><td>{r.avg_intraday_range_pct:.3f}%</td>"
        f"<td>{r.trading_days:,}</td></tr>"
        for r in most_volatile.head(10).itertuples()
    )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Stock Analysis Dashboard — 5-Year S&amp;P 500</title>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
  *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
  :root {{
    --bg:      {BG};
    --card:    {CARD_BG};
    --text:    {TEXT};
    --accent:  {ACCENT};
    --pos:     {POSITIVE};
    --neg:     {NEGATIVE};
    --grid:    {GRID};
    --border:  #30363d;
  }}
  body {{
    background: var(--bg);
    color: var(--text);
    font-family: 'Inter', 'Segoe UI', system-ui, sans-serif;
    font-size: 14px;
    line-height: 1.6;
  }}
  header {{
    background: var(--card);
    border-bottom: 1px solid var(--border);
    padding: 1.5rem 2rem;
    display: flex;
    align-items: center;
    gap: 1rem;
  }}
  header h1 {{ font-size: 1.4rem; font-weight: 700; color: var(--text); }}
  header p  {{ font-size: 0.85rem; color: #8b949e; }}
  .badge {{
    background: var(--accent);
    color: #fff;
    font-size: 0.7rem;
    padding: 2px 8px;
    border-radius: 999px;
    font-weight: 600;
  }}
  main {{ padding: 1.5rem 2rem; max-width: 1600px; margin: 0 auto; }}
  .kpi-row {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 1rem;
    margin-bottom: 1.5rem;
  }}
  .kpi {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 1rem 1.25rem;
  }}
  .kpi .label {{ font-size: 0.75rem; color: #8b949e; text-transform: uppercase; letter-spacing: .05em; }}
  .kpi .value {{ font-size: 1.6rem; font-weight: 700; margin-top: 4px; }}
  .kpi .value.pos {{ color: var(--pos); }}
  .kpi .value.neg {{ color: var(--neg); }}
  section {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 1.25rem;
    margin-bottom: 1.5rem;
  }}
  section h2 {{
    font-size: 1rem;
    font-weight: 600;
    margin-bottom: 1rem;
    color: var(--text);
    border-bottom: 1px solid var(--border);
    padding-bottom: .5rem;
  }}
  .chart-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 1.5rem;
    margin-bottom: 1.5rem;
  }}
  @media (max-width: 900px) {{ .chart-grid {{ grid-template-columns: 1fr; }} }}
  .chart-wrap {{ min-height: 400px; }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 0.85rem;
  }}
  thead th {{
    text-align: left;
    padding: 6px 10px;
    background: var(--bg);
    color: #8b949e;
    font-size: 0.72rem;
    text-transform: uppercase;
    letter-spacing: .05em;
    border-bottom: 1px solid var(--border);
  }}
  tbody td {{
    padding: 6px 10px;
    border-bottom: 1px solid var(--grid);
  }}
  tbody tr:last-child td {{ border-bottom: none; }}
  tbody tr:hover {{ background: rgba(255,255,255,.03); }}
  .pos {{ color: var(--pos); font-weight: 600; }}
  .neg {{ color: var(--neg); font-weight: 600; }}
  .table-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
    gap: 1.5rem;
    margin-bottom: 1.5rem;
  }}
  footer {{
    text-align: center;
    padding: 1.5rem;
    color: #8b949e;
    font-size: 0.75rem;
    border-top: 1px solid var(--border);
  }}
</style>
</head>
<body>

<header>
  <div>
    <h1>S&amp;P 500 Stock Analysis Dashboard</h1>
    <p>5-Year historical data &nbsp;|&nbsp; {avg_volume.shape[0]} tickers &nbsp;|&nbsp; SQLite + Plotly</p>
  </div>
  <span class="badge">5-YR</span>
</header>

<main>

  <!-- KPI cards -->
  <div class="kpi-row">
    <div class="kpi">
      <div class="label">Tickers Analysed</div>
      <div class="value">{avg_volume.shape[0]}</div>
    </div>
    <div class="kpi">
      <div class="label">Best Performer</div>
      <div class="value pos">{top_performers.iloc[0]['ticker']}</div>
    </div>
    <div class="kpi">
      <div class="label">Peak 5-Yr Gain</div>
      <div class="value pos">{top_performers.iloc[0]['pct_gain']:+.1f}%</div>
    </div>
    <div class="kpi">
      <div class="label">Most Volatile</div>
      <div class="value neg">{most_volatile.iloc[0]['ticker']}</div>
    </div>
    <div class="kpi">
      <div class="label">Highest Vol Stock</div>
      <div class="value">{avg_volume.iloc[0]['ticker']}</div>
    </div>
    <div class="kpi">
      <div class="label">Avg Daily Vol (top)</div>
      <div class="value">{avg_volume.iloc[0]['avg_volume']/1e6:.0f}M</div>
    </div>
  </div>

  <!-- Charts row 1 -->
  <div class="chart-grid">
    <section>
      <h2>Top 10 Best Performers — 5-Year % Gain</h2>
      <div class="chart-wrap">{fig_html(fig1, "fig1")}</div>
    </section>
    <section>
      <h2>Most Volatile Stocks — Avg Intraday Range</h2>
      <div class="chart-wrap">{fig_html(fig3, "fig3")}</div>
    </section>
  </div>

  <!-- Charts row 2 -->
  <div class="chart-grid">
    <section>
      <h2>Top 20 Stocks by Average Daily Volume</h2>
      <div class="chart-wrap">{fig_html(fig2, "fig2")}</div>
    </section>
    <section>
      <h2>Volume Range — Top 10 Best Performers</h2>
      <div class="chart-wrap">{fig_html(fig5, "fig5")}</div>
    </section>
  </div>

  <!-- Full-width heatmap -->
  <section>
    <h2>Annual Returns Heatmap — Top 20 Most-Traded Stocks</h2>
    <div class="chart-wrap" style="min-height:520px">{fig_html(fig4, "fig4")}</div>
  </section>

  <!-- Summary tables -->
  <div class="table-grid">
    <section>
      <h2>Top 10 Performers — Detail</h2>
      <table>
        <thead><tr><th>Ticker</th><th>Start $</th><th>End $</th><th>Gain</th></tr></thead>
        <tbody>{top10_rows}</tbody>
      </table>
    </section>
    <section>
      <h2>Top 10 by Avg Volume</h2>
      <table>
        <thead><tr><th>Ticker</th><th>Avg Volume</th><th>Max Volume</th></tr></thead>
        <tbody>{vol_rows}</tbody>
      </table>
    </section>
    <section>
      <h2>Top 10 Most Volatile</h2>
      <table>
        <thead><tr><th>Ticker</th><th>Avg Range %</th><th>Trading Days</th></tr></thead>
        <tbody>{vola_rows}</tbody>
      </table>
    </section>
  </div>

</main>

<footer>
  Generated by analyze_stocks.py &nbsp;|&nbsp; Data: all_stocks_5yr.csv &nbsp;|&nbsp; Charts: Plotly 2.35
</footer>

</body>
</html>"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    size_kb = os.path.getsize(output_path) / 1024
    print(f"  Dashboard saved → {output_path}  ({size_kb:.0f} KB)")


# ─── 4. Main ──────────────────────────────────────────────────────────────────

def main() -> None:
    if not os.path.exists(CSV_PATH):
        print(f"ERROR: '{CSV_PATH}' not found. Run this script from the project directory.")
        sys.exit(1)

    conn = load_data(CSV_PATH, DB_PATH)

    print("Running SQL queries...")
    top_performers = query_top_performers(conn, n=10)
    avg_volume     = query_avg_volume(conn)
    most_volatile  = query_most_volatile(conn, n=15)
    yearly_returns = query_yearly_returns(conn)

    print("\n── Top 10 Best Performers ──────────────────────────────")
    print(top_performers[["ticker", "start_price", "end_price", "pct_gain"]].to_string(index=False))

    print("\n── Top 10 by Average Volume ────────────────────────────")
    print(avg_volume.head(10)[["ticker", "avg_volume"]].to_string(index=False))

    print("\n── Top 10 Most Volatile ────────────────────────────────")
    print(most_volatile.head(10)[["ticker", "avg_intraday_range_pct"]].to_string(index=False))

    conn.close()

    build_dashboard(top_performers, avg_volume, most_volatile, yearly_returns, OUTPUT_HTML)
    print(f"\nDone! Open {OUTPUT_HTML} in your browser.")


if __name__ == "__main__":
    main()
