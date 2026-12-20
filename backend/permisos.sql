begin;
do $$
declare
  escritor uuid := 'UID_AQUI';
begin
  if not exists (select 1 from auth.users where id = escritor) then
    raise exception 'No existe ese usuario';
  end if;
  alter table public.datos_sensor enable row level security;
  grant select on public.datos_sensor to anon, authenticated;
  grant insert(temp,presion,humedad,id_sensor), update(temp,presion,humedad), delete
    on public.datos_sensor to authenticated;
  create policy biu_lectura on public.datos_sensor for select to anon, authenticated using (true);
  execute format('create policy biu_escritura on public.datos_sensor for all to authenticated
    using ((select auth.uid()) = %L::uuid) with check ((select auth.uid()) = %L::uuid)', escritor, escritor);
  execute format('create policy biu_limite_insert on public.datos_sensor as restrictive
    for insert to anon, authenticated with check ((select auth.uid()) = %L::uuid)', escritor);
  execute format('create policy biu_limite_update on public.datos_sensor as restrictive
    for update to anon, authenticated using ((select auth.uid()) = %L::uuid)
    with check ((select auth.uid()) = %L::uuid)', escritor, escritor);
  execute format('create policy biu_limite_delete on public.datos_sensor as restrictive
    for delete to anon, authenticated using ((select auth.uid()) = %L::uuid)', escritor);
end $$;
commit;
