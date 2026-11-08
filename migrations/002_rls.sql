-- Preserve the inspected owner-only SELECT policies; do not widen them to FOR ALL.

-- Runtime SQL can bypass RLS. Repository ownership filters remain mandatory.

BEGIN;

SET LOCAL search_path = public, pg_catalog;

ALTER TABLE public."documents" ENABLE ROW LEVEL SECURITY;

ALTER TABLE public."obligations" ENABLE ROW LEVEL SECURITY;

ALTER TABLE public."evidence" ENABLE ROW LEVEL SECURITY;

ALTER TABLE public."tasks" ENABLE ROW LEVEL SECURITY;

ALTER TABLE public."task_dependencies" ENABLE ROW LEVEL SECURITY;

DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'documents' AND policyname = 'documents_owner') THEN CREATE POLICY "documents_owner" ON public."documents" FOR SELECT TO "authenticated" USING ((user_id = ( SELECT auth.uid() AS uid))); END IF; END $$;

DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'evidence' AND policyname = 'evidence_owner') THEN CREATE POLICY "evidence_owner" ON public."evidence" FOR SELECT TO "authenticated" USING ((user_id = ( SELECT auth.uid() AS uid))); END IF; END $$;

DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'obligations' AND policyname = 'obligations_owner') THEN CREATE POLICY "obligations_owner" ON public."obligations" FOR SELECT TO "authenticated" USING ((user_id = ( SELECT auth.uid() AS uid))); END IF; END $$;

DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'task_dependencies' AND policyname = 'task_dependencies_owner') THEN CREATE POLICY "task_dependencies_owner" ON public."task_dependencies" FOR SELECT TO "authenticated" USING ((user_id = ( SELECT auth.uid() AS uid))); END IF; END $$;

DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'tasks' AND policyname = 'tasks_owner') THEN CREATE POLICY "tasks_owner" ON public."tasks" FOR SELECT TO "authenticated" USING ((user_id = ( SELECT auth.uid() AS uid))); END IF; END $$;

-- Preserve existing platform grants; only grant the baseline read/admin access here.

GRANT USAGE ON SCHEMA public TO authenticated, service_role;

GRANT SELECT ON public.documents, public.obligations, public.evidence, public.tasks, public.task_dependencies TO authenticated;

GRANT ALL ON public.documents, public.obligations, public.evidence, public.tasks, public.task_dependencies TO service_role;

COMMIT;

