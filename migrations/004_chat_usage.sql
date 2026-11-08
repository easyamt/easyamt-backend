-- Counter only. No message, history, quote or document content is stored.
BEGIN;
SET LOCAL search_path = public, pg_catalog;

CREATE TABLE IF NOT EXISTS public.chat_usage (
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    usage_date date NOT NULL,
    count integer NOT NULL CHECK (count >= 0),
    PRIMARY KEY (user_id, usage_date)
);
ALTER TABLE public.chat_usage ENABLE ROW LEVEL SECURITY;
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public'
                   AND tablename = 'chat_usage' AND policyname = 'chat_usage_owner') THEN
        CREATE POLICY chat_usage_owner ON public.chat_usage FOR SELECT TO authenticated
            USING (user_id = (SELECT auth.uid()));
    END IF;
END $$;
GRANT SELECT ON public.chat_usage TO authenticated;
GRANT ALL ON public.chat_usage TO service_role;
COMMIT;
