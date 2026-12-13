"""
Assignment 4: PostgreSQL + MongoDB sales transaction application.

Install:
    python -m pip install "psycopg[binary]" pymongo

Run:
    python assignment4.py

The CSV file must be in the same directory as this script, or set CSV_FILE
to its full path. Database connection settings can be overridden with
environment variables (see DB_CONFIG below).
"""

import csv
import os
import re
import sys
from pathlib import Path

import psycopg
from psycopg import sql
from pymongo import MongoClient
from pymongo.errors import PyMongoError


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
CSV_FILE = Path(os.getenv("CSV_FILE", BASE_DIR / "Sales_transactions_2022_2025.csv"))

POSTGRES_CONFIG = {
    "host": os.getenv("PGHOST", "localhost"),
    "port": os.getenv("PGPORT", "5432"),
    "dbname": os.getenv("PGDATABASE", "assignment_4"),
    "user": os.getenv("PGUSER", "postgres"),
    "password": os.getenv("PGPASSWORD", "jesse"),
}

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DATABASE = os.getenv("MONGO_DATABASE", "assignment_4")
MONGO_COLLECTION = os.getenv("MONGO_COLLECTION", "transactions")

SQL_TABLE = "sales_transactions_assignment4"

# CSV values are stored as text in both databases. This keeps values
# consistent between PostgreSQL and MongoDB and allows every CSV column
# to be edited without changing the database schema.
pg_connection = None
mongo_client = None
mongo_collection = None
CSV_COLUMNS = []


# ---------------------------------------------------------------------------
# Database connections and setup
# ---------------------------------------------------------------------------

def connect_databases():
    """Connect to PostgreSQL and MongoDB and create the SQL table if needed."""
    global pg_connection, mongo_client, mongo_collection, CSV_COLUMNS

    if not CSV_FILE.exists():
        raise FileNotFoundError(
            f"CSV file not found: {CSV_FILE}\n"
            "Place Sales_transactions_2022_2025.csv beside this script "
            "or set the CSV_FILE environment variable."
        )

    with CSV_FILE.open("r", newline="", encoding="utf-8-sig") as csv_file:
        reader = csv.DictReader(csv_file)
        CSV_COLUMNS = reader.fieldnames or []

    if not CSV_COLUMNS or "Transaction_ID" not in CSV_COLUMNS:
        raise ValueError("The CSV file must contain a Transaction_ID column.")

    pg_connection = psycopg.connect(**POSTGRES_CONFIG)
    mongo_client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
    mongo_client.admin.command("ping")
    mongo_collection = mongo_client[MONGO_DATABASE][MONGO_COLLECTION]

    # record_id is an internal unique key based on the CSV row number.
    # Transaction_ID is not unique in the supplied CSV, so it cannot safely
    # be used as the primary key.
    column_definitions = [
        sql.SQL("{} TEXT").format(sql.Identifier(column))
        for column in CSV_COLUMNS
    ]
    create_table = sql.SQL(
        "CREATE TABLE IF NOT EXISTS {} (record_id BIGINT PRIMARY KEY, {})"
    ).format(
        sql.Identifier(SQL_TABLE),
        sql.SQL(", ").join(column_definitions),
    )

    with pg_connection.cursor() as cursor:
        cursor.execute(create_table)
    pg_connection.commit()


def close_databases():
    """Close open database connections."""
    global pg_connection, mongo_client

    if pg_connection is not None:
        pg_connection.close()
        pg_connection = None
    if mongo_client is not None:
        mongo_client.close()
        mongo_client = None


# ---------------------------------------------------------------------------
# CSV import and initial distribution
# ---------------------------------------------------------------------------

