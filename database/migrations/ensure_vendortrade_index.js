/**
 * Migration: ensure_vendortrade_index.js
 *
 * Ensures the composite index on vendor_trade(trade_id, vendor_id) exists
 * for fast eligible-vendor lookups during Zone Manager assignment.
 *
 * Run with: node database/migrations/ensure_vendortrade_index.js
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
    await client.query(`
      CREATE INDEX IF NOT EXISTS idx_vendortrade_ranked
        ON vendor_trade (trade_id, vendor_id);
    `);
    console.log('[OK] Index idx_vendortrade_ranked on vendor_trade(trade_id, vendor_id) verified.');
  } catch (err) {
    console.error('[ERROR] Migration failed:', err.message);
    process.exit(1);
  } finally {
    client.release();
    await pool.end();
  }
}

run();
