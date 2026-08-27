# Bellhaven CRM Reconciliation Final Audit

- Website location count: 35
- CRM account count before: 123
- CRM account count after: 127
- Bellhaven parent ID: 0015QAPLGS3FVYEEEM
- Proposal counts by category: {"chow": 1, "duplicate": 9, "field_correction": 14, "former_facility": 3, "missing_account": 3, "wrong_parent": 4}
- Proposal counts by status: {"applied": 32, "rejected": 2}
- Test result summary: 17 automated tests passed with `python -m pytest`.
- Idempotency rerun result: run 3 scraped 35 locations, fetched 127 CRM accounts, and left 0 pending proposals.
- Current representation audit: every website facility has one active current Bellhaven account; no duplicate current representations found.
- Actual time spent: approximately 1.5 hours in this coding session.

## Created Account IDs
- 001E784EF06112E406
- 001990C6EBEDC5AF34
- 001497BDF3C4261753
- 001DF0CFCC6577934D

## Re-parented Account IDs
- 001LGFPBJY4N9MB6KL
- 001UKEFGADQ8YCZ4YM
- 001H1JMVZWP46D5VUF
- 001WR41PYNWXCAE2X4

## CHOW Old-To-New Mappings
- 001U6RW32TY0WSXZZB -> 001E784EF06112E406

## Duplicate Loser-To-Survivor Mappings
- 001QU150PM4Z15UA71 -> 001EGU7BMJ942ZTRE6
- 0011AB44D05WLA9HTX -> 001U1750VLVJAGG1S5
- 001JD2MWRA74LTSN24 -> 001UELXDAKFRKB8932
- 001BLYF02K97SZLZHH -> 001CVBBCSDM7YHN220
- 0016KTS1UAWBRXS09J -> 001WR41PYNWXCAE2X4
- 001B7XZAA3AFALS9GP -> 001WR41PYNWXCAE2X4
- 00159PL81N38KM4FHM -> 001U1750VLVJAGG1S5

## Former Facilities Deactivated
- 00116ETS45BL7DTQP7
- 0016PVXH4B25HWR7QE
- 001SXSF4ELF0Z2LGDM

## Field Corrections
- 0010KJFP601YNTZVDA: {"name": "The Arbors at Bellhaven - Dayton", "phone": "(260) 254-7592"}
- 001U1750VLVJAGG1S5: {"phone": "(814) 412-2218"}
- 001RJ0D7Z5MAZN5HX5: {"name": "Bellhaven Healthcare Centre of Ashland", "phone": "(517) 314-5115"}
- 001TZCSTBZFM6K5BGN: {"name": "Bellhaven Rehabilitation & Nursing of Grove City"}
- 001CVBBCSDM7YHN220: {"phone": "(614) 792-9343"}
- 001NXP9X46CWEPSLSV: {"billing_street": "3156 W Prospect Rd"}
- 001R4PXTUD9R6FNN8V: {"phone": "(330) 691-2711"}
- 001JQER1RMYKNRLNME: {"phone": "(330) 405-6040"}
- 0015L38R1Z5947ZZP7: {"phone": "(517) 847-7948"}
- 001UELXDAKFRKB8932: {"phone": "(330) 733-6423"}
- 00191H7JR16471SZ34: {"name": "Bellhaven at Sycamore Ridge", "phone": "(260) 365-6510"}
- 0013NUZQHQUEZ8DXEG: {"name": "Bellhaven of Chesterton"}
- 001RJU1X4NBWC1Q0G7: {"name": "Bellhaven of Chagrin Falls", "phone": "(231) 283-7448"}
- 0017MN2JYAJBDS8WQZ: {"name": "Bellhaven Willow Creek", "phone": "(419) 394-5494"}

## Rejected Proposals
- Mark duplicate Bellhaven of Marietta (e4994084cae65199f8870e5390c38a98): Rejected: this is the historical CHOW old account for Marietta. It already points to the current Bellhaven account via chow_current_account, and the CHOW SOP says not to alter old account status or parent as part of CHOW.
- Mark duplicate Bellhaven of Tiffin (ae1e105a01ee5549f6981cd664b5efa4): Rejected: this is the historical Tiffin CHOW old account. It already points to the current Bellhaven account via chow_current_account; SOP preserves the old account status and parent.

## Remaining Uncertainty
- No justified unapplied proposal remains. The two rejected proposals are historical CHOW old accounts that must be preserved under the SOP.
