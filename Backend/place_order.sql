-- The caller holds the shared business gate and this slot's exclusive lock.
-- This statement starts after lock acquisition so it sees committed slot usage.
WITH account AS MATERIALIZED (
    SELECT id, role, blocked_until FROM "user"
    WHERE email = :email AND NOT EXISTS (SELECT 1 FROM revokedsession WHERE key = :session_key)
    FOR UPDATE
), cart AS (
    SELECT * FROM unnest(CAST(:items AS numeric[]), CAST(:quantities AS integer[])) AS c(id, quantity)
), stock AS MATERIALIZED (
    SELECT m.id, m.stock, m.available, m.price, c.quantity FROM menuitem m
    JOIN cart c ON c.id = m.id ORDER BY m.id FOR UPDATE OF m
), funds AS MATERIALIZED (
    SELECT w.id, w.balance FROM wallet w JOIN account a ON a.id = w.user_id FOR UPDATE OF w
), slot_usage AS (
    SELECT count(*) AS taken, bool_or(customer_id = (SELECT id FROM account)) AS mine
    FROM "order" WHERE slot_start = :slot AND state <> 'cancelled'
), basket AS (
    SELECT coalesce(sum(price::bigint * quantity),0) AS total FROM stock
), decision AS MATERIALIZED (
    SELECT CASE
        WHEN a.id IS NULL THEN 'unknown'
        WHEN a.role <> 'customer' THEN 'role'
        WHEN NOT :working_day THEN 'day'
        WHEN NOT :valid_time OR :slot < :earliest THEN 'time'
        WHEN a.blocked_until > :now THEN 'blocked'
        WHEN s.taken >= :capacity THEN 'full'
        WHEN s.mine THEN 'duplicate'
        WHEN (SELECT count(*) FROM stock) <> (SELECT count(*) FROM cart)
            OR EXISTS (SELECT 1 FROM stock WHERE NOT available OR stock < quantity) THEN 'stock'
        WHEN f.balance IS NULL OR f.balance < b.total THEN 'funds'
    END AS error, a.id AS customer_id, f.id AS wallet_id, b.total
    FROM basket b CROSS JOIN slot_usage s LEFT JOIN account a ON true LEFT JOIN funds f ON true
), placed AS (
    INSERT INTO "order"(customer_id,slot_start,state,total,pickup_code,created_at)
    SELECT customer_id,:slot,'placed',total,:code,:now FROM decision WHERE error IS NULL
    RETURNING id, customer_id, total
), debit AS (
    UPDATE wallet w SET balance = w.balance - p.total
    FROM placed p, decision d WHERE w.id = d.wallet_id
), reserve AS (
    UPDATE menuitem m SET stock = m.stock - s.quantity FROM stock s, placed p WHERE m.id = s.id
), lines AS (
    INSERT INTO orderline(order_id,item_id,quantity,price)
    SELECT p.id,s.id,s.quantity,s.price FROM placed p CROSS JOIN stock s
), payment AS (
    INSERT INTO wallettransaction(wallet_id,amount,kind,reference,time)
    SELECT d.wallet_id,-p.total,'payment','order:' || p.id,:now FROM placed p CROSS JOIN decision d
), audit AS (
    INSERT INTO auditentry(actor_id,action,target,timestamp)
    SELECT customer_id,'ORDER_PLACED','order:' || id,:now FROM placed
)
SELECT d.error, p.id, p.total FROM decision d LEFT JOIN placed p ON true
