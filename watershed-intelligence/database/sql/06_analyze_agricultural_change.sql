
-- QUERY 1
-- Validate comparison quality

SELECT
    watershed_level,
    comparison_quality,
    COUNT(*) AS watersheds
FROM analytics.agricultural_change
WHERE year = 2025
GROUP BY
    watershed_level,
    comparison_quality
ORDER BY
    watershed_level,
    comparison_quality;


-- QUERY 2
-- Historical agricultural composition of Raisin River

SELECT
    watershed_name,
    year,
    ROUND(agricultural_area_ha::numeric, 2)
        AS agricultural_ha,
    ROUND(agricultural_percent::numeric, 2)
        AS agricultural_pct,
    ROUND(forest_percent, 2)
        AS forest_pct,
    dominant_agricultural_class,
    ROUND(coverage_percent::numeric, 2)
        AS coverage_pct
FROM analytics.agricultural_history
WHERE watershed_id = 'quaternary_595'
ORDER BY year;


-- QUERY 3
-- Largest mapped agricultural area increases
-- Quaternary watersheds only

SELECT
    watershed_id,
    watershed_name,
    ROUND(
        previous_agricultural_area_ha::numeric, 2
    ) AS agriculture_2024_ha,
    ROUND(
        agricultural_area_ha::numeric, 2
    ) AS agriculture_2025_ha,
    ROUND(
        agricultural_change_ha::numeric, 2
    ) AS change_ha,
    ROUND(
        agricultural_change_pp::numeric, 2
    ) AS change_pp
FROM analytics.agricultural_change
WHERE year = 2025
    AND watershed_level = 'quaternary'
    AND comparison_quality = 'near_complete_both_years'
    AND agricultural_change_ha > 0
ORDER BY agricultural_change_ha DESC
LIMIT 10;


-- QUERY 4
-- Largest mapped agricultural area decreases

SELECT
    watershed_id,
    watershed_name,
    ROUND(
        previous_agricultural_area_ha::numeric, 2
    ) AS agriculture_2024_ha,
    ROUND(
        agricultural_area_ha::numeric, 2
    ) AS agriculture_2025_ha,
    ROUND(
        agricultural_change_ha::numeric, 2
    ) AS change_ha,
    ROUND(
        agricultural_change_pp::numeric, 2
    ) AS change_pp
FROM analytics.agricultural_change
WHERE year = 2025
    AND watershed_level = 'quaternary'
    AND comparison_quality = 'near_complete_both_years'
    AND agricultural_change_ha < 0
ORDER BY agricultural_change_ha ASC
LIMIT 10;


-- QUERY 5
-- Changes in dominant agricultural class

SELECT
    watershed_name,
    previous_dominant_class AS dominant_2024,
    dominant_agricultural_class AS dominant_2025,
    ROUND(
        agricultural_percent::numeric, 2
    ) AS agriculture_pct
FROM analytics.agricultural_change
WHERE year = 2025
    AND watershed_level = 'quaternary'
    AND comparison_quality = 'near_complete_both_years'
    AND previous_dominant_class IS NOT NULL
    AND dominant_agricultural_class IS NOT NULL
    AND previous_dominant_class
        <> dominant_agricultural_class
ORDER BY agricultural_area_ha DESC
LIMIT 20;
