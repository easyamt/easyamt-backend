-- Important locations extracted from candidate document interpretations.
BEGIN;

SET LOCAL search_path = public, pg_catalog;

CREATE TABLE IF NOT EXISTS public."document_locations" (
    "id" uuid DEFAULT gen_random_uuid() NOT NULL,
    "document_id" uuid NOT NULL,
    "user_id" uuid NOT NULL,
    "name" text NOT NULL,
    "category" varchar(30) NOT NULL,
    "address" text,
    "city" varchar(200),
    "country" varchar(100),
    "source_page" integer,
    "source_quote" text,
    "confidence" varchar(10),
    "geocoding_status" varchar(20) NOT NULL,
    "normalized_address" text,
    "latitude" numeric(9,6),
    "longitude" numeric(9,6),
    "sort_order" integer NOT NULL,
    "created_at" timestamp with time zone DEFAULT now() NOT NULL,
    "updated_at" timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT "document_locations_pkey" PRIMARY KEY (id),
    CONSTRAINT "document_locations_document_fk" FOREIGN KEY (document_id, user_id)
        REFERENCES public.documents(id, user_id) ON DELETE CASCADE,
    CONSTRAINT "document_locations_category_check" CHECK (category IN ('public_office', 'court', 'school', 'hospital', 'police', 'other')),
    CONSTRAINT "document_locations_status_check" CHECK (geocoding_status IN ('resolved', 'ambiguous', 'not_found', 'unavailable')),
    CONSTRAINT "document_locations_latitude_check" CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
    CONSTRAINT "document_locations_longitude_check" CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180),
    CONSTRAINT "document_locations_page_check" CHECK (source_page IS NULL OR source_page > 0)
);

CREATE INDEX IF NOT EXISTS "document_locations_owner_idx"
    ON public.document_locations (document_id, user_id, sort_order);

COMMIT;
