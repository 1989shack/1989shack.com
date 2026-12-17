
<?php
/**
 * 1989 SHACK — PostgreSQL connection
 * Render DATABASE_URL -> Supabase PostgreSQL
 */
function getDB(): PDO
{
    static $pdo = null;
    if ($pdo instanceof PDO) {
        return $pdo;
    }

    $url = getenv('DATABASE_URL') ?: ($_ENV['DATABASE_URL'] ?? '');

    try {
        if ($url !== '') {
            $parts = parse_url($url);

            if (
                $parts === false ||
                empty($parts['host']) ||
                empty($parts['path']) ||
                !in_array(strtolower($parts['scheme'] ?? ''), ['postgres', 'postgresql'], true)
            ) {
                throw new RuntimeException('Invalid PostgreSQL DATABASE_URL.');
            }

            $host = $parts['host'];
            $port = $parts['port'] ?? 5432;
            $dbname = rawurldecode(ltrim($parts['path'], '/'));
            $user = rawurldecode($parts['user'] ?? '');
            $pass = rawurldecode($parts['pass'] ?? '');
        } else {
            $host = getenv('DB_HOST') ?: ($_ENV['DB_HOST'] ?? '');
            $port = getenv('DB_PORT') ?: ($_ENV['DB_PORT'] ?? '5432');
            $dbname = getenv('DB_NAME') ?: ($_ENV['DB_NAME'] ?? '');
            $user = getenv('DB_USER') ?: ($_ENV['DB_USER'] ?? '');
            $pass = getenv('DB_PASS') ?: ($_ENV['DB_PASS'] ?? '');

            if (!$host || !$dbname || !$user || $pass === '') {
                throw new RuntimeException('Database environment variables are incomplete.');
            }
        }

        if (!preg_match('/^[a-zA-Z0-9_.-]+$/', $dbname)) {
            throw new RuntimeException('Invalid database name.');
        }

        $dsn = "pgsql:host={$host};port={$port};dbname={$dbname};sslmode=require";

        $pdo = new PDO($dsn, $user, $pass, [
            PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
            PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
            PDO::ATTR_EMULATE_PREPARES => false,
            PDO::ATTR_TIMEOUT => 10,
        ]);

        return $pdo;
    } catch (Throwable $e) {
        error_log('1989 SHACK database error: ' . $e->getMessage());
        http_response_code(500);
        exit('The Shack is temporarily unable to connect to its database.');
    }
}
