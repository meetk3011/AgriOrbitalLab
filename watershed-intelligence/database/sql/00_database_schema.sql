--
-- PostgreSQL database dump
--

\restrict lUhVnMzvVenW17C6Mg03jUawXVBAWBDi3cWezWb5jGeMjZK3ydJJJazlbRo5GQs

-- Dumped from database version 18.4
-- Dumped by pg_dump version 18.4

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: agriculture; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA agriculture;


--
-- Name: analytics; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA analytics;


--
-- Name: boundaries; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA boundaries;


--
-- Name: hydrology; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA hydrology;


--
-- Name: terrain; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA terrain;


--
-- Name: water_quality; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA water_quality;


--
-- Name: postgis; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA public;


--
-- Name: EXTENSION postgis; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION postgis IS 'PostGIS geometry and geography spatial types and functions';


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: watersheds; Type: TABLE; Schema: boundaries; Owner: -
--

CREATE TABLE boundaries.watersheds (
    watershed_id text NOT NULL,
    ogf_id bigint NOT NULL,
    watershed_name text NOT NULL,
    watershed_code text NOT NULL,
    watershed_level text NOT NULL,
    area_hectare double precision NOT NULL,
    geometry public.geometry(MultiPolygon,4326) NOT NULL,
    geometry_web public.geometry(MultiPolygon,4326) NOT NULL,
    geometry_overview public.geometry(MultiPolygon,4326) NOT NULL,
    CONSTRAINT valid_watershed_area CHECK ((area_hectare >= (0)::double precision)),
    CONSTRAINT valid_watershed_id CHECK ((watershed_id = ((watershed_level || '_'::text) || (ogf_id)::text))),
    CONSTRAINT valid_watershed_level CHECK ((watershed_level = ANY (ARRAY['tertiary'::text, 'quaternary'::text])))
);


--
-- Name: watershed_area; Type: MATERIALIZED VIEW; Schema: analytics; Owner: -
--

CREATE MATERIALIZED VIEW analytics.watershed_area AS
 WITH areas AS (
         SELECT watersheds.watershed_id,
            watersheds.watershed_level,
            watersheds.watershed_name,
            (watersheds.area_hectare / (100)::double precision) AS source_area_km2,
            (public.st_area((watersheds.geometry)::public.geography) / (1000000)::double precision) AS calculated_area_km2
           FROM boundaries.watersheds
        ), comparison AS (
         SELECT areas.watershed_id,
            areas.watershed_level,
            areas.watershed_name,
            areas.source_area_km2,
            areas.calculated_area_km2,
            (((areas.calculated_area_km2 - areas.source_area_km2) / NULLIF(areas.source_area_km2, (0)::double precision)) * (100)::double precision) AS difference_percent
           FROM areas
        )
 SELECT watershed_id,
    watershed_level,
    watershed_name,
    source_area_km2,
    calculated_area_km2,
    difference_percent,
        CASE
            WHEN (difference_percent IS NULL) THEN 'undefined'::text
            WHEN (abs(difference_percent) <= (1)::double precision) THEN 'consistent'::text
            WHEN (abs(difference_percent) <= (10)::double precision) THEN 'moderate_discrepancy'::text
            ELSE 'major_discrepancy'::text
        END AS area_quality_flag
   FROM comparison
  WITH NO DATA;


--
-- Name: watershed_hierarchy; Type: MATERIALIZED VIEW; Schema: boundaries; Owner: -
--

