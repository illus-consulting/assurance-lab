CREATE TABLE vehicles (
  vehicle_id TEXT PRIMARY KEY,
  vin TEXT,
  make TEXT,
  model TEXT,
  model_year INTEGER,
  odometer_km REAL
);

CREATE TABLE recalls (
  recall_id TEXT PRIMARY KEY,
  make TEXT,
  model TEXT,
  model_year INTEGER,
  component TEXT
);

CREATE TABLE risk_scores (
  vehicle_id TEXT,
  component TEXT,
  risk REAL
);
