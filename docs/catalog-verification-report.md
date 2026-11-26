# Catalog verification report

**Checked:** 2026-11-26 through 13:10 Asia/Hebron (11:10 UTC). Public retailer listings and manufacturer documents were inspected manually or through indexed copies. Some cached retailer pages are months old. Observation dates record when returned evidence was examined, not when offers last changed.

## Result

| Category | Target / candidates | Source checked in verified CSV | Unresolved |
| --- | ---: | ---: | ---: |
| Laptops | 16 | 6 | 10 |
| Smartphones | 10 | 10 | 0 |
| Tablets | 6 | 6 | 0 |
| Accessories | 8 | 8 | 0 |
| **Total** | **40** | **30** | **10** |

All **20 previously source-checked records remain intact**. Ten more records now have priced individual retailer listings and matching manufacturer variant evidence. Two further laptop candidates were replaced with better priced, exact-model listings but remain unresolved. **Thirty-seven of 40 candidates** and **all 30 source-checked rows** have observed numerical retailer reference prices. Of those 37, **34 have a confirmed ILS label, three have an unconfirmed currency, and three other rows have no observed price**. No row has second team member approval; `reviewed_by` remains blank. `verified` means source checked by Codex, not peer approved, currently available, or ready for trusted import.

## Cobra Shop currency correction

