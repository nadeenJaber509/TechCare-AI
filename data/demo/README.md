# Demo operating data (FICTIONAL)

Synthetic data for the fictional TechCare store. **Not** derived from any retailer's stock
label, price or availability, and not real repair capacity. Edit freely; the seed script
validates every row with Pydantic before inserting.

* `demo_inventory.csv` - invented stock quantities (0 is intentional, for out-of-stock tests).
* `repair_services.csv` - demonstration services linked to policy passages `TC-REP-0x`.
* `repair_slots.csv` - demonstration appointment slots in **UTC** (Palestine time = UTC+2/+3).