def initialize_databases():
    """
    Import the CSV and distribute its rows:
      first third  -> MongoDB only
      second third -> PostgreSQL only
      final third  -> both databases

    record_id is generated from the row position, because Transaction_ID
    occurs more than once in the supplied CSV.
    """
    if not CSV_FILE.exists():
        raise FileNotFoundError(f"CSV file not found: {CSV_FILE}")

    with CSV_FILE.open("r", newline="", encoding="utf-8-sig") as csv_file:
        rows = list(csv.DictReader(csv_file))

    total = len(rows)
    if total == 0:
        print("The CSV file contains no records.")
        return

    # Divide all rows as evenly as possible. Any remainder is assigned to
    # the final group so that every row is imported exactly once or twice.
    first_end = total // 3
    second_end = (2 * total) // 3

    print(f"\nImporting {total:,} CSV rows...")
    print("This will replace the existing assignment_4 transaction data.")
    confirmation = input("Continue? Type YES to confirm: ").strip()
    if confirmation != "YES":
        print("Import cancelled.")
        return

    # Clear both stores so rerunning initialization does not duplicate data.
    with pg_connection.cursor() as cursor:
        cursor.execute(
            sql.SQL("TRUNCATE TABLE {}").format(sql.Identifier(SQL_TABLE))
        )
    pg_connection.commit()
    mongo_collection.delete_many({})

    insert_sql = sql.SQL("INSERT INTO {} (record_id, {}) VALUES ({})").format(
        sql.Identifier(SQL_TABLE),
        sql.SQL(", ").join(map(sql.Identifier, CSV_COLUMNS)),
        sql.SQL(", ").join(
            [sql.Placeholder()] * (len(CSV_COLUMNS) + 1)
        ),
    )

    pg_rows = []
    mongo_rows = []

    for index, row in enumerate(rows, start=1):
        # Normalize missing values to empty strings for both databases.
        clean_row = {
            column: (row.get(column) or "").strip()
            for column in CSV_COLUMNS
        }
        document = {"_id": index, **clean_row}

        if index <= first_end:
            mongo_rows.append(document)
        elif index <= second_end:
            pg_rows.append((index, clean_row))
        else:
            pg_rows.append((index, clean_row))
            mongo_rows.append(document)

    try:
        if pg_rows:
            with pg_connection.cursor() as cursor:
                cursor.executemany(
                    insert_sql,
                    [
                        (record_id, *[row[column] for column in CSV_COLUMNS])
                        for record_id, row in pg_rows
                    ],
                )
            pg_connection.commit()

        if mongo_rows:
            # Insert in batches to avoid an unnecessarily large request.
            for start in range(0, len(mongo_rows), 1000):
                mongo_collection.insert_many(
                    mongo_rows[start:start + 1000],
                    ordered=True,
                )

    except Exception:
        pg_connection.rollback()
        # A failed import may have inserted some MongoDB batches. Clear both
        # stores so the user is not left with a misleading partial import.
        try:
            with pg_connection.cursor() as cursor:
                cursor.execute(
                    sql.SQL("TRUNCATE TABLE {}").format(sql.Identifier(SQL_TABLE))
                )
            pg_connection.commit()
            mongo_collection.delete_many({})
        except Exception:
            pass
        raise

    print("\nImport completed.")
    print(f"Total CSV rows:          {total:,}")
    print(f"MongoDB only:            {first_end:,}")
    print(f"PostgreSQL only:         {second_end - first_end:,}")
    print(f"Stored in both:          {total - second_end:,}")
    print(f"PostgreSQL total:        {len(pg_rows):,}")
    print(f"MongoDB total:           {len(mongo_rows):,}")


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------

def search_postgres(search_term, limit=50):
    """Search all SQL columns for a text fragment."""
    searchable_columns = sql.SQL(", ").join(
        sql.SQL("{}::text").format(sql.Identifier(column))
        for column in CSV_COLUMNS
    )
    query = sql.SQL(
        "SELECT record_id, {} FROM {} "
        "WHERE concat_ws(' ', {}) ILIKE %s "
        "ORDER BY record_id LIMIT %s"
    ).format(
        sql.SQL(", ").join(map(sql.Identifier, CSV_COLUMNS)),
        sql.Identifier(SQL_TABLE),
        searchable_columns,
    )

    with pg_connection.cursor() as cursor:
        cursor.execute(query, (f"%{search_term}%", limit))
        rows = cursor.fetchall()

    return [
        {"record_id": row[0], **dict(zip(CSV_COLUMNS, row[1:]))}
        for row in rows
    ]


def search_mongodb(search_term, limit=50):
    """Search all MongoDB document fields for a text fragment."""
    escaped_term = re.escape(search_term)
    conditions = [
        {column: {"$regex": escaped_term, "$options": "i"}}
        for column in CSV_COLUMNS
    ]
    documents = mongo_collection.find(
        {"$or": conditions},
        {"_id": 1, **{column: 1 for column in CSV_COLUMNS}},
    ).sort("_id", 1).limit(limit)

    return [
        {"record_id": document["_id"], **{
            column: document.get(column, "") for column in CSV_COLUMNS
        }}
        for document in documents
    ]


