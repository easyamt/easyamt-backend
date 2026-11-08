-- Baseline captured from the EasyAmt Supabase catalog on 2026-11-07.

-- ADR-008: ordered manual SQL migrations; no application data is copied.

-- Existing tables/indexes/triggers are retained. Never run DROP/create_all at startup.

BEGIN;

SET LOCAL search_path = public, pg_catalog;

DO $$ BEGIN IF to_regclass('auth.users') IS NULL THEN RAISE EXCEPTION 'Supabase auth.users is required'; END IF; END $$;

CREATE TABLE IF NOT EXISTS public."documents" (
    "id" uuid DEFAULT gen_random_uuid() NOT NULL,
    "user_id" uuid NOT NULL,
    "file_sha256" varchar(64) NOT NULL,
    "document_type" text,
    "detected_language" varchar(10),
    "output_language" varchar(2) NOT NULL,
    "page_count" integer,
    "has_scanned_pages" boolean DEFAULT false NOT NULL,
    "letter_date" date,
    "receipt_date" date,
    "summary" text,
    "warnings" jsonb DEFAULT '[]'::jsonb NOT NULL,
    "status" varchar(20) DEFAULT 'queued'::character varying NOT NULL,
    "current_stage" varchar(20),
    "error_code" text,
    "analyzed_at" timestamp with time zone,
    "created_at" timestamp with time zone DEFAULT now() NOT NULL,
    "updated_at" timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT "documents_current_stage_check" CHECK (((current_stage IS NULL) OR ((current_stage)::text = ANY ((ARRAY['inspecting'::character varying, 'extracting'::character varying, 'interpreting'::character varying, 'validating'::character varying, 'planning'::character varying, 'persisting'::character varying])::text[])))),
    CONSTRAINT "documents_file_sha256_check" CHECK (((file_sha256)::text ~ '^[0-9a-f]{64}$'::text)),
    CONSTRAINT "documents_id_user_id_key" UNIQUE (id, user_id),
    CONSTRAINT "documents_output_language_check" CHECK (((output_language)::text = ANY ((ARRAY['en'::character varying, 'de'::character varying, 'es'::character varying])::text[]))),
    CONSTRAINT "documents_page_count_check" CHECK (((page_count >= 1) AND (page_count <= 8))),
    CONSTRAINT "documents_pkey" PRIMARY KEY (id),
    CONSTRAINT "documents_status_check" CHECK (((status)::text = ANY ((ARRAY['queued'::character varying, 'processing'::character varying, 'completed'::character varying, 'failed'::character varying])::text[]))),
    CONSTRAINT "documents_user_id_fkey" FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE,
    CONSTRAINT "documents_warnings_check" CHECK ((jsonb_typeof(warnings) = 'array'::text))
);

