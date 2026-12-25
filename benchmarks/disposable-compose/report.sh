set -eu
# No IF NOT EXISTS. Reusing the previous job's database must fail.
actual=$(psql -X -qAt -v ON_ERROR_STOP=1 <<'SQL'
BEGIN;
CREATE TABLE orders (id integer PRIMARY KEY, cents integer NOT NULL);
INSERT INTO orders VALUES (1, 125), (2, 75);
ALTER TABLE orders ADD COLUMN status text;
UPDATE orders SET status = 'paid';
ALTER TABLE orders ALTER COLUMN status SET NOT NULL;
INSERT INTO orders VALUES (3, 50, 'pending');
COMMIT;
SELECT count(*) || ':' || sum(cents) FROM orders WHERE status = 'paid';
SQL
)
printf '%s\n' "$actual"
[ "$actual" = "$1" ] || exit 42
