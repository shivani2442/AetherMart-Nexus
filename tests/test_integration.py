"""Run after orchestrator.py --reset, against disposable local databases only."""
import importlib
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch
import pytest
import pymysql
from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytestmark = pytest.mark.skipif(os.environ.get('RUN_INTEGRATION') != '1', reason='Set RUN_INTEGRATION=1 for disposable database checks')


@pytest.fixture
def db():
    c = pymysql.connect(host=os.getenv('DB_HOST', '127.0.0.1'), port=int(os.getenv('DB_PORT', '3306')),
        user=os.getenv('DB_USER', 'root'), password=os.environ['DB_PASSWORD'], database='aethermart_db',
        cursorclass=pymysql.cursors.DictCursor)
    yield c
    c.rollback()
    c.close()


def scalar(db, sql):
    with db.cursor() as c:
        c.execute(sql)
        return next(iter(c.fetchone().values()))


def test_loaded_counts_and_csv_fields(db):
    for table, count in [('Customers', 100), ('Products', 50), ('Orders', 200), ('Order_Items', 249), ('Reviews', 75)]:
        assert scalar(db, f'SELECT COUNT(*) FROM {table}') == count
    assert scalar(db, "SELECT COUNT(*) FROM Suppliers WHERE contact_email LIKE 'contact@%'") == 25
    assert scalar(db, 'SELECT COUNT(*) FROM Products WHERE category_id BETWEEN 1 AND 10 AND price>=10') == 50
    assert scalar(db, 'SELECT COUNT(*) FROM Orders WHERE order_date IS NULL') == 0


def test_order_totals_and_reporting(db):
    assert scalar(db, 'SELECT COUNT(*) FROM Orders o WHERE total_amount <> COALESCE((SELECT SUM(quantity*price) FROM Order_Items i WHERE i.order_id=o.order_id),0)') == 0
    assert scalar(db, 'SELECT SUM(total_quantity_sold) FROM V_Sales_And_Reviews_Summary') == scalar(db, 'SELECT SUM(quantity) FROM Order_Items')
    assert scalar(db, 'SELECT SUM(total_orders) FROM V_Customer_Value_Summary') == scalar(db, 'SELECT COUNT(DISTINCT order_id) FROM Order_Items')


@pytest.mark.parametrize('change', ['price=price+7', 'quantity=quantity+2', 'order_id=CASE WHEN order_id=1001 THEN 1002 ELSE 1001 END'])
def test_order_item_update_preserves_totals(db, change):
    with db.cursor() as c:
        c.execute(f'UPDATE Order_Items SET {change} WHERE order_item_id=2001')
    assert scalar(db, 'SELECT COUNT(*) FROM Orders o WHERE total_amount <> COALESCE((SELECT SUM(quantity*price) FROM Order_Items i WHERE i.order_id=o.order_id),0)') == 0


def test_review_move_updates_both_product_ratings(db):
    with db.cursor() as c:
        c.execute('UPDATE Reviews SET product_id=CASE WHEN product_id=101 THEN 102 ELSE 101 END, rating=5 WHERE review_id=3001')
    assert scalar(db, 'SELECT COUNT(*) FROM Products p WHERE NOT (current_rating <=> (SELECT CAST(AVG(rating) AS DECIMAL(3,2)) FROM Reviews r WHERE r.product_id=p.product_id AND rating IS NOT NULL))') == 0


def test_security_views_and_role_removal(db):
    assert scalar(db, "SELECT COUNT(*) FROM v_customers_masked WHERE email NOT LIKE '%***@***.com'") == 0
    assert scalar(db, 'SELECT COUNT(*) FROM v_governance_summary_report') == 1
    assert scalar(db, "SELECT COUNT(*) FROM mysql.roles_mapping WHERE User='maria' AND Role='customer_relations_manager'") == 0


