"""Unit test for ``harness_graphs.sample_database``.

Contract under test
-------------------
``create_sample_database`` creates the 8 products and 48 sales, and refuses an existing file.
The eval suite's expected facts depend on these exact rows, so the test also pins the units
per region and the revenue per month and per category.

The database is a real SQLite file under ``tmp_path``.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from harness_graphs.sample_database import create_sample_database


def test_the_sample_database_holds_the_fixed_rows(tmp_path: Path) -> None:
    path = tmp_path / "sales.sqlite"

    create_sample_database(path)
    with pytest.raises(FileExistsError):
        create_sample_database(path)

    with closing(sqlite3.connect(path)) as connection:
        products = connection.execute("SELECT * FROM products ORDER BY id").fetchall()
        sale_count = connection.execute("SELECT count(*) FROM sales").fetchone()
        revenue_by_month, revenue_by_category = (
            connection.execute(
                f"SELECT {group}, sum(quantity * unit_price) FROM sales "
                f"JOIN products ON products.id = product_id GROUP BY {group} ORDER BY {group}"
            ).fetchall()
            for group in ("sale_date", "category")
        )
        units_by_region = connection.execute(
            "SELECT region, sum(quantity) FROM sales GROUP BY region ORDER BY region"
        ).fetchall()

    assert products == [
        (1, "Desk Lamp", "lighting", 24.0),
        (2, "Floor Lamp", "lighting", 59.0),
        (3, "Office Chair", "furniture", 149.0),
        (4, "Standing Desk", "furniture", 399.0),
        (5, "Notebook", "stationery", 3.5),
        (6, "Gel Pen", "stationery", 1.5),
        (7, "Monitor", "electronics", 189.0),
        (8, "Keyboard", "electronics", 49.0),
    ]
    assert sale_count == (48,)
    assert revenue_by_month == [("2026-01-15", 28884.5), ("2026-02-15", 34934.5)]
    assert revenue_by_category == [
        ("electronics", 16492.0),
        ("furniture", 41418.0),
        ("lighting", 5661.0),
        ("stationery", 248.0),
    ]
    assert units_by_region == [("east", 156), ("north", 160), ("south", 188)]
