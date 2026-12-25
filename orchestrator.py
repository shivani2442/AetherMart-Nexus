"""Rebuild the synthetic e-commerce dataset and run the existing hybrid ETL."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import pymysql

ROOT = Path(__file__).resolve().parent


def statements(text):
    """Split MariaDB scripts, respecting their stored-routine delimiters."""
    delimiter = ';'
    buffer = []
    for line in text.splitlines():
        line = re.sub(r"\s+--.*$", "", line)
        stripped = line.strip()
        if stripped.upper().startswith('DELIMITER '):
            delimiter = stripped.split(None, 1)[1]
            continue
        if not stripped or stripped.startswith('--'):
            continue
        buffer.append(line)
        if stripped.endswith(delimiter):
            yield '\n'.join(buffer).rstrip()[:-len(delimiter)]
            buffer = []
    if buffer:
        raise ValueError('Unterminated SQL statement')


def apply_sql(connection, filename):
    text = (ROOT / filename).read_text()
    for key in set(re.findall(r'\$\{([A-Z_]+)\}', text)):
        value = os.environ[key]
        if not value:
            raise ValueError(f'{key} must not be empty')
        # The placeholder is inside an SQL string literal.
        text = text.replace('${' + key + '}', connection.escape(value)[1:-1])
    with connection.cursor() as cursor:
        for statement in statements(text):
            cursor.execute(statement)
            while cursor.nextset():
                pass
    print(f'Applied {filename}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reset', action='store_true', help='Replace aethermart_db and rebuild synthetic data; migration replaces three MongoDB collections')
    args = parser.parse_args()
    if not args.reset:
        parser.error('Use --reset only with disposable project databases')
    if os.environ.get('DB_NAME', 'aethermart_db') != 'aethermart_db':
        parser.error('SQL scripts use the fixed aethermart_db database')
    for key in ('DB_PASSWORD', 'DB_ROLE_PASSWORD', 'MONGO_PASSWORD'):
        if not os.environ.get(key):
            parser.error(f'Set {key} before running setup')
    os.chdir(ROOT)
    subprocess.run([sys.executable, str(ROOT / 'generator.py')], check=True)
    connection = pymysql.connect(
        host=os.environ.get('DB_HOST', '127.0.0.1'),
        port=int(os.environ.get('DB_PORT', '3306')),
        user=os.environ.get('DB_USER', 'root'),
        password=os.environ['DB_PASSWORD'], local_infile=True, autocommit=True,
        charset='utf8mb4',
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute('DROP DATABASE IF EXISTS aethermart_db')
        for filename in ('sql/schema.sql', 'sql/business_logic.sql',
                         'sql/product_descriptions.sql', 'sql/sync.sql', 'sql/security.sql'):
            apply_sql(connection, filename)
    finally:
        connection.close()
    subprocess.run([sys.executable, str(ROOT / 'migrate_to_mongo.py')], check=True)
    print('Setup complete. Run mongo_sync_worker.py after making SQL changes.')


if __name__ == '__main__':
    main()
