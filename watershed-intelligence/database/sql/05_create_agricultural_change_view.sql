
CREATE OR REPLACE VIEW analytics.agricultural_change AS

WITH previous_observations AS (

    SELECT
        *,

        LAG(year) OVER annual_window
            AS previous_year,

        LAG(agricultural_area_ha) OVER annual_window
            AS previous_agricultural_area_ha,

        LAG(agricultural_percent) OVER annual_window
            AS previous_agricultural_percent,

        LAG(forest_area_ha) OVER annual_window
            AS previous_forest_area_ha,

        LAG(coverage_percent) OVER annual_window
            AS previous_coverage_percent,

        LAG(valid_area_ha) OVER annual_window
            AS previous_valid_area_ha,

        LAG(dominant_agricultural_class) OVER annual_window
            AS previous_dominant_class

    FROM analytics.agricultural_history

    WINDOW annual_window AS (
        PARTITION BY watershed_id
        ORDER BY year
    )
)

SELECT
    *,

    agricultural_area_ha
        - previous_agricultural_area_ha
        AS agricultural_change_ha,

    agricultural_percent
        - previous_agricultural_percent
        AS agricultural_change_pp,

    100.0 * (
        agricultural_area_ha
        - previous_agricultural_area_ha
    ) / NULLIF(previous_agricultural_area_ha, 0)
        AS agricultural_relative_change_pct,

    forest_area_ha
        - previous_forest_area_ha
        AS forest_change_ha,

    valid_area_ha
        - previous_valid_area_ha
        AS valid_area_change_ha,

    coverage_percent
        - previous_coverage_percent
        AS coverage_change_pp,

    CASE

        WHEN previous_year IS NULL
            THEN 'no_previous_year'

        WHEN year - previous_year <> 1
            THEN 'nonconsecutive_years'

        WHEN valid_area_ha IS NULL
            OR previous_valid_area_ha IS NULL
            OR valid_area_ha <= 0
            OR previous_valid_area_ha <= 0
            THEN 'insufficient_data'

        WHEN coverage_percent >= 99
            AND previous_coverage_percent >= 99
            THEN 'near_complete_both_years'

        ELSE 'partial_coverage_comparison'

    END AS comparison_quality

FROM previous_observations;


GRANT SELECT ON analytics.agricultural_change
TO watershed_app;
