/**
 * Migration: add_gm_admin_and_param_overrides.js
 *
 * Adds per-category parameter overrides (`parameter_override`), backfills
 * vendor `max_concurrent_jobs` / `active_load`, and syncs zone manager links.
 *
 * Run with: node database/migrations/add_gm_admin_and_param_overrides.js
 */

const { Pool } = require('pg');
const path = require('path');
require('dotenv').config({ path: path.resolve(__dirname, '../../.env') });

const pool = new Pool({
  connectionString: process.env.DATABASE_URL,
  ssl: { rejectUnauthorized: false },
});

async function run() {
  const client = await pool.connect();
  try {
    await client.query('BEGIN');

    // 1. Per-category parameter overrides (tracks updated_by and updated_at)
    await client.query(`
      CREATE TABLE IF NOT EXISTS parameter_override (
        override_id  SERIAL       PRIMARY KEY,
        param_key    VARCHAR(80)  NOT NULL REFERENCES parameter(param_key) ON DELETE CASCADE,
        category_id  INT          NOT NULL REFERENCES complaint_category(category_id) ON DELETE CASCADE,
        param_value  TEXT         NOT NULL,
        updated_by   INT          NOT NULL REFERENCES "user"(user_id),
        updated_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
        UNIQUE (param_key, category_id)
      );
    `);

    await client.query(`
      CREATE INDEX IF NOT EXISTS idx_param_override_key_cat
        ON parameter_override (param_key, category_id);
    `);

    // 2. Backfill vendor capacity/active_load defaults where null
    await client.query(`
      UPDATE vendor
      SET
        max_concurrent_jobs = COALESCE(max_concurrent_jobs, GREATEST(capacity, 1), 3),
        active_load         = COALESCE(active_load, 0)
      WHERE max_concurrent_jobs IS NULL OR active_load IS NULL;
    `);

    // 3. Sync zone zm_user_id and zone_manager_id
    await client.query(`
      UPDATE zone
      SET
        zm_user_id      = COALESCE(zm_user_id, zone_manager_id),
        zone_manager_id = COALESCE(zone_manager_id, zm_user_id)
      WHERE zm_user_id IS DISTINCT FROM zone_manager_id;
    `);

    await client.query('COMMIT');
    console.log('[OK] GM Admin & parameter_override migration applied successfully.');
  } catch (err) {
    await client.query('ROLLBACK');
    console.error('[ERROR] Migration failed:', err.message);
    process.exit(1);
  } finally {
    client.release();
    await pool.end();
  }
}

run();
