# Data

- `destinations.csv`: 30 Indian destinations curated for this project. Columns: region, interest tags, best and avoid months, all-in daily cost per person (INR) for budget / mid / luxury travel, recommended trip length, nearest airport and transfer time.
- `guides/*.md`: one short guide per destination with Overview, Highlights, Food, Getting around and Tips sections. These are the RAG corpus (150 chunks, one per section).

Costs and seasons are planning-level approximations compiled from general travel knowledge in 2026, not live prices. Check current fares, permits and opening days before booking. To extend the dataset, add a row to the CSV and a matching `guides/<id>.md`, then run `travel-planner build`.
