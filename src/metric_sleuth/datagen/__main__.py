"""命令行入口：uv run python -m metric_sleuth.datagen"""
from metric_sleuth.datagen.reference import category_rows, channel_rows, province_rows
from metric_sleuth.datagen.writer import write_all
from metric_sleuth.db import get_seed_engine


def main() -> None:
    row_lists = [province_rows(), category_rows(), channel_rows()]
    write_all(get_seed_engine(), row_lists)
    for rows in row_lists:
        if rows:
            print(f"{rows[0].__tablename__}: {len(rows)} 行")


if __name__ == "__main__":
    main()
