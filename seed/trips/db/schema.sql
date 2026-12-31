CREATE TABLE gps_points (
  point_id TEXT PRIMARY KEY,
  driver_id TEXT,
  lat REAL,
  lon REAL,
  recorded_at TIMESTAMP
);

CREATE TABLE trip_facts (
  trip_id TEXT PRIMARY KEY,
  driver_id TEXT,
  distance_km REAL,
  duration_min REAL,
  road_type TEXT,
  climate_zone TEXT,
  start_cell TEXT,
  business BOOLEAN
);
