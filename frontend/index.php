<?php
session_start();
require_once __DIR__ . '/Hyperdrive.php';

$pdo = getDB();

$firebase_uid = $_SESSION['firebase_uid'] ?? null;
$user_id = $firebase_uid;
$username = $_SESSION['username'] ?? null;
$is_admin = false;

// Admin access comes from the Supabase role table, not user ID = 1.
if ($firebase_uid) {
    try {
        $roleStmt = $pdo->prepare("
            SELECT role
            FROM public.user_roles
            WHERE firebase_uid = ?
            LIMIT 1
        ");
        $roleStmt->execute([$firebase_uid]);
        $role = $roleStmt->fetchColumn();

        $is_admin = strtolower((string)$role) === 'admin';
    } catch (Throwable $e) {
        error_log('Shack role lookup: ' . $e->getMessage());
    }
}

// LIVE STREAMS
try {
    $liveStreams = $pdo->query("
        SELECT s.*, cp.username
        FROM public.streams s
        LEFT JOIN public.community_profiles cp
            ON cp.firebase_uid = s.firebase_uid
        WHERE s.is_live IS TRUE
        ORDER BY s.viewers DESC, s.created_at DESC
        LIMIT 4
    ")->fetchAll();
} catch (Throwable $e) {
    error_log('Shack live streams: ' . $e->getMessage());
    $liveStreams = [];
}

// LATEST POSTS
try {
    $posts = $pdo->query("
        SELECT
            p.*,
            COALESCE(cp.username, 'Shack Member') AS username,
            (SELECT COUNT(*) FROM public.post_likes l
             WHERE l.post_id = p.id) AS like_count,
            (SELECT COUNT(*) FROM public.comments c
             WHERE c.post_id = p.id) AS comment_count
        FROM public.posts p
        LEFT JOIN public.community_profiles cp
            ON cp.firebase_uid = p.firebase_uid
        ORDER BY p.created_at DESC
        LIMIT 6
    ")->fetchAll();
} catch (Throwable $e) {
    error_log('Shack posts: ' . $e->getMessage());
    $posts = [];
}

// ORIGIN CORE PRODUCTS — retained for the existing module.
try {
    $originProducts = $pdo->query("
        SELECT p.*, s.business_name
        FROM origin_products p
        JOIN suppliers s ON s.id = p.supplier_id
        WHERE p.is_approved = TRUE
        ORDER BY p.created_at DESC
        LIMIT 4
    ")->fetchAll();
} catch (Throwable $e) {
    $originProducts = [];
}

// ACADEMY COURSES — retained for the existing module.
try {
    $courses = $pdo->query("
        SELECT c.*, u.username AS teacher,
        (SELECT COUNT(*) FROM enrollments
         WHERE course_id = c.id) AS students
        FROM courses c
        JOIN users u ON u.id = c.teacher_id
        ORDER BY c.created_at DESC
        LIMIT 4
    ")->fetchAll();
} catch (Throwable $e) {
    $courses = [];
}

// SHOP PRODUCTS
try {
    $shopProducts = $pdo->query("
        SELECT p.*, s.business_name
        FROM origin_products p
        JOIN suppliers s ON s.id = p.supplier_id
        WHERE p.is_approved = TRUE AND p.stock > 0
        ORDER BY p.created_at DESC
        LIMIT 4
    ")->fetchAll();
} catch (Throwable $e) {
    $shopProducts = [];
}

// MOTORS
try {
    $motors = $pdo->query("
        SELECT m.*, u.username
        FROM motors m
        JOIN users u ON u.id = m.user_id
        WHERE m.status = 'available'
        ORDER BY m.created_at DESC
        LIMIT 4
    ")->fetchAll();
} catch (Throwable $e) {
    $motors = [];
}

// HERO STATS
try {
    $totalOrders = (int)$pdo->query("SELECT COUNT(*) FROM orders")->fetchColumn();
} catch (Throwable $e) {
    $totalOrders = 0;
}

try {
    $totalProducts = (int)$pdo->query("SELECT COUNT(*) FROM origin_products")->fetchColumn();
} catch (Throwable $e) {
    $totalProducts = 0;
}

try {
    $totalUsers = (int)$pdo->query("SELECT COUNT(*) FROM public.profiles")->fetchColumn();
} catch (Throwable $e) {
    $totalUsers = 0;
}

$cartCount = array_sum($_SESSION['cart'] ?? []);

function catEmoji($c) {
    return match($c) {
        'music' => '🎵 Music',
        'talk' => '🎙️ Talk',
        'gaming' => '🎮 Gaming',
        'selling' => '🛍️ Selling',
        default => '📺 Live'
    };
}

function courseLabel($c) {
    return match($c) {
        'selling' => '🛍️ Selling',
        'music' => '🎵 Music',
        'tech' => '💻 Tech',
        'business' => '💼 Business',
        'driving' => '🚗 Driving',
        'school' => '📚 School',
        default => '📚 Course'
    };
}
?>
