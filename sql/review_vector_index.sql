USE aethermart_db;
-- Run after every review has a non-null 768-dimensional embedding.
DROP INDEX IF EXISTS idx_review_embedding ON Reviews;
ALTER TABLE Reviews MODIFY COLUMN review_embedding VECTOR(768) NOT NULL;
CREATE VECTOR INDEX idx_review_embedding ON Reviews(review_embedding) DISTANCE=cosine;
