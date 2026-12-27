<?php
session_start();
require_once __DIR__ . '/Hyperdrive.php';

$firebaseUid = $_SESSION['firebase_uid'] ?? null;
$username = $_SESSION['username'] ?? 'Member';
$pdo = null;
$isAdmin = false;

try {
    $pdo = getDB();

    // Authorization must come from a server-side role record. A Firebase UID,
    // numeric user ID, or username by itself is never an administrator grant.
    if (is_string($firebaseUid) && $firebaseUid !== '') {
        $roleStmt = $pdo->prepare(
            'SELECT role FROM public.user_roles WHERE firebase_uid = :uid LIMIT 1'
        );
        $roleStmt->execute([':uid' => $firebaseUid]);
        $role = $roleStmt->fetchColumn();
        $isAdmin = strtolower((string) $role) === 'admin';
    }
} catch (Throwable $e) {
    error_log('1989 SHACK admin authorization failed: ' . $e->getMessage());
}

if (!$isAdmin || !($pdo instanceof PDO)) {
    http_response_code($pdo instanceof PDO ? 403 : 503);
    ?>
    <!doctype html>
    <html lang="en">
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Admin access unavailable — 1989 SHACK</title>
        <style>
            body{background:#0f0f0f;color:#fff;font-family:Arial,sans-serif;
                min-height:100vh;display:grid;place-items:center;margin:0;padding:24px}
            main{max-width:520px;text-align:center;background:#1f1f1f;
                border:1px solid #444;border-radius:14px;padding:32px}
            a{color:#f0b429}
        </style>
    </head>
    <body>
        <main>
            <h1>Admin access unavailable</h1>
            <p>Your account does not have a verified administrator role, or the
               role service is unavailable.</p>
            <p><a href="login.php">Sign in</a> · <a href="index.php">Back to Shack</a></p>
        </main>
    </body>
    </html>
    <?php
    exit;
}

function countTable(PDO $pdo, string $table): int
{
    static $allowedTables = [
        'users', 'posts', 'streams', 'origin_products',
        'courses', 'orders', 'motors',
    ];

    if (!in_array($table, $allowedTables, true)) {
        throw new InvalidArgumentException('Table is not on the admin allowlist.');
    }

    try {
        $statement = $pdo->query('SELECT COUNT(*) FROM public."' . $table . '"');
        return (int) $statement->fetchColumn();
    } catch (Throwable $e) {
        error_log('1989 SHACK admin count failed for ' . $table . ': ' . $e->getMessage());
        return 0;
    }
}

$users = countTable($pdo, 'users');
$posts = countTable($pdo, 'posts');
$streams = countTable($pdo, 'streams');
$products = countTable($pdo, 'origin_products');
$courses = countTable($pdo, 'courses');
$orders = countTable($pdo, 'orders');
$motors = countTable($pdo, 'motors');

try {
    $revenue = (float) $pdo->query(
        'SELECT COALESCE(SUM(total), 0) FROM public.orders'
    )->fetchColumn();
} catch (Throwable $e) {
    error_log('1989 SHACK admin revenue query failed: ' . $e->getMessage());
    $revenue = 0.0;
}

try {
    $live = (int) $pdo->query(
        'SELECT COUNT(*) FROM public.streams WHERE is_live = TRUE'
    )->fetchColumn();
} catch (Throwable $e) {
    $live = 0;
}

try {
    $latestOrders = $pdo->query(
        'SELECT * FROM public.orders ORDER BY created_at DESC LIMIT 5'
    )->fetchAll(PDO::FETCH_ASSOC);
} catch (Throwable $e) {
    $latestOrders = [];
}

try {
    $latestUsers = $pdo->query(
        'SELECT id, email, created_at FROM public.users ORDER BY created_at DESC LIMIT 5'
    )->fetchAll(PDO::FETCH_ASSOC);
} catch (Throwable $e) {
    $latestUsers = [];
}

try {
    $latestProducts = $pdo->query(
        'SELECT * FROM public.origin_products ORDER BY created_at DESC LIMIT 5'
    )->fetchAll(PDO::FETCH_ASSOC);
} catch (Throwable $e) {
    $latestProducts = [];
}

function h($value): string
{
    return htmlspecialchars((string) ($value ?? ''), ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}
?>
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Admin — 1989 Shack</title>
<style>
body{background:#0f0f0f;color:#fff;font-family:Arial,sans-serif;margin:0}
a{color:#fff;text-decoration:none}.wrap{max-width:1100px;margin:0 auto;padding:12px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:12px}
.stat,.box{background:#1f1f1f;padding:16px;border-radius:12px}
.stat b{font-size:28px}.box{margin:12px 0}
.row{display:flex;justify-content:space-between;gap:12px;padding:8px 0;
border-bottom:1px solid #333;font-size:14px}
@media(max-width:650px){.row{flex-direction:column}.two-col{grid-template-columns:1fr!important}}
</style>
</head>
<body>
<header style="background:#000;padding:12px;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap">
    <b>1989 SHACK — ADMIN</b>
    <span>Welcome, <?= h($username) ?> · <a href="index.php" style="color:#f0b429">Back to Shack →</a></span>
</header>
<div class="wrap">
<h1>Shack Command Center</h1>
<p style="color:#aaa">Administrative metrics for authorized operators.</p>
<div class="grid">
    <div class="stat">Users<br><b><?= $users ?></b></div>
    <div class="stat">Posts<br><b><?= $posts ?></b></div>
    <div class="stat">Live Now<br><b style="color:#ff4444"><?= $live ?></b> / <?= $streams ?> streams</div>
    <div class="stat">Products<br><b style="color:#ff8c00"><?= $products ?></b></div>
    <div class="stat">Courses<br><b style="color:#00b894"><?= $courses ?></b></div>
    <div class="stat">Orders<br><b style="color:#a29bfe"><?= $orders ?></b></div>
    <div class="stat">Total Sales<br><b style="color:#00b894">$<?= number_format($revenue, 2) ?></b></div>
    <div class="stat">Motors<br><b style="color:#ff4444"><?= $motors ?></b></div>
</div>
<div class="two-col" style="display:grid;grid-template-columns:1fr 1fr;gap:12px">
    <section class="box">
        <h3>Latest Orders</h3>
        <?php foreach ($latestOrders as $order): ?>
        <div class="row">
            <span>#<?= h($order['id'] ?? '') ?> · <?= h($order['buyer_name'] ?? '') ?> · <?= h($order['location'] ?? '') ?></span>
            <b>$<?= number_format((float) ($order['total'] ?? 0), 2) ?> · <?= h(strtoupper((string) ($order['status'] ?? ''))) ?></b>
        </div>
        <?php endforeach; ?>
        <?php if (!$latestOrders): ?><p style="color:#aaa">No orders yet.</p><?php endif; ?>
        <a href="shop.php" style="color:#a29bfe">View Shop →</a>
    </section>
    <section class="box">
        <h3>New Users</h3>
        <?php foreach ($latestUsers as $user): ?>
        <div class="row"><span><?= h($user['email'] ?? 'Member') ?></span><span style="color:#aaa"><?= h($user['created_at'] ?? '') ?></span></div>
        <?php endforeach; ?>
        <?php if (!$latestUsers): ?><p style="color:#aaa">No users found.</p><?php endif; ?>
    </section>
</div>
<section class="box">
    <h3>Latest Products</h3>
    <?php foreach ($latestProducts as $product): ?>
    <div class="row">
        <span><?= h($product['name'] ?? '') ?> · $<?= number_format((float) ($product['price'] ?? 0), 2) ?></span>
        <span>Stock: <?= h($product['stock'] ?? '') ?></span>
    </div>
    <?php endforeach; ?>
    <?php if (!$latestProducts): ?><p style="color:#aaa">No products yet.</p><?php endif; ?>
</section>
<section class="box">
    <h3>Quick Links</h3>
    <p><a href="origin.php">Origin Core</a> · <a href="academy.php">Academy</a> ·
       <a href="shop.php">Shop</a> · <a href="streams.php">Streams</a> ·
       <a href="motors.php">Motors</a></p>
</section>
</div>
</body>
</html>
