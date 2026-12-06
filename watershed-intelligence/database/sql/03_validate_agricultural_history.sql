
-- Watershed summary records by year

SELECT
    year,
    COUNT(*) AS watershed_count,
    COUNT(*) FILTER (
        WHERE valid_pixels > 0
    ) AS valid_coverage,
    COUNT(*) FILTER (
        WHERE coverage_percent >= 99
    ) AS near_complete_coverage
FROM agriculture.annual_summary
GROUP BY year
ORDER BY year;


-- Classification records by year

SELECT
    year,
    COUNT(*) AS class_records,
    COUNT(DISTINCT watershed_id) AS watersheds
FROM agriculture.annual_class_statistics
GROUP BY year
ORDER BY year;


-- Total database records

SELECT
    'Crop classes' AS dataset,
    COUNT(*) AS records
FROM agriculture.crop_classes

UNION ALL

SELECT
    'Annual summaries',
    COUNT(*)
FROM agriculture.annual_summary

UNION ALL

SELECT
    'Annual class statistics',
    COUNT(*)
FROM agriculture.annual_class_statistics;