def search_all(search_term, limit=50):
    """
    Search both databases and merge results by record_id.
    Records present in both databases appear only once in the result.
    """
    pg_results = search_postgres(search_term, limit)
    mongo_results = search_mongodb(search_term, limit)

    merged = {row["record_id"]: row for row in mongo_results}
    merged.update({row["record_id"]: row for row in pg_results})

    # Add a location label so the user can see where each record exists.
    pg_ids = {row["record_id"] for row in pg_results}
    mongo_ids = {row["record_id"] for row in mongo_results}

    results = []
    for record_id, row in merged.items():
        if record_id in pg_ids and record_id in mongo_ids:
            location = "Both"
        elif record_id in pg_ids:
            location = "PostgreSQL"
        else:
            location = "MongoDB"
        results.append({**row, "Stored in": location})

    return sorted(results, key=lambda row: row["record_id"])[:limit]


def print_results(results):
    """Print concise search results and allow a record to be inspected."""
    if not results:
        print("No matching records found.")
        return

    print(f"\nFound {len(results)} record(s):")
    for row in results:
        print(
            f"\nRecord ID: {row['record_id']} | "
            f"Transaction ID: {row.get('Transaction_ID', '')} | "
            f"Stored in: {row.get('Stored in', 'Selected database')}"
        )
        print(
            f"  Customer: {row.get('Customer_Name', '')} | "
            f"Product: {row.get('Product_Name', '')} | "
            f"Sales amount: {row.get('Sales_Amount', '')}"
        )

    if len(results) >= 50:
        print("\nOnly the first 50 matches are displayed.")


def search_menu():
    print("\n--- Search ---")
    print("1) Search all databases")
    print("2) Search PostgreSQL only")
    print("3) Search MongoDB only")
    choice = input("Select database: ").strip()
    term = input("Enter search text: ").strip()

    if not term:
        print("Search text cannot be empty.")
        return

    try:
        if choice == "1":
            results = search_all(term)
        elif choice == "2":
            results = search_postgres(term)
        elif choice == "3":
            results = search_mongodb(term)
        else:
            print("Invalid option.")
            return

        print_results(results)
    except (psycopg.Error, PyMongoError) as error:
        print(f"Search failed: {error}")


# ---------------------------------------------------------------------------
# Record inspection and modification
# ---------------------------------------------------------------------------

def get_record_locations(record_id):
    """Return whether a record exists in PostgreSQL, MongoDB, or both."""
    with pg_connection.cursor() as cursor:
        cursor.execute(
            sql.SQL("SELECT 1 FROM {} WHERE record_id = %s").format(
                sql.Identifier(SQL_TABLE)
            ),
            (record_id,),
        )
        in_postgres = cursor.fetchone() is not None

    in_mongodb = mongo_collection.find_one({"_id": record_id}, {"_id": 1}) is not None
    return in_postgres, in_mongodb


def get_postgres_record(record_id):
    query = sql.SQL("SELECT {} FROM {} WHERE record_id = %s").format(
        sql.SQL(", ").join(map(sql.Identifier, CSV_COLUMNS)),
        sql.Identifier(SQL_TABLE),
    )
    with pg_connection.cursor() as cursor:
        cursor.execute(query, (record_id,))
        row = cursor.fetchone()

    return dict(zip(CSV_COLUMNS, row)) if row else None


def get_mongodb_record(record_id):
    document = mongo_collection.find_one({"_id": record_id})
    if document is None:
        return None
    return {column: document.get(column, "") for column in CSV_COLUMNS}


def show_record():
    try:
        record_id = int(input("Enter record ID: ").strip())
    except ValueError:
        print("Record ID must be a number.")
        return

    in_pg, in_mongo = get_record_locations(record_id)
    if not in_pg and not in_mongo:
        print("Record not found.")
        return

    print(f"\nRecord {record_id} exists in:")
    if in_pg:
        print("- PostgreSQL")
    if in_mongo:
        print("- MongoDB")

    record = get_postgres_record(record_id) if in_pg else get_mongodb_record(record_id)
    for field, value in record.items():
        print(f"{field}: {value}")


def update_postgres(record_id, field, new_value):
    query = sql.SQL("UPDATE {} SET {} = %s WHERE record_id = %s").format(
        sql.Identifier(SQL_TABLE),
        sql.Identifier(field),
    )
    try:
        with pg_connection.cursor() as cursor:
            cursor.execute(query, (new_value, record_id))
        pg_connection.commit()
    except Exception:
        pg_connection.rollback()
        raise


