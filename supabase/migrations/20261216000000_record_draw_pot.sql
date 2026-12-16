-- Record what each draw actually paid out.
-- The organizer may draw before every member has paid; the winner then gets
-- only the contributions that were paid. Older draws keep null (the app
-- shows the full pot for them, as before).
alter table public.draw_results
  add column if not exists pot_amount integer,
  add column if not exists paid_count integer,
  add column if not exists drawn_with_unpaid boolean not null default false;
