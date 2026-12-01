# Data Quality Log

| Check | Result | Decision |
| --- | --- | --- |
| Row counts | 99,441 orders; 112,650 items; 103,886 payments | Match the source files |
| Duplicate order IDs | 0 | None needed |
| Orders by status | 97% delivered; 625 canceled; 609 unavailable; 1,107 shipped | Used later for cancellation analysis |
| Orders without a payment row | 1 | Kept and flagged as a possible leakage signal |
| Orders without item rows | 775 (603 unavailable, 164 canceled, 8 other) | Unavailable and canceled are expected. The 8 others (created 5, invoiced 2, shipped 1) are kept and flagged |
| Delivered orders with no delivery date | 8 | Kept and flagged as a data inconsistency |
| order_revenue view | 99,441 rows; item total matches order_items | Safe to use |


## Notes

- 767 of the 775 orders without items are unavailable or canceled, which is expected.
- 8 orders in created, invoiced or shipped status have no items. They are a possible leakage signal, since an order progressed without anything billable.
- 1 order has no payment row at all.