Rechecking the individual pages showed [LAP-009](https://www.cobrashop.ps/product/lenovo-ideapad-5-14ial10) as `2500.00 $`, [TAB-003](https://www.cobrashop.ps/ar/product/apple-ipad-11-a16-256gb-wi-fi) as `2100.00 $`, and [ACC-001](https://www.cobrashop.ps/product/razer-mouse-basilisk-v3-35k) as `300.00 $`. The displayed numeric amounts and symbols are preserved in `listed_price` and `listed_price_display`. The `$` alone does not independently establish USD: [Cobra Shop's FAQ](https://www.cobrashop.ps/faqs) quotes delivery fees in shekels but does not define the product-price currency. These three rows now have blank `listed_currency` and `currency_status=unconfirmed`. They **must be excluded from ILS and USD comparisons**, conversions, price filters and totals until Cobra Shop confirms the currency. TAB-003 and ACC-001 remain source-checked for product identity and displayed price, with currency uncertainty explicit; LAP-009 remains a candidate for its separate MTM gap. Original source URLs and check dates were retained.

## Newly resolved records

| ID | Retailer price and listing | Manufacturer evidence and decision |
| --- | --- | --- |
| LAP-001 | [Office One HP OmniBook X Flip 16-as0023dx](https://www.officeone.ps/store/hp-omnibook-x-flip-16-as0023dx-core-ultra-7), **4950 ILS** | [HP B5UH1UA specification](https://support.hp.com/lamerica_nsc_carib-en/product/product-specs/hp-omnibook-x-flip-16-inch-2-in-1-laptop-next-gen-ai-pc-16-as0000/model/2102686849?sku=B5UH1UA): Core Ultra 7 256V, 16GB, 1TB, Arc 140V. Direct HP open returned 403; indexed official specification exposed these values. Replaces LOQ CPU conflict. |
| LAP-002 | [Office One HP Victus 15-fa2082wm](https://www.officeone.ps/t-en/store/hp-victus-i5-rtx-4050-gaming-laptop-palestine), **3600 ILS** | [HP B5EQ3UA specification](https://support.hp.com/in-en/product/product-specs/victus-by-hp-15.6-inch-gaming-laptop-15-fa2000/model/2102671382?sku=B5EQ3UA): i5-13420H, 16GB, 512GB, RTX 4050. RAM/storage come from HP's exact model; retailer omits them. Replaces ASUS FX507 without a submodel. |
| LAP-004 | [Office One HP OmniBook X Flip 14-fm0023dx](https://www.officeone.ps/store/hp-ominibook-xflip-14-x360), **4500 ILS** | [HP B5UJ2UA product sheet](https://pcb.inc.hp.com/dc/api/productsheet/ww-en/2102850263/pdf/B5UJ2UA.pdf): Core Ultra 7 256V, 16GB, 1TB, 14-inch touch. Distinct SKU from LAP-013. Replaces Lenovo Flex without MTM. |
| PHN-002 | [Blue Tech iPhone 13 128GB](https://bluetech.ps/Product/52), **2000 ILS** | [Apple iPhone 13](https://support.apple.com/en-us/111872): 128GB/A15 Bionic. Replaces iPhone 16 listing that incorrectly said A18 Pro. |
| PHN-003 | [Blue Tech Redmi Note 14 Pro 4G 12/512GB](https://bluetech.ps/Product/129), **970 ILS** | [Xiaomi exact 4G variant](https://www.mi.com/uk/product/redmi-note-14-pro/specs/): 12/512GB and Helio G100-Ultra. Distinct from PHN-008 8/256GB. Replaces Galaxy A16 without LTE/5G code. |
| TAB-002 | [Blue Tech iPad Air 11-inch M2 Wi-Fi 128GB](https://www.bluetech.ps/Product/40), **2350 ILS** | [Apple iPad Air M2](https://support.apple.com/en-us/119894): Wi-Fi and 128GB option. Replaces iPad A16 listing without connectivity. |
| TAB-005 | [Blue Tech iPad Air 11-inch M2 Wi-Fi 256GB](https://bluetech.ps/Product/41), **2750 ILS** | [Apple iPad Air M2](https://support.apple.com/en-us/119894): Wi-Fi and 256GB option. Distinct from TAB-002. Replaces Tab A9 X110/X115 conflict. |
| ACC-002 | [Blue Tech AirPods Pro 2 USB-C case](https://www.bluetech.ps/Product/16), **1000 ILS** | [Apple exact USB-C case variant](https://support.apple.com/en-us/111834). Retailer's generic 2022 launch year is excluded. Replaces ambiguous G102. |
| ACC-004 | [Office One Xbox Lunar Shift controller](https://www.officeone.ps/t-en/store/xbox-wireless-controller-lunar-shift-special-edition-palestine), **280 ILS** | [Microsoft Xbox announcement](https://news.xbox.com/en-us/2022/10/11/get-surreal-lunar-shift-special-edition-wireless-controller/) confirms edition. Replaces unpriced AtoZ bundle. |
| ACC-005 | [Office One Xbox Ghost Cipher controller](https://www.officeone.ps/t-en/store/xbox-ghost-cipher-controller), **449 ILS** | [Microsoft Xbox exact edition page](https://www.xbox.com/en-US/accessories/controllers/ghost-cipher-special-edition). Replaces Apple cable without a retailer-stated part number. |

## Unresolved laptops

| ID | Individual listing | Remaining issue |
| --- | --- | --- |
| LAP-003 | [Office One ASUS UX3405CA-U7512](https://www.officeone.ps/t-en/store/asus-zenbook-ux3405ca-ultra7-oled-laptop-palestine), **4000 ILS** | [ASUS CES announcement](https://www.asus.com/us/news/qyjjfnz7m8jbmbb3/) and [later announcement](https://www.asus.com/us/news/ld2dirtygj83zqbw/) agree on Core Ultra 7 265H/16GB/512GB, but differ on whether the panel is touch; retailer says touch. Candidate pending regional panel confirmation. |
| LAP-005 | [Office One HP 250 G9 6S797EA](https://www.officeone.ps/t-en/store/hp-250-156-inch-g9-notebook-pc-6s797ea), **1800 ILS** | [HP exact-SKU support title](https://support.hp.com/in-en/drivers/hp-250-15.6-inch-g9-notebook-pc/model/2101136067?sku=6S797EA) states i3-1215U 8GB/256GB, but a product-specification table was not accessible. Candidate. |
| LAP-006 | [Blue Tech HP 250 G10](https://bluetech.ps/Product/236), **2350 ILS** | HP product number absent. |
| LAP-007 | [Blue Tech HP 250R G9 i3](https://www.bluetech.ps/Product/231) | Individual page returned 502; no priced evidence or HP product number. |
| LAP-008 | [Blue Tech HP Pavilion 15 i5](https://www.bluetech.ps/Product/235), **1900 ILS** | HP product number absent. |
| LAP-009 | [Cobra Shop Lenovo IdeaPad 5 14IAL10](https://www.cobrashop.ps/product/lenovo-ideapad-5-14ial10), **2500.00 $ displayed; currency unconfirmed** | [PSREF](https://psref.lenovo.com/Product/IdeaPad/IdeaPad_5_2_in_1_14IAL10) is family level; MTM and exact CPU absent. |
| LAP-010 | [Office One HP 250R G9 Core 7](https://www.officeone.ps/t-en/store/hp-250r-g9-core-7-150u-16gb-512gb) | Individual page cache miss; price and HP number unconfirmed. |
| LAP-011 | [Blue Tech HP Pavilion 15 i7](https://bluetech.ps/Product/237), **2650 ILS** | HP product number absent. |
| LAP-012 | [Cobra Shop HP Victus 15-fa2013dx](https://www.cobrashop.ps/ar/product/hp-victus-gaming-laptop-15-fa2013dx) | [HP driver page](https://support.hp.com/us-en/drivers/victus-by-hp-15.6-inch-gaming-laptop-15-fa2000/model/2102671379?sku=B95WHUA) confirms identity only; exact configuration not established and cached prices conflict. |
| LAP-016 | [Office One HP OMEN 16-am0073dx](https://www.officeone.ps/t-en/store/hp-omen-16-am0073dx-core-ultra-7-rtx-5060), **5050 ILS** | [HP driver page](https://support.hp.com/emea_middle_east-en/drivers/omen-16-inch-gaming-laptop-pc-16-am0000/model/2102790711?sku=BZ4A3UA) does not establish exact configuration; Copilot+ claim unconfirmed. |

The original LAP-003 IdeaPad had no MTM and conflicting panel descriptions. The original LAP-005 generic Victus lacked an HP product number and price. The other retained laptop candidates retain their original source notes. Their structured specs are provisional wherever a matching manufacturer configuration is absent.

## Source and use limitations

- [Blue Tech](https://bluetech.ps/Product/41) states Hebron in its footer. Some individual pages returned 502/cache misses; indexed copies of those **same individual URLs** were used. Availability labels are snapshots only.
- [Cobra Shop](https://www.cobrashop.ps/product/lenovo-ideapad-5-14ial10) identifies its Ramallah location. Three product pages show `$` without an independently confirmed currency. Cached prices also sometimes disagreed; no conflicting amount was selected.
- [Office One](https://www.officeone.ps/store/xbox-ghost-cipher-controller) identifies Ramallah/Al-Bireh. Earlier HP 250R URL still had a cache miss.
- [AtoZ](https://www.atoz.ps/en/m-af102500-b2149l21) displayed an Anker B2149L21 kit but no individual-page price or matching manufacturer bundle proof. It was removed from the 40-row pool; no category price was assigned to it.
- [BCI Palestine](https://ps.bcitechstore.com/product-category/mobile-default-category/) category pages were visible but individual pages returned 403. Access controls were not bypassed; no BCI products were imported.

Normalized brand/model/variant triples, product IDs and direct listing URLs were checked across all 40 rows: **zero duplicates**. Meaningful variants share model groups: PHN-001/004, PHN-003/008, TAB-002/005, ACC-004/005, ACC-006/007 and LAP-004/013. Colors or retailers alone were not counted as distinct variants.

Only brief factual labels and source links are stored; no retailer photos or descriptions were copied. Reuse rights for third-party images and descriptions remain unestablished. Advertised prices are retailer **reference prices**, never TechCare prices; availability labels are never TechCare inventory. The fictional store has no live checkout, reservation or stock data from these retailers.

**Publication scope:** This version is a **research dataset** containing 40 collected products, 30 source-checked records and 10 candidates. It is not a fully verified production seed. Structural tests validate format, counts, duplicates, JSON and currency-uncertainty handling; they do not authenticate website claims. Ten laptops remain candidates and **0 of 40 records have human approval**. A reviewer should resolve the ASUS panel conflict, obtain exact product sheets for laptop candidates, confirm Cobra Shop's price currency, and recheck cached prices before any trusted import or merge.