CREATE TABLE IF NOT EXISTS public."obligations" (
    "id" uuid DEFAULT gen_random_uuid() NOT NULL,
    "document_id" uuid NOT NULL,
    "user_id" uuid NOT NULL,
    "local_key" text NOT NULL,
    "title" text NOT NULL,
    "description" text,
    "consequence" text,
    "required_documents" jsonb DEFAULT '[]'::jsonb NOT NULL,
    "deadline_type" varchar(20),
    "deadline_date" date,
    "deadline_amount" integer,
    "deadline_unit" varchar(20),
    "deadline_anchor" varchar(20),
    "deadline_anchor_date" date,
    "deadline_anchor_text" text,
    "deadline_quote" text,
    "due_date" date,
    "deadline_status" varchar(20) DEFAULT 'none'::character varying NOT NULL,
    "verification" varchar(20),
    "confidence" numeric(5,4),
    "sort_order" integer DEFAULT 0 NOT NULL,
    "created_at" timestamp with time zone DEFAULT now() NOT NULL,
    "updated_at" timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT "chk_absolute_deadline" CHECK ((((deadline_type)::text IS DISTINCT FROM 'absolute'::text) OR (deadline_date IS NOT NULL))),
    CONSTRAINT "chk_relative_deadline" CHECK ((((deadline_type)::text IS DISTINCT FROM 'relative'::text) OR ((deadline_amount IS NOT NULL) AND (deadline_amount > 0) AND (deadline_unit IS NOT NULL) AND (deadline_anchor IS NOT NULL)))),
    CONSTRAINT "fk_obligations_document" FOREIGN KEY (document_id, user_id) REFERENCES documents(id, user_id) ON DELETE CASCADE,
    CONSTRAINT "obligations_confidence_check" CHECK (((confidence IS NULL) OR ((confidence >= (0)::numeric) AND (confidence <= (1)::numeric)))),
    CONSTRAINT "obligations_deadline_anchor_check" CHECK (((deadline_anchor IS NULL) OR ((deadline_anchor)::text = ANY ((ARRAY['receipt'::character varying, 'letter_date'::character varying, 'other'::character varying])::text[])))),
    CONSTRAINT "obligations_deadline_status_check" CHECK (((deadline_status)::text = ANY ((ARRAY['none'::character varying, 'resolved'::character varying, 'needs_anchor'::character varying, 'unresolvable'::character varying])::text[]))),
    CONSTRAINT "obligations_deadline_type_check" CHECK (((deadline_type IS NULL) OR ((deadline_type)::text = ANY ((ARRAY['absolute'::character varying, 'relative'::character varying])::text[])))),
    CONSTRAINT "obligations_deadline_unit_check" CHECK (((deadline_unit IS NULL) OR ((deadline_unit)::text = ANY ((ARRAY['days'::character varying, 'weeks'::character varying, 'months'::character varying, 'business_days'::character varying])::text[])))),
    CONSTRAINT "obligations_document_id_local_key_key" UNIQUE (document_id, local_key),
    CONSTRAINT "obligations_id_document_id_user_id_key" UNIQUE (id, document_id, user_id),
    CONSTRAINT "obligations_id_user_id_key" UNIQUE (id, user_id),
    CONSTRAINT "obligations_pkey" PRIMARY KEY (id),
    CONSTRAINT "obligations_required_documents_check" CHECK ((jsonb_typeof(required_documents) = 'array'::text)),
    CONSTRAINT "obligations_user_id_fkey" FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE,
    CONSTRAINT "obligations_verification_check" CHECK (((verification IS NULL) OR ((verification)::text = ANY ((ARRAY['verified'::character varying, 'page_only'::character varying, 'unverified'::character varying])::text[]))))
);

