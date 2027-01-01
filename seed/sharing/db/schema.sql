CREATE TABLE share_links (
  link_id TEXT PRIMARY KEY,
  token TEXT,
  vehicle_id TEXT,
  driver_id TEXT,
  expires_at TIMESTAMP
);

CREATE TABLE service_records (
  record_id TEXT PRIMARY KEY,
  vehicle_id TEXT,
  performed_on DATE,
  description TEXT,
  odometer_km REAL
);
