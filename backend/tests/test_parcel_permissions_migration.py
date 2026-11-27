"""Static migration regression checks. No SQL is executed by pytest."""

from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = ROOT / "supabase" / "migrations"


def _sql(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    return " ".join(re.sub(r"--[^\n]*", "", text).lower().split())


def test_client_parcel_and_audit_writes_are_revoked_at_both_grant_levels():
    sql = _sql(MIGRATIONS / "20261125000003_lock_parcel_client_writes.sql")
    assert sql.startswith("begin;")
    assert sql.endswith("commit;")
    assert (
        "revoke insert, update, delete, truncate, references, trigger on table "
        "public.parcels, public.parcel_audit_logs from public, anon, authenticated;" in sql
    )
    assert "array['public.parcels'::regclass, 'public.parcel_audit_logs'::regclass]" in sql
    assert "attrelid = target and attnum > 0 and not attisdropped" in sql
    assert (
        "revoke insert (%2$s), update (%2$s), references (%2$s) "
        "on table %1$s from public, anon, authenticated" in sql
    )


def test_migration_fails_closed_for_reachable_roles_with_mutation_privileges():
    sql = _sql(MIGRATIONS / "20261125000003_lock_parcel_client_writes.sql")
    assert "pg_has_role('anon', r.oid, 'member')" in sql
    assert "pg_has_role('authenticated', r.oid, 'member')" in sql
    assert "has_table_privilege(client_role.oid, target, 'delete, truncate, trigger')" in sql
    assert "has_any_column_privilege(client_role.oid, target, 'insert, update, references')" in sql
    assert "has_function_privilege(client_role.oid, p.oid, 'execute')" in sql
    assert "client_role.rolsuper or client_role.rolbypassrls" in sql
    assert "relowner = client_role.oid" in sql
    assert sql.count("raise exception") == 2


def test_client_read_policies_and_rpc_grants_are_preserved():
    rls = _sql(MIGRATIONS / "20261124000002_rls_policies.sql")
    assert "recipient_id = public.get_my_student_id() or public.is_staff_or_admin()" in rls
    assert 'create policy "audit_logs_select_policy" on public.parcel_audit_logs for select using (public.is_admin())' in rls
    sql = _sql(MIGRATIONS / "20261125000003_lock_parcel_client_writes.sql")
    drops = re.findall(r'drop policy if exists "(\w+)" on ([\w.]+);', sql)
    assert drops == [
        ("parcels_insert_policy", "public.parcels"),
        ("parcels_update_policy", "public.parcels"),
    ]
    assert "revoke select" not in sql
    for prefix, rpc in (
        ("20261125000001", "register_parcel_with_audit"),
        ("20261125000002", "update_parcel_status_with_audit"),
    ):
        original = _sql(next(MIGRATIONS.glob(f"{prefix}_*.sql")))
        assert re.search(rf"grant execute on function public\.{rpc}\(.*?\) to service_role;", original)
        assert re.search(rf"revoke all on function public\.{rpc}\(.*?\) from public, anon, authenticated;", original)
        assert f"'{rpc}'" in sql
