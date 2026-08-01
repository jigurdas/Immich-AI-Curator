# Database Schema (initial)

## assets
- id: text primary key
- immich_id: text
- path: text
- original_name: text
- mime_type: text
- created_at: datetime
- updated_at: datetime

## analyses
- id: integer primary key
- asset_id: text
- plugin_name: text
- payload: text
- created_at: datetime

## recommendations
- id: integer primary key
- asset_id: text
- recommendation_type: text
- probability: float
- reasons: text
- created_at: datetime

## tags
- id: integer primary key
- asset_id: text
- tag: text
- confidence: float
- created_at: datetime
