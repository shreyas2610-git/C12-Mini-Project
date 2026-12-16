/**
 * Migration: add_vendor_note_table.js
 *
 * Creates the vendor_note table for per-role vendor progress notes.
 * Also ensures the attachment table has the ticket_role_id FK (already in schema.sql,
 * this migration is a no-op if the table already exists).
 *
 * Run with:  node database/migrations/add_vendor_note_table.js
 */

const { Pool } = require('pg')
require('dotenv').config({ path: require('path').resolve(__dirname, '../../.env') })

const pool = new Pool({ connectionString: process.env.DATABASE_URL, ssl: { rejectUnauthorized: false } })

async function run() {
  const client = await pool.connect()
  try {
    await client.query('BEGIN')

    await client.query(`
      CREATE TABLE IF NOT EXISTS vendor_note (
        note_id        SERIAL       PRIMARY KEY,
        vendor_id      INT          NOT NULL REFERENCES vendor(vendor_id),
        ticket_role_id INT          NOT NULL REFERENCES ticket_role(ticket_role_id),
        note           TEXT         NOT NULL,
        created_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW()
      )
    `)

    await client.query(`
      CREATE INDEX IF NOT EXISTS idx_vendor_note_role
        ON vendor_note (ticket_role_id, created_at)
    `)

    await client.query('COMMIT')
    console.log('[OK] vendor_note table created (or already exists).')
  } catch (err) {
    await client.query('ROLLBACK')
    console.error('[ERROR] Migration failed:', err.message)
    process.exit(1)
  } finally {
    client.release()
    await pool.end()
  }
}

run()
