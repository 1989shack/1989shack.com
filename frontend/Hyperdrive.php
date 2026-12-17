
<?php
/**
 * 1989 SHACK — PostgreSQL connection
 * Uses Render DATABASE_URL and Supabase PostgreSQL.
 */

function getDB(): PDO
{
    static $pdo = null;

    if ($pdo instanceof PDO) {
        return $pdo;
    }

    $databaseUrl = getenv('DATABASE_URL') ?: ($_ENV['DATABASE_URL'] ?? '');

    try {
        if ($databaseUrl !== '') {
            $parts = parse_url($databaseUrl);

            if (
                $parts === false ||
                empty($parts['host']) ||
                empty($parts['path']) ||
                !in_array(
                    strtolower($parts['scheme'] ?? ''),
                    ['postgres', 'postgresql'],
                    true
                )
            ) {
                throw new RuntimeException('Invalid PostgreSQL DATABASE_URL.');
            }

            $host = $parts['host'];
            $port = $parts['port'] ?? 5432;
            $database = ltrim($parts['path'], '/');
            $username = rawurldecode($parts['user'] ?? '');
            $password = rawurldecode($parts['pass'] ?? '');

            // Remove query-string parameters from the database name.
            $database = rawurldecode($database);

        } else {
            $host = getenv('DB_HOST') ?: ($_ENV['DB_HOST'] ?? '');
            $port = getenv('DB_PORT') ?: ($_ENV['DB_PORT'] ?? '5432');
            $database = getenv('DB_NAME') ?: ($_ENV['DB_NAME'] ?? '');
            $username = getenv('DB_USER') ?: ($_ENV['DB_USER'] ?? '');
            $password = getenv('DB_PASS') ?: ($_ENV['DB_PASS'] ?? '');

            if (!$host || !$database || !$username || $password === '') {
                throw new RuntimeException('Database environment variables are incomplete.');
            }
        }

        if (!preg_match('/^[a-zA-Z0-9_.-]+$/', $database)) {
            throw new RuntimeException('Invalid database name.');
        }

        $dsn = sprintf(
            'pgsql:host=%s;port=%s;dbname=%s;sslmode=require',
            $host,
            $port,
            $database
        );

        $pdo = new PDO($dsn, $username, $password, [
            PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
            PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
            PDO::ATTR_EMULATE_PREPARES => false,
            PDO::ATTR_STRINGIFY_FETCHES => false,
            PDO::ATTR_TIMEOUT => 10,
        ]);

        return $pdo;

    } catch (Throwable $e) {
        error_log('1989 SHACK database connection error: ' . $e->getMessage());

        http_response_code(500);
        exit('The Shack is temporarily unable to connect to its database.');
    }
}
