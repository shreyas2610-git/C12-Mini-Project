require('dotenv').config();
const dns = require('dns');
if (dns.setDefaultResultOrder) {
  dns.setDefaultResultOrder('ipv4first');
}
const { Client } = require('pg');

async function runMigration() {
  let client;
  for (let attempt = 1; attempt <= 6; attempt++) {
    try {
      client = new Client({ connectionString: process.env.DATABASE_URL });
      await client.connect();
      console.log(`Connected on attempt ${attempt}.`);
      break;
    } catch (err) {
      console.log(`Connection attempt ${attempt} failed (${err.code || err.message}). Retrying in 2s...`);
      if (attempt === 6) throw err;
      await new Promise((r) => setTimeout(r, 2000));
    }
  }

  try {
    await client.query('BEGIN');

    // 1. Add needs_priority_review column to complaint table
    console.log('Adding needs_priority_review column to complaint table...');
    await client.query(`
      ALTER TABLE complaint
        ADD COLUMN IF NOT EXISTS needs_priority_review BOOLEAN NOT NULL DEFAULT FALSE;
    `);

    // 2. Ensure 'Other' category exists
    console.log("Ensuring 'Other' category exists...");
    await client.query(`
      INSERT INTO complaint_category (
        name, severity, level, severity_points, response_sla_h, resolution_sla_h, is_sensitive, default_trade_id, is_active
      )
      VALUES ('Other', 'Low'::severity_level, 1, 12, 4, 72, FALSE, NULL, TRUE)
      ON CONFLICT (name) DO NOTHING;
    `);

    // 3. Backfill unconfirmed 'Other' complaints still on Coordinator desk
    console.log("Marking unreviewed 'Other' complaints on Coordinator desk...");
    const res = await client.query(`
      UPDATE complaint c
      SET needs_priority_review = TRUE
      FROM complaint_category cat
      WHERE c.category_id = cat.category_id
        AND LOWER(cat.name) IN ('other', 'others')
        AND c.handler = 'Coordinator'
        AND c.status = 'Reported'
        AND c.confirmed_at IS NULL;
    `);
    console.log(`Backfilled ${res.rowCount} existing 'Other' ticket(s).`);

    await client.query('COMMIT');
    console.log('Migration completed successfully!');
  } catch (err) {
    await client.query('ROLLBACK');
    console.error('Migration failed:', err);
    process.exit(1);
  } finally {
    await client.end();
  }
}

runMigration();
