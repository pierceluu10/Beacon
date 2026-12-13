-- Requests for more credit, oldest first, and the one call that grants a device its share again:
--   select * from credit_requests;
--   select grant_credit('<device id>');
create view public.credit_requests with (security_invoker = true) as
  select id, spent_usd, speech_characters, credit_requested_at, created_at
  from public.devices where credit_requested_at is not null order by credit_requested_at;

-- Returns how many devices were granted: 0 means the id is not a device.
create function public.grant_credit(device uuid) returns bigint
language sql security definer set search_path = '' as $$
  with granted as (
    update public.devices set spent_usd = 0, speech_characters = 0, credit_requested_at = null where id = device
    returning 1
  )
  select count(*) from granted;
$$;
revoke execute on function public.grant_credit(uuid) from public, anon, authenticated;