CREATE TABLE IF NOT EXISTS public."evidence" (
    "id" uuid DEFAULT gen_random_uuid() NOT NULL,
    "document_id" uuid NOT NULL,
    "obligation_id" uuid NOT NULL,
    "user_id" uuid NOT NULL,
    "quote" text NOT NULL,
    "page_number" integer NOT NULL,
    "verification_status" varchar(20) NOT NULL,
    "match_score" numeric(5,4),
    "bounding_boxes" jsonb,
    "created_at" timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT "evidence_bounding_boxes_check" CHECK (((bounding_boxes IS NULL) OR (jsonb_typeof(bounding_boxes) = 'array'::text))),
    CONSTRAINT "evidence_match_score_check" CHECK (((match_score IS NULL) OR ((match_score >= (0)::numeric) AND (match_score <= (1)::numeric)))),
    CONSTRAINT "evidence_page_number_check" CHECK ((page_number > 0)),
    CONSTRAINT "evidence_pkey" PRIMARY KEY (id),
    CONSTRAINT "evidence_user_id_fkey" FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE,
    CONSTRAINT "evidence_verification_status_check" CHECK (((verification_status)::text = ANY ((ARRAY['verified'::character varying, 'page_only'::character varying, 'unverified'::character varying])::text[]))),
    CONSTRAINT "fk_evidence_document" FOREIGN KEY (document_id, user_id) REFERENCES documents(id, user_id) ON DELETE CASCADE,
    CONSTRAINT "fk_evidence_obligation" FOREIGN KEY (obligation_id, document_id, user_id) REFERENCES obligations(id, document_id, user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS public."tasks" (
    "id" uuid DEFAULT gen_random_uuid() NOT NULL,
    "document_id" uuid NOT NULL,
    "obligation_id" uuid,
    "user_id" uuid NOT NULL,
    "title" text NOT NULL,
    "description" text,
    "priority" varchar(10) DEFAULT 'medium'::character varying NOT NULL,
    "is_completed" boolean DEFAULT false NOT NULL,
    "due_date" date,
    "sort_order" integer DEFAULT 0 NOT NULL,
    "completed_at" timestamp with time zone,
    "created_at" timestamp with time zone DEFAULT now() NOT NULL,
    "updated_at" timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT "chk_task_completion" CHECK ((((is_completed = false) AND (completed_at IS NULL)) OR ((is_completed = true) AND (completed_at IS NOT NULL)))),
    CONSTRAINT "fk_tasks_document" FOREIGN KEY (document_id, user_id) REFERENCES documents(id, user_id) ON DELETE CASCADE,
    CONSTRAINT "fk_tasks_obligation" FOREIGN KEY (obligation_id, document_id, user_id) REFERENCES obligations(id, document_id, user_id) ON DELETE SET NULL (obligation_id),
    CONSTRAINT "tasks_id_document_id_user_id_key" UNIQUE (id, document_id, user_id),
    CONSTRAINT "tasks_id_user_id_key" UNIQUE (id, user_id),
    CONSTRAINT "tasks_pkey" PRIMARY KEY (id),
    CONSTRAINT "tasks_priority_check" CHECK (((priority)::text = ANY ((ARRAY['high'::character varying, 'medium'::character varying, 'low'::character varying])::text[]))),
    CONSTRAINT "tasks_user_id_fkey" FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS public."task_dependencies" (
    "task_id" uuid NOT NULL,
    "depends_on_task_id" uuid NOT NULL,
    "document_id" uuid NOT NULL,
    "user_id" uuid NOT NULL,
    "created_at" timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT "chk_no_self_dependency" CHECK ((task_id <> depends_on_task_id)),
    CONSTRAINT "fk_dependency_prerequisite" FOREIGN KEY (depends_on_task_id, document_id, user_id) REFERENCES tasks(id, document_id, user_id) ON DELETE CASCADE,
    CONSTRAINT "fk_dependency_task" FOREIGN KEY (task_id, document_id, user_id) REFERENCES tasks(id, document_id, user_id) ON DELETE CASCADE,
    CONSTRAINT "task_dependencies_pkey" PRIMARY KEY (task_id, depends_on_task_id),
    CONSTRAINT "task_dependencies_user_id_fkey" FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_documents_created_at ON public.documents USING btree (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_documents_global_created_at ON public.documents USING btree (created_at);

CREATE INDEX IF NOT EXISTS idx_documents_status ON public.documents USING btree (user_id, status);

CREATE INDEX IF NOT EXISTS idx_documents_user_id ON public.documents USING btree (user_id);

CREATE INDEX IF NOT EXISTS idx_evidence_document ON public.evidence USING btree (document_id, user_id);

CREATE INDEX IF NOT EXISTS idx_evidence_obligation ON public.evidence USING btree (obligation_id, user_id);

CREATE INDEX IF NOT EXISTS idx_obligations_document ON public.obligations USING btree (document_id, user_id);

CREATE INDEX IF NOT EXISTS idx_obligations_due_date ON public.obligations USING btree (user_id, due_date);

CREATE INDEX IF NOT EXISTS idx_task_dependencies_prerequisite ON public.task_dependencies USING btree (depends_on_task_id, user_id);

CREATE INDEX IF NOT EXISTS idx_tasks_document ON public.tasks USING btree (document_id, user_id);

CREATE INDEX IF NOT EXISTS idx_tasks_due_date ON public.tasks USING btree (user_id, due_date);

CREATE INDEX IF NOT EXISTS idx_tasks_obligation ON public.tasks USING btree (obligation_id, user_id);

DO $migration$ BEGIN IF to_regprocedure('public.set_updated_at()') IS NULL THEN

EXECUTE $definition$CREATE FUNCTION public.set_updated_at() RETURNS trigger LANGUAGE plpgsql AS $body$ BEGIN NEW.updated_at = NOW(); RETURN NEW; END; $body$$definition$;

END IF; END $migration$;

DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgrelid = 'public.documents'::regclass AND tgname = 'trg_documents_updated_at' AND NOT tgisinternal) THEN CREATE TRIGGER trg_documents_updated_at BEFORE UPDATE ON public.documents FOR EACH ROW EXECUTE FUNCTION public.set_updated_at(); END IF; END $$;

DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgrelid = 'public.obligations'::regclass AND tgname = 'trg_obligations_updated_at' AND NOT tgisinternal) THEN CREATE TRIGGER trg_obligations_updated_at BEFORE UPDATE ON public.obligations FOR EACH ROW EXECUTE FUNCTION public.set_updated_at(); END IF; END $$;

DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgrelid = 'public.tasks'::regclass AND tgname = 'trg_tasks_updated_at' AND NOT tgisinternal) THEN CREATE TRIGGER trg_tasks_updated_at BEFORE UPDATE ON public.tasks FOR EACH ROW EXECUTE FUNCTION public.set_updated_at(); END IF; END $$;

COMMIT;

