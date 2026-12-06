
CREATE OR REPLACE VIEW analytics.agricultural_history AS

SELECT
    w.watershed_id,
    w.watershed_name,
    w.watershed_code,
    w.watershed_level,

    a.year,
    a.watershed_area_ha,
    a.valid_area_ha,
    a.valid_pixels,
    a.coverage_percent,
    a.coverage_quality,

    a.agricultural_area_ha,
    a.agricultural_percent,
    a.forest_area_ha,

    ROUND(
        (
            100.0 * a.forest_area_ha
            / NULLIF(a.valid_area_ha, 0)
        )::numeric,
        4
    ) AS forest_percent,

    c.class_name AS dominant_agricultural_class,

    a.processing_status

FROM agriculture.annual_summary AS a

JOIN boundaries.watersheds AS w
    ON a.watershed_id = w.watershed_id

LEFT JOIN agriculture.crop_classes AS c
    ON a.dominant_class_code = c.class_code;


GRANT USAGE ON SCHEMA analytics
TO watershed_app;

GRANT SELECT ON analytics.agricultural_history
TO watershed_app;
