# Plugin Architecture

## Core interfaces
Each AI capability implements the BasePlugin interface.

## Built-in plugins
- vlm: vision-language analysis
- ocr: OCR and document category extraction
- quality: image quality scoring
- duplicate_detector: duplicates and burst detection
- smart_album: album suggestion generation
- delete_recommendation: probability score and explanation

## Extension points
New plugins can be added under src/immich_ai_curator/plugins and enabled from config/config.yaml.
