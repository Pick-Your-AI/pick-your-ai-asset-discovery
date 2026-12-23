-- Rollback for database/retention/policy/retention_worker.sql (UAD-E14-WP14, #1065).

SET LOCAL ROLE uad_migrator;

DROP FUNCTION IF EXISTS user_data.retention_sweep(uuid, timestamptz, uuid, boolean);
DROP FUNCTION IF EXISTS user_data.retention_tombstone_id(uuid, uuid);

REVOKE SELECT, DELETE ON user_data.raw_envelopes, user_data.observations FROM uad_retention_worker;
REVOKE SELECT ON user_data.device_variables,
                 user_data.software_installations,
                 user_data.observation_history,
                 user_data.observation_history_monthly
    FROM uad_retention_worker;

RESET ROLE;
