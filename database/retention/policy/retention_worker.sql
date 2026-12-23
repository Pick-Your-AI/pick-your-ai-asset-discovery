-- E14-14 transactional retention deletion worker (UAD-E14-WP14, #1065).
-- Contract: docs/architecture/contracts/e14-14-retention-policy.md, sections 4, 5, 6.1, 8.
--
-- Apply after database/migrations/consolidated/0000..0012 and
-- database/retention/policy/retention_decision.sql. Not numbered yet; kept
-- separate from 0000..0012 so verify_consolidated.py's EXPECTED_FILES stays
-- unchanged. Rollback: retention_worker_rollback.sql.
--
-- Least privilege: uad_retention_worker gets column-scoped SELECT (excluding
-- raw_value and normalized_value payloads) and DELETE only on raw_envelopes and
-- observations, plus envelope_id/tenant_id reference checks on child tables.
-- Tombstones and audit counts remain append-only (SELECT, INSERT only).

SET LOCAL ROLE uad_migrator;

GRANT SELECT (envelope_id, tenant_id, device_id, source_id, source_record_id, ingested_at, payload_sha256),
      DELETE ON user_data.raw_envelopes TO uad_retention_worker;
GRANT SELECT (observation_id, tenant_id, device_id, envelope_id, source_id, source_record_id, ingested_at),
      DELETE ON user_data.observations TO uad_retention_worker;
GRANT SELECT (tenant_id, envelope_id)
    ON user_data.device_variables,
       user_data.software_installations,
       user_data.observation_history,
       user_data.observation_history_monthly
    TO uad_retention_worker;

-- Deterministic RFC 4122 UUIDv5 matching Python's
-- uuid.uuid5(UUID("5b0f7c1e-9a52-4c1e-8d43-e14140001081"), f"{tenant_id}:{record_id}")
-- without requiring pgcrypto or uuid-ossp.
CREATE FUNCTION user_data.retention_tombstone_id(
    p_tenant_id uuid,
    p_record_id uuid
) RETURNS uuid
LANGUAGE plpgsql
IMMUTABLE
STRICT
SECURITY INVOKER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_msg bytea;
    v_bit_len bigint;
    v_pad_zeroes integer;
    v_padded bytea;
    v_h0 bigint := 1732584193;   -- 0x67452301
    v_h1 bigint := 4023233417;   -- 0xefcdab89
    v_h2 bigint := 2562383102;   -- 0x98badcfe
    v_h3 bigint := 271733878;    -- 0x10325476
    v_h4 bigint := 3285377520;   -- 0xc3d2e1f0
    v_mask bigint := 4294967295; -- 0xffffffff
    v_w bigint[];
    v_a bigint;
    v_b bigint;
    v_c bigint;
    v_d bigint;
    v_e bigint;
    v_f bigint;
    v_k bigint;
    v_x bigint;
    v_temp bigint;
    v_chunks integer;
    v_off integer;
    v_i integer;
    v_hex text;
BEGIN
    v_msg := decode('5b0f7c1e9a524c1e8d43e14140001081', 'hex')
             || convert_to(p_tenant_id::text || ':' || p_record_id::text, 'UTF8');
    v_bit_len := octet_length(v_msg)::bigint * 8;
    v_pad_zeroes := (56 - ((octet_length(v_msg) + 1) % 64) + 64) % 64;
    v_padded := v_msg || decode('80', 'hex') || decode(repeat('00', v_pad_zeroes), 'hex')
                || decode(lpad(to_hex(v_bit_len), 16, '0'), 'hex');
    v_chunks := octet_length(v_padded) / 64;

    FOR v_off IN 0..(v_chunks - 1) LOOP
        v_w := ARRAY[]::bigint[];
        FOR v_i IN 0..15 LOOP
            v_w := array_append(
                v_w,
                (get_byte(v_padded, v_off * 64 + v_i * 4)::bigint << 24)
                | (get_byte(v_padded, v_off * 64 + v_i * 4 + 1)::bigint << 16)
                | (get_byte(v_padded, v_off * 64 + v_i * 4 + 2)::bigint << 8)
                | get_byte(v_padded, v_off * 64 + v_i * 4 + 3)::bigint
            );
        END LOOP;
        FOR v_i IN 16..79 LOOP
            v_x := v_w[v_i - 3 + 1] # v_w[v_i - 8 + 1] # v_w[v_i - 14 + 1] # v_w[v_i - 16 + 1];
            v_w := array_append(v_w, ((v_x << 1) | (v_x >> 31)) & v_mask);
        END LOOP;

        v_a := v_h0;
        v_b := v_h1;
        v_c := v_h2;
        v_d := v_h3;
        v_e := v_h4;

        FOR v_i IN 0..79 LOOP
            IF v_i < 20 THEN
                v_f := (v_b & v_c) | (((~v_b) & v_mask) & v_d);
                v_k := 1518500249; -- 0x5a827999
            ELSIF v_i < 40 THEN
                v_f := v_b # v_c # v_d;
                v_k := 1859775393; -- 0x6ed9eba1
            ELSIF v_i < 60 THEN
                v_f := (v_b & v_c) | (v_b & v_d) | (v_c & v_d);
                v_k := 2400959708; -- 0x8f1bbcdc
            ELSE
                v_f := v_b # v_c # v_d;
                v_k := 3395469782; -- 0xca62c1d6
            END IF;
            v_temp := (((v_a << 5) | (v_a >> 27)) + v_f + v_e + v_k + v_w[v_i + 1]) & v_mask;
            v_e := v_d;
            v_d := v_c;
            v_c := ((v_b << 30) | (v_b >> 2)) & v_mask;
            v_b := v_a;
            v_a := v_temp;
        END LOOP;

        v_h0 := (v_h0 + v_a) & v_mask;
        v_h1 := (v_h1 + v_b) & v_mask;
        v_h2 := (v_h2 + v_c) & v_mask;
        v_h3 := (v_h3 + v_d) & v_mask;
        v_h4 := (v_h4 + v_e) & v_mask;
    END LOOP;

    -- Set RFC 4122 version 5 (0x50) and variant 10xx (0x80).
    v_h1 := (v_h1 & 4294905855) | 20480;       -- clear nibble 12..15, set 0x5000
    v_h2 := (v_h2 & 1073741823) | 2147483648;  -- clear top 2 bits, set 0x80000000

    v_hex := lpad(to_hex(v_h0), 8, '0')
          || lpad(to_hex(v_h1), 8, '0')
          || lpad(to_hex(v_h2), 8, '0')
          || lpad(to_hex(v_h3), 8, '0');
    RETURN v_hex::uuid;
END
$$;

-- Transactional retention sweep for one tenant at timestamp p_at.
-- Calls user_data.retention_decide() for projected_history (observations) and
-- raw_data (raw_envelopes). Uses pure local variables (no temp-table DDL) so
-- dry_run=true never triggers uad_inv_ddl or catalog writes. When p_dry_run is
-- false, acquires a per-tenant transaction advisory lock, deletes expired rows
-- (checking IF FOUND), writes payload-free tombstones and audit counts
-- atomically in the caller's transaction.
CREATE FUNCTION user_data.retention_sweep(
    p_tenant_id uuid,
    p_at timestamptz,
    p_run_id uuid DEFAULT gen_random_uuid(),
    p_dry_run boolean DEFAULT true
) RETURNS TABLE (
    record_class text,
    action text,
    record_count integer
)
LANGUAGE plpgsql
VOLATILE
SECURITY INVOKER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_policy_count integer;
    v_obs_rec record;
    v_env_rec record;
    v_dry_deleted_obs_ids uuid[] := ARRAY[]::uuid[];
    v_proj_expired_consent integer := 0;
    v_proj_expired_ttl integer := 0;
    v_proj_held integer := 0;
    v_proj_retained integer := 0;
    v_raw_expired_consent integer := 0;
    v_raw_expired_ttl integer := 0;
    v_raw_held integer := 0;
    v_raw_retained integer := 0;
    v_cls text;
    v_act text;
    v_cnt integer;
BEGIN
    IF p_tenant_id IS NULL OR p_at IS NULL OR p_run_id IS NULL OR p_dry_run IS NULL THEN
        RAISE EXCEPTION 'retention_sweep: tenant_id, at, run_id and dry_run are required'
            USING ERRCODE = 'null_value_not_allowed';
    END IF;

    -- Fail closed: all four retention classes must be visible under forced RLS.
    SELECT count(*) INTO v_policy_count
      FROM user_data.retention_policies
     WHERE tenant_id = p_tenant_id;
    IF v_policy_count <> 4 THEN
        RAISE EXCEPTION 'retention_sweep: no complete retention policy for tenant %', p_tenant_id
            USING ERRCODE = 'raise_exception';
    END IF;

    IF p_dry_run THEN
        FOR v_obs_rec IN
            SELECT o.observation_id,
                   user_data.retention_decide(
                       p_tenant_id, 'projected_history', o.observation_id, o.device_id, o.ingested_at, p_at
                   ) AS dec
              FROM user_data.observations o
             WHERE o.tenant_id = p_tenant_id
             ORDER BY o.observation_id
        LOOP
            IF v_obs_rec.dec = 'expired_consent' THEN
                v_proj_expired_consent := v_proj_expired_consent + 1;
                v_dry_deleted_obs_ids := array_append(v_dry_deleted_obs_ids, v_obs_rec.observation_id);
            ELSIF v_obs_rec.dec = 'expired_ttl' THEN
                v_proj_expired_ttl := v_proj_expired_ttl + 1;
                v_dry_deleted_obs_ids := array_append(v_dry_deleted_obs_ids, v_obs_rec.observation_id);
            ELSIF v_obs_rec.dec = 'held' THEN
                v_proj_held := v_proj_held + 1;
            ELSE
                v_proj_retained := v_proj_retained + 1;
            END IF;
        END LOOP;

        FOR v_env_rec IN
            SELECT e.envelope_id,
                   user_data.retention_decide(
                       p_tenant_id, 'raw_data', e.envelope_id, e.device_id, e.ingested_at, p_at
                   ) AS dec,
                   (
                       EXISTS (
                           SELECT 1 FROM user_data.observations o
                            WHERE o.tenant_id = e.tenant_id AND o.envelope_id = e.envelope_id
                              AND NOT (o.observation_id = ANY (v_dry_deleted_obs_ids))
                       )
                       OR EXISTS (SELECT 1 FROM user_data.device_variables dv WHERE dv.tenant_id = e.tenant_id AND dv.envelope_id = e.envelope_id)
                       OR EXISTS (SELECT 1 FROM user_data.software_installations si WHERE si.tenant_id = e.tenant_id AND si.envelope_id = e.envelope_id)
                       OR EXISTS (SELECT 1 FROM user_data.observation_history oh WHERE oh.tenant_id = e.tenant_id AND oh.envelope_id = e.envelope_id)
                       OR EXISTS (SELECT 1 FROM user_data.observation_history_monthly ohm WHERE ohm.tenant_id = e.tenant_id AND ohm.envelope_id = e.envelope_id)
                   ) AS has_child_ref
              FROM user_data.raw_envelopes e
             WHERE e.tenant_id = p_tenant_id
             ORDER BY e.envelope_id
        LOOP
            IF v_env_rec.dec IN ('expired_ttl', 'expired_consent') AND v_env_rec.has_child_ref THEN
                v_raw_retained := v_raw_retained + 1;
            ELSIF v_env_rec.dec = 'expired_consent' THEN
                v_raw_expired_consent := v_raw_expired_consent + 1;
            ELSIF v_env_rec.dec = 'expired_ttl' THEN
                v_raw_expired_ttl := v_raw_expired_ttl + 1;
            ELSIF v_env_rec.dec = 'held' THEN
                v_raw_held := v_raw_held + 1;
            ELSE
                v_raw_retained := v_raw_retained + 1;
            END IF;
        END LOOP;
    ELSE
        -- Serialize concurrent commit sweeps for the same tenant so audit_counts
        -- and tombstones reflect exact committed deletions.
        PERFORM pg_advisory_xact_lock(hashtextextended(p_tenant_id::text, 1065));

        -- 1. Decide, delete, and tombstone expired projected_history (observations)
        --    first so unheld/expired raw_envelopes lose their observation FK ref.
        FOR v_obs_rec IN
            SELECT o.observation_id,
                   o.device_id,
                   o.envelope_id,
                   o.source_id,
                   o.source_record_id,
                   e.payload_sha256,
                   user_data.retention_decide(
                       p_tenant_id, 'projected_history', o.observation_id, o.device_id, o.ingested_at, p_at
                   ) AS dec
              FROM user_data.observations o
              JOIN user_data.raw_envelopes e
                ON e.tenant_id = o.tenant_id AND e.envelope_id = o.envelope_id
             WHERE o.tenant_id = p_tenant_id
             ORDER BY o.observation_id
        LOOP
            IF v_obs_rec.dec IN ('expired_ttl', 'expired_consent') THEN
                DELETE FROM user_data.observations
                 WHERE tenant_id = p_tenant_id AND observation_id = v_obs_rec.observation_id;
                IF FOUND THEN
                    INSERT INTO user_data.retention_tombstones (
                        tombstone_id, tenant_id, record_class, record_id,
                        device_id, source_id, source_record_id,
                        payload_sha256, reason, effective_at
                    )
                    VALUES (
                        user_data.retention_tombstone_id(p_tenant_id, v_obs_rec.observation_id),
                        p_tenant_id, 'projected_history', v_obs_rec.observation_id,
                        v_obs_rec.device_id, v_obs_rec.source_id, v_obs_rec.source_record_id,
                        v_obs_rec.payload_sha256, v_obs_rec.dec, p_at
                    )
                    ON CONFLICT (tenant_id, record_id) DO NOTHING;
                    IF v_obs_rec.dec = 'expired_consent' THEN
                        v_proj_expired_consent := v_proj_expired_consent + 1;
                    ELSE
                        v_proj_expired_ttl := v_proj_expired_ttl + 1;
                    END IF;
                END IF;
            ELSIF v_obs_rec.dec = 'held' THEN
                v_proj_held := v_proj_held + 1;
            ELSE
                v_proj_retained := v_proj_retained + 1;
            END IF;
        END LOOP;

        -- 2. Decide, delete, and tombstone expired raw_data (raw_envelopes) that
        --    have no remaining referencing child rows.
        FOR v_env_rec IN
            SELECT e.envelope_id,
                   e.device_id,
                   e.source_id,
                   e.source_record_id,
                   e.payload_sha256,
                   user_data.retention_decide(
                       p_tenant_id, 'raw_data', e.envelope_id, e.device_id, e.ingested_at, p_at
                   ) AS dec,
                   (
                       EXISTS (SELECT 1 FROM user_data.observations o WHERE o.tenant_id = e.tenant_id AND o.envelope_id = e.envelope_id)
                       OR EXISTS (SELECT 1 FROM user_data.device_variables dv WHERE dv.tenant_id = e.tenant_id AND dv.envelope_id = e.envelope_id)
                       OR EXISTS (SELECT 1 FROM user_data.software_installations si WHERE si.tenant_id = e.tenant_id AND si.envelope_id = e.envelope_id)
                       OR EXISTS (SELECT 1 FROM user_data.observation_history oh WHERE oh.tenant_id = e.tenant_id AND oh.envelope_id = e.envelope_id)
                       OR EXISTS (SELECT 1 FROM user_data.observation_history_monthly ohm WHERE ohm.tenant_id = e.tenant_id AND ohm.envelope_id = e.envelope_id)
                   ) AS has_child_ref
              FROM user_data.raw_envelopes e
             WHERE e.tenant_id = p_tenant_id
             ORDER BY e.envelope_id
        LOOP
            IF v_env_rec.dec IN ('expired_ttl', 'expired_consent') AND NOT v_env_rec.has_child_ref THEN
                DELETE FROM user_data.raw_envelopes
                 WHERE tenant_id = p_tenant_id AND envelope_id = v_env_rec.envelope_id;
                IF FOUND THEN
                    INSERT INTO user_data.retention_tombstones (
                        tombstone_id, tenant_id, record_class, record_id,
                        device_id, source_id, source_record_id,
                        payload_sha256, reason, effective_at
                    )
                    VALUES (
                        user_data.retention_tombstone_id(p_tenant_id, v_env_rec.envelope_id),
                        p_tenant_id, 'raw_data', v_env_rec.envelope_id,
                        v_env_rec.device_id, v_env_rec.source_id, v_env_rec.source_record_id,
                        v_env_rec.payload_sha256, v_env_rec.dec, p_at
                    )
                    ON CONFLICT (tenant_id, record_id) DO NOTHING;
                    IF v_env_rec.dec = 'expired_consent' THEN
                        v_raw_expired_consent := v_raw_expired_consent + 1;
                    ELSE
                        v_raw_expired_ttl := v_raw_expired_ttl + 1;
                    END IF;
                END IF;
            ELSIF v_env_rec.dec IN ('expired_ttl', 'expired_consent') AND v_env_rec.has_child_ref THEN
                v_raw_retained := v_raw_retained + 1;
            ELSIF v_env_rec.dec = 'held' THEN
                v_raw_held := v_raw_held + 1;
            ELSE
                v_raw_retained := v_raw_retained + 1;
            END IF;
        END LOOP;
    END IF;

    -- Emit deterministic sorted (record_class, action, record_count) rows and,
    -- when committing, insert into retention_audit_counts in the same transaction.
    FOR v_cls, v_act, v_cnt IN
        VALUES
            ('projected_history', 'expired_consent', v_proj_expired_consent),
            ('projected_history', 'expired_ttl', v_proj_expired_ttl),
            ('projected_history', 'held', v_proj_held),
            ('projected_history', 'retained', v_proj_retained),
            ('raw_data', 'expired_consent', v_raw_expired_consent),
            ('raw_data', 'expired_ttl', v_raw_expired_ttl),
            ('raw_data', 'held', v_raw_held),
            ('raw_data', 'retained', v_raw_retained)
    LOOP
        IF v_cnt > 0 THEN
            IF NOT p_dry_run THEN
                INSERT INTO user_data.retention_audit_counts (
                    run_id, run_at, tenant_id, record_class, action, record_count
                )
                VALUES (p_run_id, p_at, p_tenant_id, v_cls, v_act, v_cnt);
            END IF;
            record_class := v_cls;
            action := v_act;
            record_count := v_cnt;
            RETURN NEXT;
        END IF;
    END LOOP;
END
$$;

REVOKE ALL ON FUNCTION user_data.retention_tombstone_id(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION user_data.retention_tombstone_id(uuid, uuid)
    TO uad_retention_worker;

REVOKE ALL ON FUNCTION user_data.retention_sweep(uuid, timestamptz, uuid, boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION user_data.retention_sweep(uuid, timestamptz, uuid, boolean)
    TO uad_retention_worker;

RESET ROLE;