def update_mongodb(record_id, field, new_value):
    result = mongo_collection.update_one(
        {"_id": record_id},
        {"$set": {field: new_value}},
    )
    if result.matched_count != 1:
        raise RuntimeError("MongoDB record disappeared during update.")


def modify_record():
    """
    Synchronous replication protocol:
      1. Find which databases contain the record.
      2. Read and save the old value.
      3. Update every database containing the record.
      4. If one update fails, restore the old value in any database already
         changed (compensating rollback).

    A record stored in only one database is updated only there.
    """
    try:
        record_id = int(input("Enter record ID to modify: ").strip())
    except ValueError:
        print("Record ID must be a number.")
        return

    in_pg, in_mongo = get_record_locations(record_id)
    if not in_pg and not in_mongo:
        print("Record not found.")
        return

    print("\nAvailable fields:")
    print(", ".join(CSV_COLUMNS))
    field = input("Enter field name to change: ").strip()

    if field not in CSV_COLUMNS:
        print("Unknown field name.")
        return

    old_record = (
        get_postgres_record(record_id)
        if in_pg else get_mongodb_record(record_id)
    )
    old_value = old_record[field]
    new_value = input(f"New value for {field} (current: {old_value}): ")

    if new_value == old_value:
        print("The value has not changed.")
        return

    print(
        "\nThe record exists in: "
        + ("PostgreSQL " if in_pg else "")
        + ("and MongoDB" if in_pg and in_mongo else "MongoDB" if in_mongo else "")
    )
    if in_pg and in_mongo:
        print("Replication: the change will be written to both databases.")

    changed_pg = False
    changed_mongo = False

    try:
        # Update MongoDB first, then PostgreSQL. If PostgreSQL fails, MongoDB
        # is restored to its previous value.
        if in_mongo:
            update_mongodb(record_id, field, new_value)
            changed_mongo = True

        if in_pg:
            update_postgres(record_id, field, new_value)
            changed_pg = True

        print("Record updated successfully.")
        if in_pg and in_mongo:
            print("Replication completed: both databases now contain the new value.")
        else:
            print("The record exists in only one database; no replication was needed.")

    except Exception as error:
        print(f"Update failed: {error}")
        print("Attempting to restore the previous value...")

        rollback_errors = []
        if changed_pg:
            try:
                update_postgres(record_id, field, old_value)
            except Exception as rollback_error:
                rollback_errors.append(f"PostgreSQL rollback: {rollback_error}")

        if changed_mongo:
            try:
                update_mongodb(record_id, field, old_value)
            except Exception as rollback_error:
                rollback_errors.append(f"MongoDB rollback: {rollback_error}")

        if rollback_errors:
            print("WARNING: automatic rollback was not fully successful.")
            for message in rollback_errors:
                print(message)
        else:
            print("Rollback completed. The previous value was restored.")


# ---------------------------------------------------------------------------
# Status and menu
# ---------------------------------------------------------------------------

def show_database_status():
    with pg_connection.cursor() as cursor:
        cursor.execute(
            sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier(SQL_TABLE))
        )
        pg_count = cursor.fetchone()[0]

    mongo_count = mongo_collection.count_documents({})
    both_count = pg_count + mongo_count

    print("\n--- Database status ---")
    print(f"PostgreSQL records: {pg_count:,}")
    print(f"MongoDB records:    {mongo_count:,}")
    print(f"Combined copies:    {both_count:,}")


def main_menu():
    print("\n========== Sales Transaction Database ==========")
    print("1) Initialize databases from CSV")
    print("2) Search records")
    print("3) Show a record by record ID")
    print("4) Modify a record (with replication)")
    print("5) Show database status")
    print("0) Quit")
    return input("Select an option: ").strip()


def main():
    try:
        connect_databases()
        print("Connected to PostgreSQL and MongoDB.")
        while True:
            choice = main_menu()

            if choice == "1":
                initialize_databases()
            elif choice == "2":
                search_menu()
            elif choice == "3":
                show_record()
            elif choice == "4":
                modify_record()
            elif choice == "5":
                show_database_status()
            elif choice == "0":
                print("Goodbye.")
                break
            else:
                print("Not a valid option.")

    except (psycopg.Error, PyMongoError, OSError, ValueError) as error:
        print(f"\nApplication error: {error}")
        print(
            "\nCheck that PostgreSQL and MongoDB are running, the database "
            "exists, and the connection settings are correct."
        )
    finally:
        close_databases()


if __name__ == "__main__":
    main()
