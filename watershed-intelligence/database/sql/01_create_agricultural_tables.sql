
BEGIN;

-- ==================================================
-- AGRIORBITAL LAB
-- Watershed Intelligence
-- Agricultural database architecture
-- ==================================================


-- --------------------------------------------------
-- 1. Crop classification reference table
-- --------------------------------------------------

CREATE TABLE agriculture.crop_classes (

    class_code SMALLINT PRIMARY KEY,

    class_name TEXT NOT NULL,

    class_name_fr TEXT,

    landcover_group TEXT NOT NULL,

    red SMALLINT NOT NULL,

    green SMALLINT NOT NULL,

    blue SMALLINT NOT NULL,

    rgb_hex VARCHAR(6) NOT NULL,

    CONSTRAINT valid_class_code
        CHECK (class_code BETWEEN 0 AND 255),

    CONSTRAINT valid_rgb_values
        CHECK (
            red BETWEEN 0 AND 255
            AND green BETWEEN 0 AND 255
            AND blue BETWEEN 0 AND 255
        ),

    CONSTRAINT valid_hex_colour
        CHECK (rgb_hex ~ '^[0-9A-Fa-f]{6}$')

);


-- --------------------------------------------------
-- 2. Annual watershed agricultural summary
-- --------------------------------------------------

CREATE TABLE agriculture.annual_summary (

    watershed_id TEXT NOT NULL,

    year INTEGER NOT NULL,

    watershed_area_ha DOUBLE PRECISION NOT NULL,

    valid_area_ha DOUBLE PRECISION NOT NULL,

    valid_pixels BIGINT NOT NULL,

    coverage_percent DOUBLE PRECISION NOT NULL,

    coverage_quality TEXT NOT NULL,

    agricultural_area_ha DOUBLE PRECISION,

    agricultural_percent DOUBLE PRECISION,

    forest_area_ha DOUBLE PRECISION,

    dominant_class_code SMALLINT,

    excluded_pixels BIGINT NOT NULL DEFAULT 0,

    unknown_pixels BIGINT NOT NULL DEFAULT 0,

    masked_pixels BIGINT NOT NULL DEFAULT 0,

    processing_status TEXT NOT NULL,

    PRIMARY KEY (watershed_id, year),

    FOREIGN KEY (watershed_id)
        REFERENCES boundaries.watersheds(watershed_id),

    FOREIGN KEY (dominant_class_code)
        REFERENCES agriculture.crop_classes(class_code),

    CONSTRAINT valid_inventory_year
        CHECK (year >= 2009),

    CONSTRAINT valid_watershed_area
        CHECK (watershed_area_ha > 0),

    CONSTRAINT valid_classified_area
        CHECK (valid_area_ha >= 0),

    CONSTRAINT valid_pixel_counts
        CHECK (
            valid_pixels >= 0
            AND excluded_pixels >= 0
            AND unknown_pixels >= 0
            AND masked_pixels >= 0
        ),

    CONSTRAINT valid_coverage_percent
        CHECK (coverage_percent >= 0),

    CONSTRAINT valid_agricultural_area
        CHECK (agricultural_area_ha >= 0),

    CONSTRAINT valid_agricultural_percent
        CHECK (agricultural_percent BETWEEN 0 AND 100),

    CONSTRAINT valid_forest_area
        CHECK (forest_area_ha >= 0),

    CONSTRAINT valid_coverage_quality
        CHECK (
            coverage_quality IN (
                'near_complete',
                'high_partial',
                'moderate_partial',
                'low_partial',
                'unavailable'
            )
        ),

    CONSTRAINT valid_processing_status
        CHECK (
            processing_status IN (
                'processed',
                'outside_raster_extent',
                'no_valid_pixels',
                'review_unknown_codes'
            )
        ),

    CONSTRAINT consistent_data_availability
        CHECK (
            (
                valid_pixels = 0
                AND valid_area_ha = 0
                AND agricultural_area_ha IS NULL
                AND agricultural_percent IS NULL
                AND forest_area_ha IS NULL
                AND dominant_class_code IS NULL
            )
            OR
            (
                valid_pixels > 0
                AND valid_area_ha > 0
                AND agricultural_area_ha IS NOT NULL
                AND agricultural_percent IS NOT NULL
                AND forest_area_ha IS NOT NULL
            )
        )

);


-- --------------------------------------------------
-- 3. Annual land-cover class statistics
-- --------------------------------------------------

CREATE TABLE agriculture.annual_class_statistics (

    watershed_id TEXT NOT NULL,

    year INTEGER NOT NULL,

    class_code SMALLINT NOT NULL,

    pixel_count BIGINT NOT NULL,

    area_ha DOUBLE PRECISION NOT NULL,

    composition_percent DOUBLE PRECISION NOT NULL,

    PRIMARY KEY (
        watershed_id,
        year,
        class_code
    ),

    FOREIGN KEY (watershed_id, year)
        REFERENCES agriculture.annual_summary(
            watershed_id,
            year
        ),

    FOREIGN KEY (class_code)
        REFERENCES agriculture.crop_classes(class_code),

    CONSTRAINT valid_class_pixel_count
        CHECK (pixel_count > 0),

    CONSTRAINT valid_class_area
        CHECK (area_ha > 0),

    CONSTRAINT valid_class_composition
        CHECK (
            composition_percent > 0
            AND composition_percent <= 100
        )

);


-- --------------------------------------------------
-- 4. Analytical indexes
-- --------------------------------------------------

CREATE INDEX idx_annual_summary_year
ON agriculture.annual_summary (year);


CREATE INDEX idx_annual_summary_agriculture
ON agriculture.annual_summary (
    year,
    agricultural_percent DESC
);


CREATE INDEX idx_annual_class_year_code
ON agriculture.annual_class_statistics (
    year,
    class_code
);


-- --------------------------------------------------
-- 5. Application access permissions
-- --------------------------------------------------

GRANT USAGE
ON SCHEMA agriculture
TO watershed_app;


GRANT SELECT
ON agriculture.crop_classes,
   agriculture.annual_summary,
   agriculture.annual_class_statistics
TO watershed_app;


COMMIT;
