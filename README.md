# Data-intensive-systems---Assignment-4

## MongoDB - PostgreSQL Data Replication

A Python application developed for Assignment 4 of the Data-intensive Systems course. The application uses **MongoDB** and **PostgreSQL** to store, search, and modify sales transaction data. It also demonstrates a simple replication protocol that keeps records stored in both databases synchronized when they are updated through the application.

Demo Video: https://youtu.be/ckExUzCLTxc

## Features

- **CSV import:** Loads sales transaction data from `Sales_transactions_2022_2025.csv`.
- **Data distribution:** Divides the imported rows into three groups:
  - The first third is stored only in MongoDB.
  - The second third is stored only in PostgreSQL.
  - The final third is stored in both databases.
- **Search:** Searches for matching records across both databases or in either database individually.
- **Record inspection:** Displays a record using its internal record ID and shows which database or databases contain it.
- **Record modification:** Allows a user to change an individual field in a record.
- **Replication:** When a record exists in both databases, updates made through the application are written to both databases.
- **Database status:** Displays the number of records stored in each database.

## Technologies

- Python
- PostgreSQL
- MongoDB
- `psycopg` – PostgreSQL connection
- `pymongo` – MongoDB connection
- CSV – source data format

## Requirements

- Python 3
- A running PostgreSQL server
- A running MongoDB server
- The sales transaction CSV file

## Installation

1. Clone this repository:

   ```bash
   git clone <repository-url>
   cd Data-intensive-systems---Assignment-4
   ```

2. Install the Python dependencies:

   ```bash
   python -m pip install -r requirements.txt
   ```

3. Create a PostgreSQL database named `assignment_4`:

   ```sql
   CREATE DATABASE assignment_4;
   ```

4. Make sure PostgreSQL and MongoDB are running locally.

## Configuration

The application uses the following default connection settings:

| Setting | Default |
|---|---|
| PostgreSQL host | `localhost` |
| PostgreSQL port | `5432` |
| PostgreSQL database | `assignment_4` |
| PostgreSQL user | `postgres` |
| PostgreSQL password | `admin` |
| MongoDB URI | `mongodb://localhost:27017` |
| MongoDB database | `assignment_4` |
| MongoDB collection | `transactions` |

The PostgreSQL and MongoDB settings can be overridden with environment variables:

| Environment variable | Purpose |
|---|---|
| `PGHOST` | PostgreSQL host |
| `PGPORT` | PostgreSQL port |
| `PGDATABASE` | PostgreSQL database |
| `PGUSER` | PostgreSQL username |
| `PGPASSWORD` | PostgreSQL password |
| `MONGO_URI` | MongoDB connection URI |
| `MONGO_DATABASE` | MongoDB database name |
| `MONGO_COLLECTION` | MongoDB collection name |
| `CSV_FILE` | Path to the CSV input file |

**Note:** The default PostgreSQL password is intended for local assignment use. Change it or set `PGPASSWORD` before using the application in another environment. Do not commit real credentials to the repository.

## Running the application

Start the program from the project directory:

```bash
python assignment4.py
```

The CSV file should be named `Sales_transactions_2022_2025.csv` and placed in the same directory as the Python script, unless `CSV_FILE` is set to another path.

## Application menu

The command-line interface provides the following options:

| Option | Function |
|---|---|
| `1` | Initialize the databases by importing and distributing the CSV data |
| `2` | Search all databases, PostgreSQL only, or MongoDB only |
| `3` | Display a record by its internal record ID |
| `4` | Modify a record and replicate the update when it exists in both databases |
| `5` | Display database record counts |
| `0` | Exit the application |

### Initializing the databases

Choose option `1` to import the CSV file. The application asks for confirmation because initialization **clears the existing transaction data in the configured PostgreSQL table and MongoDB collection before importing**.

The distribution is based on the CSV row order. Any remainder when dividing the rows into three groups is assigned to the final group, ensuring that all rows are included.

### Searching

Choose option `2` and select whether to search:

- Both databases
- PostgreSQL only
- MongoDB only

The search checks the CSV fields for the entered text. When searching both databases, matching records are combined and records present in both are displayed once.

### Modifying records and replication

Choose option `4`, enter the record's internal ID, select a field, and provide its new value.

The application checks where the record is stored:

- If it exists only in PostgreSQL, only the PostgreSQL record is updated.
- If it exists only in MongoDB, only the MongoDB document is updated.
- If it exists in both databases, both copies are updated.

The application uses a synchronous application-level replication approach. If an update fails after another database has already been updated, it attempts to restore the previous value in the database that was changed.

## Replication protocol

The replication process is implemented in the record modification function:

1. Check whether the record exists in PostgreSQL, MongoDB, or both.
2. Read and save the current field value.
3. Apply the new value to each database containing the record.
4. If an update fails, attempt to restore the old value in any database already modified.
5. Report whether the update and replication succeeded.

This is a simple application-level replication protocol. It is not a distributed transaction: PostgreSQL and MongoDB do not share one atomic commit operation. A failure during rollback may therefore require manual consistency checking.

## Record identification

The application assigns each CSV row an internal `record_id`, which is used as the PostgreSQL primary key and MongoDB document `_id`.

This is separate from the CSV `Transaction_ID` field. The internal ID allows individual CSV rows to be identified even when transaction IDs are duplicated.

## Project structure

```text
Data-intensive-systems---Assignment-4/
├── assignment4.py
├── Sales_transactions_2022_2025.csv
├── requirements.txt
└── README.md
```

## Notes

- The application stores CSV field values as text in both databases to keep the data representation consistent and allow fields to be edited without changing the table schema.
- Initializing the databases replaces the existing transaction data in the configured table and collection.
- The application is intended as a local course assignment demonstrating data distribution, querying, modification, and replication between a relational and a document database.
