SELECT u.user_id, a.account_id
FROM users u
JOIN account a ON a.user_id = u.user_id
WHERE u.username = %s