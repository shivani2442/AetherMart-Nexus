# AetherMart Nexus

A personal e-commerce data platform built with **MariaDB, Python, MongoDB, and Gemini embeddings**, with configuration examples for a three-node MariaDB Galera cluster on AWS EC2.

The project combines relational transaction data, a reporting warehouse, flexible document storage, and semantic search. Customers, products, orders, suppliers, and reviews start in MariaDB; Python transforms customer profiles, catalog entries, and reviews into MongoDB documents. Embeddings stay in MariaDB so similarity queries can use SQL filters alongside vector distance.

## What I implemented

- A normalized e-commerce schema, CSV staging and cleaning, stored procedures, reporting views, and role-based permissions.
- Triggers for order totals, product ratings, and product-price history; order archiving and partitioning examples.
- A star-schema warehouse with customer, product, and date dimensions and sales/review facts, loaded through an ETL procedure.
- Python migration from MariaDB to MongoDB with nested customer profiles and enriched product/review documents.
- Trigger-backed synchronization queues and a Python worker that applies queued customer, product, and review inserts/updates to MongoDB.
- Product, review, and customer embedding scripts plus a command-line semantic search interface, including review-rating filters and customer purchase-history context.
- Governance tables, masked customer views, an audit-log view, and Galera/primary-replica setup and health-check examples.

## Data flow

```mermaid
flowchart LR
    CSV[Synthetic CSV data] --> SQL[MariaDB operational tables]
    SQL --> DW[MariaDB reporting warehouse]
    SQL --> ETL[Python migration]
    ETL --> Mongo[MongoDB documents]
    SQL --> Queue[Trigger-backed queues]
    Queue --> Worker[Python sync pass]
    Worker --> Mongo
    Gemini[Gemini embeddings] --> Vectors[MariaDB vector columns]
    SQL --> Vectors
    Query[Search query] --> Search[Python semantic search]
    Search --> Gemini
    Search --> Vectors
```

## Run locally

Use Python 3.11+, MariaDB 11.8+, and an authenticated MongoDB instance. Run these commands from the repository root. Database setup requires an administrative MariaDB account that can create databases, users, roles, routines, and views. MongoDB credentials need read/write permissions on the project database.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env with credentials for your local databases.
set -a
source .env
set +a
python orchestrator.py --reset
```

**Use disposable databases.** The reset command replaces `aethermart_db`, recreates its example SQL accounts, generates synthetic CSV files, and replaces the MongoDB `customer_profiles`, `product_catalog`, and `reviews` collections. SQL scripts use the fixed database names `aethermart_db` and `aethermart_dw`. Credentials are read from the environment; `.env` and generated data are excluded from Git.

The generated dataset contains 100 customers, 50 products, 25 suppliers, 10 categories, 200 orders, 249 order items, and 75 reviews. Intentional missing emails, duplicate suppliers, varied date formats, and invalid ratings exercise the cleaning logic.

### Synchronization

After changing MariaDB records, apply the pending queue entries:

```bash
python mongo_sync_worker.py
```

Each invocation processes one pass in queue order. Schedule repeated runs if needed. Synchronization covers the fields captured by the insert/update triggers; it does not propagate deletions. Use one worker at a time. Failed records require investigation and explicit requeueing; this implementation does not provide a retry scheduler or multiple-worker job claiming.

### Analytics

With the MariaDB command-line client, build and load the reporting warehouse:

```bash
mariadb -h "$DB_HOST" -P "$DB_PORT" -u "$DB_USER" -p < sql/warehouse.sql
mariadb -h "$DB_HOST" -P "$DB_PORT" -u "$DB_USER" -p aethermart_dw \
  -e 'CALL sp_run_etl_pipeline();'
```

The ETL refreshes the warehouse tables. Reporting views and procedures in `sql/schema.sql` and `sql/business_logic.sql` provide customer value, geographic sales, supplier performance, ratings, and running sales totals.

### Semantic search

Set a valid `GEMINI_API_KEY` in your environment. Embedding requests send the selected product descriptions, review text, or customer purchase-profile text to Gemini and may incur API charges. The default model is `gemini-embedding-001`, using 768 output dimensions. Keep the same model for documents and queries; regenerate stored vectors when changing models.

```bash
python embed_products.py
mariadb -h "$DB_HOST" -P "$DB_PORT" -u "$DB_USER" -p < sql/product_vector_index.sql
python embed_reviews.py
mariadb -h "$DB_HOST" -P "$DB_PORT" -u "$DB_USER" -p < sql/review_vector_index.sql
python embed_customers.py
python semantic_search.py
```

The generators prompt before API calls. Build the vector indexes only after all rows have embeddings. Product/review indexes use cosine distance. Review and customer embedding preparation removes partitioning from those tables because vector indexes and partitioned tables are incompatible. Customer search uses a distance scan without a vector index.

## Cloud configuration

[Galera setup](docs/galera-setup.md) describes the three-node configuration, network ports, bootstrap sequence, and verification queries. [Primary-replica setup](docs/replication-setup.md) covers the alternative replication topology. These are configuration examples for your own instances; local setup starts neither AWS resources nor a Galera cluster.

## Validation and scope

The local setup and 11 integration checks passed with MariaDB 11.8 and MongoDB. Checks cover CSV loading, reporting totals, order-item price/quantity/order changes, product ratings, masked views, warehouse facts, MongoDB migration, ordered customer synchronization, and vector storage/search. Vector checks use deterministic test fixtures, and the Gemini SDK contract check is mocked; they do not measure semantic relevance or verify a live API request.

```bash
pip install -r requirements-dev.txt
# First reset disposable databases using the setup command above.
RUN_INTEGRATION=1 python -m pytest tests -q
```

The integration suite changes the disposable databases, creates warehouse tables, and writes fixture embeddings. Reset and regenerate real embeddings afterward.

This repository provides the data platform and command-line workflows. The included assets do not establish a live AWS deployment, encryption configuration, Tableau dashboards, or high-volume concurrency performance. Partitioning removes several foreign-key constraints, so those tables require application-level integrity checks. Governance tables are provided for logging; population of lineage/quality records is not automated. The audit view requires MariaDB general logging to be enabled separately.

## Technologies

Python · SQL · MariaDB/Galera · MongoDB · PyMySQL · PyMongo · Faker · Google Gen AI SDK · AWS EC2 configuration