def test_warehouse_counts(db):
    from orchestrator import apply_sql
    apply_sql(db, 'sql/warehouse.sql')
    with db.cursor() as c:
        c.execute('CALL aethermart_dw.sp_run_etl_pipeline()')
        while c.nextset(): pass
    assert scalar(db, 'SELECT COUNT(*) FROM aethermart_dw.fact_sales') == 249
    assert scalar(db, 'SELECT COUNT(*) FROM aethermart_dw.fact_reviews') == scalar(db, 'SELECT COUNT(*) FROM aethermart_db.Reviews WHERE rating>0 AND review_date IS NOT NULL')


def test_migration_and_queue_updates(db):
    from mongo_sync_worker import process_queue
    client = MongoClient(host=os.getenv('MONGO_HOST', '127.0.0.1'), port=int(os.getenv('MONGO_PORT', '27017')),
        username=os.getenv('MONGO_USER', 'aethermart_admin'), password=os.environ['MONGO_PASSWORD'], authSource=os.getenv('MONGO_AUTH_DB', 'admin'))
    mongo = client[os.getenv('MONGO_DB_NAME', 'aethermart_profiles')]
    try:
        for name, count in [('customer_profiles', 100), ('product_catalog', 50), ('reviews', 75)]:
            assert mongo[name].count_documents({}) == count
        with db.cursor() as c:
            c.execute('SELECT city FROM Customers WHERE customer_id=1')
            old = c.fetchone()['city']
            c.execute("UPDATE Customers SET city='Sync Check One' WHERE customer_id=1")
            c.execute("UPDATE Customers SET city='Sync Check Two' WHERE customer_id=1")
        db.commit()
        try:
            process_queue('customer_sync_queue', 'customer_profiles', 'customer_id', 'customer_id_sql', [])
            assert mongo.customer_profiles.find_one({'customer_id_sql': 1})['location']['city'] == 'Sync Check Two'
            assert scalar(db, "SELECT COUNT(*) FROM customer_sync_queue WHERE sync_status='PENDING'") == 0
        finally:
            with db.cursor() as c: c.execute('UPDATE Customers SET city=%s WHERE customer_id=1', (old,))
            db.commit()
            process_queue('customer_sync_queue', 'customer_profiles', 'customer_id', 'customer_id_sql', [])
    finally:
        client.close()


def test_vector_storage_and_search_with_fixture_vectors(db, monkeypatch):
    # These fixtures test SQL vector mechanics, not the quality of Gemini embeddings.
    monkeypatch.setenv('GEMINI_API_KEY', 'test-placeholder')
    import embed_products, embed_reviews, embed_customers, semantic_search
    from orchestrator import apply_sql
    monkeypatch.setattr('builtins.input', lambda _: 'n')
    embed_products.add_vector_column(db)
    embed_reviews.prepare_reviews_table(db)
    embed_customers.prepare_customers_table(db)
    vector = '[' + ','.join(['1'] + ['0'] * 767) + ']'
    with db.cursor() as c:
        for table, column in [('Products','product_embedding'),('Reviews','review_embedding'),('Customers','customer_embedding')]:
            c.execute(f'UPDATE {table} SET {column}=VEC_FromText(%s)', (vector,))
    db.commit()
    apply_sql(db, 'sql/product_vector_index.sql')
    apply_sql(db, 'sql/review_vector_index.sql')
    assert len(semantic_search.find_similar_products(db, vector)) == 5
    assert len(semantic_search.find_similar_reviews(db, vector, [5])) <= 5
    assert len(semantic_search.find_similar_customers(db, vector)) == 5


def test_gemini_sdk_contract_without_network(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY', 'test-placeholder')
    import semantic_search
    client = SimpleNamespace(models=SimpleNamespace(embed_content=lambda **kw: SimpleNamespace(embeddings=[SimpleNamespace(values=[1.0]*768)])))
    with patch.object(semantic_search.genai, 'Client', return_value=client):
        assert len(semantic_search.get_search_vector('keyboard', 'retrieval_query')) == 768
