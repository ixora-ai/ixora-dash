-- =============================================================================
-- Common SaaS Metrics Queries
-- Validated patterns for Acme Analytics dataset (Db2 for i / IBM i dialect)
-- =============================================================================

-- <query current_mrr>
-- <description>Current total MRR from active subscriptions</description>
-- <query>
SELECT
    SUM(MRR) AS TOTAL_MRR,
    COUNT(*) AS ACTIVE_SUBSCRIPTIONS
FROM DASHDATA.SUBSCRIPTIONS
WHERE STATUS = 'active';
-- </query>

-- <query mrr_by_plan>
-- <description>MRR breakdown by plan tier</description>
-- <query>
SELECT
    PLAN,
    COUNT(*) AS SUBSCRIPTIONS,
    SUM(MRR) AS PLAN_MRR,
    ROUND(AVG(MRR), 2) AS AVG_MRR,
    ROUND(100.0 * SUM(MRR) / (SELECT SUM(MRR) FROM DASHDATA.SUBSCRIPTIONS WHERE STATUS = 'active'), 1) AS PCT_OF_TOTAL
FROM DASHDATA.SUBSCRIPTIONS
WHERE STATUS = 'active'
GROUP BY PLAN
ORDER BY PLAN_MRR DESC;
-- </query>

-- <query monthly_mrr_trend>
-- <description>Monthly MRR trend over time — buckets active subscriptions by first-of-month</description>
-- <query>
WITH MONTHS AS (
    SELECT DISTINCT
        (DATE(STARTED_AT) - (DAY(DATE(STARTED_AT)) - 1) DAYS) AS MONTH_START
    FROM DASHDATA.SUBSCRIPTIONS
),
ACTIVE_AT_MONTH AS (
    SELECT
        M.MONTH_START,
        SUM(S.MRR) AS MRR
    FROM MONTHS M
    JOIN DASHDATA.SUBSCRIPTIONS S
        ON DATE(S.STARTED_AT) <= M.MONTH_START
       AND (S.ENDED_AT IS NULL OR DATE(S.ENDED_AT) > M.MONTH_START)
    GROUP BY M.MONTH_START
)
SELECT MONTH_START, MRR
FROM ACTIVE_AT_MONTH
ORDER BY MONTH_START;
-- </query>

