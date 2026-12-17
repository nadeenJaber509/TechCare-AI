-- Additive, rerunnable migration. No existing product or source rows are changed.
CREATE TABLE IF NOT EXISTS product_demo_prices (
  product_id          VARCHAR(32)   NOT NULL,
  proposed_price_ils  DECIMAL(12,2) NULL,
  selling_price_ils   DECIMAL(12,2) NULL,
  status              ENUM('pending','approved','rejected','unavailable') NOT NULL,
  based_on_source_id  BIGINT        NULL,
  reviewed_by         VARCHAR(120)  NULL,
  reviewed_at         DATETIME      NULL,
  created_at          DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at          DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (product_id),
  KEY ix_demo_prices_status (status),
  CONSTRAINT fk_demo_prices_product FOREIGN KEY (product_id) REFERENCES products (product_id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_demo_prices_source FOREIGN KEY (based_on_source_id) REFERENCES product_sources (source_id)
    ON DELETE RESTRICT,
  CONSTRAINT ck_demo_prices_positive CHECK (
    (proposed_price_ils IS NULL OR proposed_price_ils > 0)
    AND (selling_price_ils IS NULL OR selling_price_ils > 0)
  ),
  CONSTRAINT ck_demo_prices_state CHECK (
       (status = 'pending' AND proposed_price_ils IS NOT NULL AND based_on_source_id IS NOT NULL
                            AND selling_price_ils IS NULL AND reviewed_by IS NULL AND reviewed_at IS NULL)
    OR (status = 'approved' AND selling_price_ils IS NOT NULL
                             AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)
    OR (status = 'rejected' AND proposed_price_ils IS NOT NULL AND selling_price_ils IS NULL
                             AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)
    OR (status = 'unavailable' AND proposed_price_ils IS NULL AND selling_price_ils IS NULL
                                 AND based_on_source_id IS NULL AND reviewed_by IS NULL AND reviewed_at IS NULL)
  )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

INSERT INTO product_demo_prices (product_id, proposed_price_ils, selling_price_ils, status,
                                 based_on_source_id, reviewed_by, reviewed_at)
SELECT p.product_id,
       CASE WHEN s.source_id IS NULL THEN NULL ELSE ROUND(s.reference_price * 1.10, 0) END,
       NULL,
       CASE WHEN s.source_id IS NULL THEN 'unavailable' ELSE 'pending' END,
       s.source_id, NULL, NULL
FROM products p
LEFT JOIN product_sources s
  ON s.product_id = p.product_id
 AND s.currency_status = 'confirmed'
 AND s.currency = 'ILS'
 AND s.reference_price IS NOT NULL
 AND NOT EXISTS (
   SELECT 1 FROM product_sources newer
   WHERE newer.product_id = s.product_id
     AND newer.currency_status = 'confirmed'
     AND newer.currency = 'ILS'
     AND newer.reference_price IS NOT NULL
     AND (newer.observed_on > s.observed_on
          OR (newer.observed_on = s.observed_on AND newer.source_id > s.source_id))
 )
ON DUPLICATE KEY UPDATE
  proposed_price_ils = IF(product_demo_prices.status IN ('pending','unavailable'),
                          VALUES(proposed_price_ils), product_demo_prices.proposed_price_ils),
  status = IF(product_demo_prices.status IN ('pending','unavailable'),
              VALUES(status), product_demo_prices.status),
  based_on_source_id = IF(product_demo_prices.status IN ('pending','unavailable'),
                          VALUES(based_on_source_id), product_demo_prices.based_on_source_id);

CREATE OR REPLACE VIEW v_customer_demo_selling_prices AS
SELECT d.product_id, d.selling_price_ils
FROM product_demo_prices d
JOIN products p ON p.product_id = d.product_id
WHERE d.status = 'approved' AND d.selling_price_ils IS NOT NULL
  AND p.team_approved = TRUE AND p.verification_status = 'verified';