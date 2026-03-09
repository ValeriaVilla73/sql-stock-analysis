# SQL Stock Analysis Dashboard

Loads 5 years of S&P 500 stock data into a SQLite database, runs SQL queries to surface top performers, trading volume, and volatility, then generates a self-contained interactive HTML dashboard.

## What it does

1. **Ingests** `all_stocks_5yr.csv` (619,040 rows, 505 tickers) into a local SQLite database.
2. **Queries** the database with three SQL analyses:
   - **Top 10 best performers** — percentage gain from each stock's first to last recorded close price.
   - **Average daily volume** — mean, max, and min trading volume per ticker.
   - **Most volatile stocks** — average intraday range (`(high − low) / close × 100%`) per ticker.
3. **Renders** `dashboard.html` — a fully self-contained interactive dashboard with five Plotly charts and summary tables. No server required; open it directly in any browser.

## Dashboard contents

| Section | Chart type | Description |
|---|---|---|
| Top 10 performers | Horizontal bar | 5-year % gain with start/end prices on hover |
| Most volatile stocks | Horizontal bar | Avg intraday range % of close |
| Top 20 by avg volume | Horizontal bar | Daily volume in millions |
| Volume range | Scatter + error bars | Min / avg / max volume for the top 10 performers |
| Annual returns | Heatmap | Year-by-year return for the 20 most-traded tickers |

## Technologies

| Tool | Role |
|---|---|
| **Python 3** | Script runtime |
| **pandas** | CSV parsing and DataFrame handling |
| **SQLite** (`sqlite3`) | Embedded SQL database — no server setup needed |
| **Plotly** | Interactive chart generation |
| **HTML / CSS** | Dashboard layout and dark theme |

## Project structure

```
sql-stock-analysis/
├── all_stocks_5yr.csv   # Source data (not included — see below)
├── analyze_stocks.py    # Main script
├── stocks.db            # Generated SQLite database (created on first run)
└── dashboard.html       # Generated dashboard (created on first run)
```

## Getting the data

The dataset is the [S&P 500 stock data](https://www.kaggle.com/datasets/camnugent/sandp500) from Kaggle.
Download `all_stocks_5yr.csv` and place it in the project root before running.

## Setup

**Install dependencies:**

```bash
pip install pandas plotly
```

## Usage

Run the script from the project root:

```bash
python3 analyze_stocks.py
```

The script prints results to the terminal and writes `dashboard.html` and `stocks.db` to the current directory.

**Open the dashboard:**

```bash
# Linux
xdg-open dashboard.html

# macOS
open dashboard.html

# Windows
start dashboard.html
```

Or just open `dashboard.html` in any browser directly.

## Sample output

```
Loading CSV into SQLite...
  Loaded 619,040 rows | 505 unique tickers
Running SQL queries...

── Top 10 Best Performers ──────────────────────────────
ticker  start_price  end_price  pct_gain
  NVDA        12.37     228.80   1749.64
  NFLX        25.85     264.56    923.33
  ALGN        32.73     234.33    615.95
    EA        17.37     123.05    608.41
   STZ        31.85     214.15    572.37
  ...

── Top 10 Most Volatile ────────────────────────────────
ticker  avg_intraday_range_pct
   CHK                  4.7054
   AMD                  4.1411
  INCY                  4.1123
  ...

Done! Open dashboard.html in your browser.
```

## Screenshots
![Dashboard 1](sql_stock_screenshot_1.png)
![Dashboard 2](sql_stock_screenshot_2.png)
![Dashboard 3](sql_stock_screenshot_3.png)
![Dashboard 4](sql_stock_screenshot_4.png)