CREATE MATERIALIZED VIEW boundaries.watershed_hierarchy AS
 WITH child_areas AS MATERIALIZED (
         SELECT watersheds.watershed_id,
            public.st_area(public.st_transform(watersheds.geometry, 6933)) AS area_m2
           FROM boundaries.watersheds
          WHERE (watersheds.watershed_level = 'quaternary'::text)
        ), spatial_overlaps AS MATERIALIZED (
         SELECT q.watershed_id AS quaternary_id,
            t.watershed_id AS tertiary_id,
            (((100.0)::double precision * public.st_area(public.st_transform(public.st_collectionextract(public.st_intersection(q.geometry, t.geometry), 3), 6933))) / NULLIF(a.area_m2, (0)::double precision)) AS overlap_percent
           FROM ((boundaries.watersheds q
             JOIN child_areas a ON ((q.watershed_id = a.watershed_id)))
             JOIN boundaries.watersheds t ON (public.st_intersects(q.geometry, t.geometry)))
          WHERE ((q.watershed_level = 'quaternary'::text) AND (t.watershed_level = 'tertiary'::text))
        ), ranked AS (
         SELECT spatial_overlaps.quaternary_id,
            spatial_overlaps.tertiary_id,
            spatial_overlaps.overlap_percent,
            row_number() OVER (PARTITION BY spatial_overlaps.quaternary_id ORDER BY spatial_overlaps.overlap_percent DESC, spatial_overlaps.tertiary_id) AS overlap_rank
           FROM spatial_overlaps
          WHERE (spatial_overlaps.overlap_percent > (0)::double precision)
        ), matches AS (
         SELECT a.watershed_id AS quaternary_id,
            r1.tertiary_id AS candidate_tertiary_id,
            r1.overlap_percent,
            COALESCE(r2.overlap_percent, (0)::double precision) AS second_overlap_percent
           FROM ((child_areas a
             LEFT JOIN ranked r1 ON (((a.watershed_id = r1.quaternary_id) AND (r1.overlap_rank = 1))))
             LEFT JOIN ranked r2 ON (((a.watershed_id = r2.quaternary_id) AND (r2.overlap_rank = 2))))
        )
 SELECT quaternary_id,
    candidate_tertiary_id,
    overlap_percent,
    second_overlap_percent,
        CASE
            WHEN ((overlap_percent >= (95)::double precision) AND (second_overlap_percent < (5)::double precision)) THEN candidate_tertiary_id
            ELSE NULL::text
        END AS tertiary_id,
        CASE
            WHEN (candidate_tertiary_id IS NULL) THEN 'unmatched'::text
            WHEN ((overlap_percent >= (95)::double precision) AND (second_overlap_percent < (5)::double precision)) THEN 'high_overlap'::text
            ELSE 'review_required'::text
        END AS relationship_status
   FROM matches
  WITH NO DATA;


--
-- Name: watersheds unique_watershed_feature; Type: CONSTRAINT; Schema: boundaries; Owner: -
--

ALTER TABLE ONLY boundaries.watersheds
    ADD CONSTRAINT unique_watershed_feature UNIQUE (watershed_level, ogf_id);


--
-- Name: watersheds watersheds_pkey; Type: CONSTRAINT; Schema: boundaries; Owner: -
--

ALTER TABLE ONLY boundaries.watersheds
    ADD CONSTRAINT watersheds_pkey PRIMARY KEY (watershed_id);


--
-- Name: idx_watershed_area_id; Type: INDEX; Schema: analytics; Owner: -
--

CREATE UNIQUE INDEX idx_watershed_area_id ON analytics.watershed_area USING btree (watershed_id);


--
-- Name: idx_hierarchy_quaternary; Type: INDEX; Schema: boundaries; Owner: -
--

CREATE UNIQUE INDEX idx_hierarchy_quaternary ON boundaries.watershed_hierarchy USING btree (quaternary_id);


--
-- Name: idx_hierarchy_tertiary; Type: INDEX; Schema: boundaries; Owner: -
--

CREATE INDEX idx_hierarchy_tertiary ON boundaries.watershed_hierarchy USING btree (tertiary_id);


--
-- Name: idx_watersheds_geometry; Type: INDEX; Schema: boundaries; Owner: -
--

CREATE INDEX idx_watersheds_geometry ON boundaries.watersheds USING gist (geometry);


--
-- Name: SCHEMA analytics; Type: ACL; Schema: -; Owner: -
--

GRANT USAGE ON SCHEMA analytics TO watershed_app;


--
-- Name: SCHEMA boundaries; Type: ACL; Schema: -; Owner: -
--

GRANT USAGE ON SCHEMA boundaries TO watershed_app;


--
-- Name: TABLE watersheds; Type: ACL; Schema: boundaries; Owner: -
--

GRANT SELECT ON TABLE boundaries.watersheds TO watershed_app;


--
-- Name: TABLE watershed_area; Type: ACL; Schema: analytics; Owner: -
--

GRANT SELECT ON TABLE analytics.watershed_area TO watershed_app;


--
-- Name: TABLE watershed_hierarchy; Type: ACL; Schema: boundaries; Owner: -
--

GRANT SELECT ON TABLE boundaries.watershed_hierarchy TO watershed_app;


--
-- PostgreSQL database dump complete
--

\unrestrict lUhVnMzvVenW17C6Mg03jUawXVBAWBDi3cWezWb5jGeMjZK3ydJJJazlbRo5GQs

