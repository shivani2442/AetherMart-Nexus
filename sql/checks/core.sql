USE aethermart_db;
SELECT 'Customers' AS entity, COUNT(*) AS rows_loaded FROM Customers
UNION ALL SELECT 'Products', COUNT(*) FROM Products
UNION ALL SELECT 'Orders', COUNT(*) FROM Orders
UNION ALL SELECT 'Order_Items', COUNT(*) FROM Order_Items
UNION ALL SELECT 'Reviews', COUNT(*) FROM Reviews;
SELECT COUNT(*) AS incorrect_totals FROM Orders o
WHERE o.total_amount <> COALESCE((SELECT SUM(quantity * price) FROM Order_Items i WHERE i.order_id=o.order_id), 0);
SELECT COUNT(*) AS pending_customer_updates FROM customer_sync_queue WHERE sync_status='PENDING';
SELECT * FROM v_governance_summary_report;
