-- G1 B 组数据一致性修复：Book 去重唯一约束 + refresh token 过期清理索引。

-- 同一 upload 仅允许一个 Book：先清理历史重复行（保留最早一条），再加唯一键。
DELETE b FROM cat_books b
    JOIN cat_books keep ON keep.upload_id = b.upload_id AND keep.id < b.id;

ALTER TABLE cat_books ADD UNIQUE KEY uk_cat_books_upload (upload_id);

-- RefreshToken 过期清理按 expires_at 批量删除，避免全表扫描。
ALTER TABLE acct_refresh_tokens ADD KEY idx_acct_refresh_expires (expires_at);
