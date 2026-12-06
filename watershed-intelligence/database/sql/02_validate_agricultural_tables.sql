
-- ==================================================
-- AGRIORBITAL LAB
-- Validate agricultural database tables
-- ==================================================


-- 1. Verify table names

SELECT
    table_name
FROM information_schema.tables
WHERE table_schema = 'agriculture'
ORDER BY table_name;


-- 2. Verify record counts

SELECT
    'crop_classes' AS table_name,
    COUNT(*) AS records
FROM agriculture.crop_classes

UNION ALL

SELECT
    'annual_summary',
    COUNT(*)
FROM agriculture.annual_summary

UNION ALL

SELECT
    'annual_class_statistics',
    COUNT(*)
FROM agriculture.annual_class_statistics;