-- <query churn_rate_by_plan>
-- <description>Lifetime churn rate by plan — cancelled subscriptions / total subscriptions</description>
-- <query>
SELECT
    PLAN,
    SUM(CASE WHEN STATUS = 'cancelled' THEN 1 ELSE 0 END) AS CHURNED,
    COUNT(*) AS TOTAL,
    ROUND(100.0 * SUM(CASE WHEN STATUS = 'cancelled' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 1) AS CHURN_RATE_PCT
FROM DASHDATA.SUBSCRIPTIONS
GROUP BY PLAN
ORDER BY CHURN_RATE_PCT DESC;
-- </query>

-- <query cohort_retention>
-- <description>Cohort retention — customers grouped by signup month, tracked N months later</description>
-- <query>
WITH COHORTS AS (
    SELECT
        ID AS CUSTOMER_ID,
        (SIGNUP_DATE - (DAY(SIGNUP_DATE) - 1) DAYS) AS COHORT_MONTH
    FROM DASHDATA.CUSTOMERS
),
RETENTION AS (
    SELECT
        C.COHORT_MONTH,
        COUNT(DISTINCT C.CUSTOMER_ID) AS COHORT_SIZE,
        COUNT(DISTINCT CASE WHEN CU.STATUS = 'active' THEN C.CUSTOMER_ID END) AS STILL_ACTIVE
    FROM COHORTS C
    JOIN DASHDATA.CUSTOMERS CU ON CU.ID = C.CUSTOMER_ID
    GROUP BY C.COHORT_MONTH
)
SELECT
    COHORT_MONTH,
    COHORT_SIZE,
    STILL_ACTIVE,
    ROUND(100.0 * STILL_ACTIVE / NULLIF(COHORT_SIZE, 0), 1) AS RETENTION_PCT
FROM RETENTION
ORDER BY COHORT_MONTH;
-- </query>

-- <query revenue_by_source>
-- <description>Revenue contribution by acquisition source</description>
-- <query>
SELECT
    C.SOURCE,
    COUNT(DISTINCT C.ID) AS CUSTOMERS,
    SUM(S.MRR) AS TOTAL_MRR,
    ROUND(AVG(S.MRR), 2) AS AVG_MRR
FROM DASHDATA.CUSTOMERS C
JOIN DASHDATA.SUBSCRIPTIONS S ON S.CUSTOMER_ID = C.ID AND S.STATUS = 'active'
GROUP BY C.SOURCE
ORDER BY TOTAL_MRR DESC;
-- </query>

-- <query at_risk_customers>
-- <description>Customers at risk of churning — low usage + support tickets + failed payments</description>
-- <query>
WITH USAGE_AVG AS (
    SELECT
        CUSTOMER_ID,
        AVG(API_CALLS) AS AVG_API_CALLS,
        AVG(ACTIVE_USERS) AS AVG_ACTIVE_USERS
    FROM DASHDATA.USAGE_METRICS
    WHERE METRIC_DATE >= CURRENT_DATE - 30 DAYS
    GROUP BY CUSTOMER_ID
),
RECENT_TICKETS AS (
    SELECT
        CUSTOMER_ID,
        COUNT(*) AS TICKET_COUNT
    FROM DASHDATA.SUPPORT_TICKETS
    WHERE CREATED_AT >= CURRENT_DATE - 30 DAYS
    GROUP BY CUSTOMER_ID
),
FAILED_PAYMENTS AS (
    SELECT
        CUSTOMER_ID,
        COUNT(*) AS FAILED_COUNT
    FROM DASHDATA.INVOICES
    WHERE STATUS = 'failed' AND ISSUED_AT >= CURRENT_DATE - 90 DAYS
    GROUP BY CUSTOMER_ID
)
SELECT
    C.COMPANY_NAME,
    S.PLAN,
    S.MRR,
    COALESCE(U.AVG_API_CALLS, 0) AS AVG_API_CALLS,
    COALESCE(T.TICKET_COUNT, 0) AS RECENT_TICKETS,
    COALESCE(F.FAILED_COUNT, 0) AS FAILED_PAYMENTS
FROM DASHDATA.CUSTOMERS C
JOIN DASHDATA.SUBSCRIPTIONS S ON S.CUSTOMER_ID = C.ID AND S.STATUS = 'active'
LEFT JOIN USAGE_AVG U ON U.CUSTOMER_ID = C.ID
LEFT JOIN RECENT_TICKETS T ON T.CUSTOMER_ID = C.ID
LEFT JOIN FAILED_PAYMENTS F ON F.CUSTOMER_ID = C.ID
WHERE COALESCE(U.AVG_API_CALLS, 0) < 100
   OR COALESCE(T.TICKET_COUNT, 0) >= 3
   OR COALESCE(F.FAILED_COUNT, 0) >= 1
ORDER BY S.MRR DESC
FETCH FIRST 20 ROWS ONLY;
-- </query>

-- <query net_revenue_retention>
-- <description>Net revenue retention — expansion vs contraction vs churn</description>
-- <query>
SELECT
    (DATE(CHANGED_AT) - (DAY(DATE(CHANGED_AT)) - 1) DAYS) AS MONTH,
    SUM(CASE WHEN CHANGE_TYPE = 'upgrade' THEN NEW_MRR - PREVIOUS_MRR ELSE 0 END) AS EXPANSION,
    SUM(CASE WHEN CHANGE_TYPE = 'downgrade' THEN NEW_MRR - PREVIOUS_MRR ELSE 0 END) AS CONTRACTION,
    SUM(CASE WHEN CHANGE_TYPE = 'cancellation' THEN -PREVIOUS_MRR ELSE 0 END) AS CHURN,
    SUM(NEW_MRR - PREVIOUS_MRR) AS NET_CHANGE
FROM DASHDATA.PLAN_CHANGES
GROUP BY (DATE(CHANGED_AT) - (DAY(DATE(CHANGED_AT)) - 1) DAYS)
ORDER BY MONTH;
-- </query>

-- <query cancellation_reasons>
-- <description>Top cancellation reasons with MRR impact</description>
-- <query>
SELECT
    CANCELLATION_REASON,
    COUNT(*) AS CANCELLATIONS,
    SUM(MRR) AS LOST_MRR,
    ROUND(AVG(MRR), 2) AS AVG_LOST_MRR
FROM DASHDATA.SUBSCRIPTIONS
WHERE STATUS = 'cancelled' AND CANCELLATION_REASON IS NOT NULL
GROUP BY CANCELLATION_REASON
ORDER BY LOST_MRR DESC;
-- </query>

-- <query support_quality>
-- <description>Support metrics — resolution time (days) and satisfaction by category</description>
-- <query>
SELECT
    CATEGORY,
    COUNT(*) AS TICKETS,
    ROUND(AVG(DECIMAL(DAYS(RESOLVED_AT) - DAYS(CREATED_AT), 10, 2)), 1) AS AVG_RESOLUTION_DAYS,
    ROUND(AVG(SATISFACTION_SCORE), 2) AS AVG_SATISFACTION,
    SUM(CASE WHEN SATISFACTION_SCORE IS NOT NULL THEN 1 ELSE 0 END) AS RATED_TICKETS
FROM DASHDATA.SUPPORT_TICKETS
WHERE RESOLVED_AT IS NOT NULL
GROUP BY CATEGORY
ORDER BY AVG_RESOLUTION_DAYS DESC;
-- </query>
