<?php
session_start();
require_once __DIR__ . '/Hyperdrive.php';

$pdo = getDB();
$firebaseUid = $_SESSION['firebase_uid'] ?? null;
$message = '';

if (empty($_SESSION['csrf_token'])) {
    $_SESSION['csrf_token'] = bin2hex(random_bytes(32));
}

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    if (!$firebaseUid) {
        header('Location: login.php');
        exit;
    }

    try {
        if (!hash_equals(
            $_SESSION['csrf_token'],
            $_POST['csrf_token'] ?? ''
        )) {
            throw new RuntimeException('Invalid request.');
        }

        $action = $_POST['action'] ?? '';

        if ($action === 'start') {
            $title = trim($_POST['title'] ?? '');
            $category = $_POST['category'] ?? 'talk';

            $allowedCategories = ['music', 'talk', 'gaming', 'selling'];

            if ($title === '' || mb_strlen($title) > 200) {
                throw new RuntimeException('Enter a stream title.');
            }

            if (!in_array($category, $allowedCategories, true)) {
                $category = 'talk';
            }

            // Prevent multiple simultaneous live listings per member.
            $check = $pdo->prepare("
                SELECT id FROM public.streams
                WHERE firebase_uid = ? AND is_live IS TRUE
                LIMIT 1
            ");
            $check->execute([$firebaseUid]);

            if ($check->fetch()) {
                throw new RuntimeException('You already have a live stream.');
            }

            $stmt = $pdo->prepare("
                INSERT INTO public.streams
                    (firebase_uid, title, category, is_live)
                VALUES (?, ?, ?, TRUE)
            ");
            $stmt->execute([$firebaseUid, $title, $category]);

        } elseif ($action === 'end') {
            $streamId = $_POST['stream_id'] ?? '';

            $stmt = $pdo->prepare("
                UPDATE public.streams
                SET is_live = FALSE, ended_at = NOW()
                WHERE id = CAST(? AS UUID)
                  AND firebase_uid = ?
                  AND is_live IS TRUE
            ");
            $stmt->execute([$streamId, $firebaseUid]);
        }

        header('Location: streams.php');
        exit;

    } catch (Throwable $e) {
        error_log('1989 SHACK stream error: ' . $e->getMessage());
        $message = 'The stream action could not be completed. Please try again.';
    }
}

$stmt = $pdo->query("
    SELECT
        s.id,
        s.title,
        s.category,
        s.stream_url,
        s.status,
        s.is_live,
        s.viewers,
        s.created_at,
        s.firebase_uid,
        cp.username
    FROM public.streams s
    LEFT JOIN public.community_profiles cp
        ON cp.firebase_uid = s.firebase_uid
    ORDER BY s.is_live DESC, s.created_at DESC
    LIMIT 100
");

$streams = $stmt->fetchAll();
?>
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SHACK Streams</title>
<style>
body {
    font-family: Arial, sans-serif;
    background: #111;
    color: white;
    text-align: center;
    padding: 20px;
}
.card {
    background: #222;
    margin: 12px auto;
    padding: 18px;
    border-radius: 10px;
    max-width: 550px;
    text-align: left;
}
input, select {
    box-sizing: border-box;
    width: 100%;
    padding: 12px;
    margin: 8px 0;
}
button {
    background: #ff0000;
    color: white;
    padding: 12px 20px;
    border: none;
    font-weight: bold;
    cursor: pointer;
}
a { color: #FFD700; }
.error { color: #ff7777; }
</style>
</head>
<body>

<h1 style="color:#FFD700;">SHACK Live Streams</h1>

<?php if ($message): ?>
<p class="error"><?= htmlspecialchars($message) ?></p>
<?php endif; ?>

<?php if ($firebaseUid): ?>
<p>
    Live as <b><?= htmlspecialchars($_SESSION['username'] ?? 'Member') ?></b>
    | <a href="logout.php">Logout</a>
</p>

<form method="post" class="card">
    <input type="hidden" name="csrf_token"
           value="<?= htmlspecialchars($_SESSION['csrf_token']) ?>">
    <input type="hidden" name="action" value="start">

    <input name="title"
           placeholder="What are you streaming?"
           maxlength="200" required>

    <select name="category">
        <option value="talk">Talk</option>
        <option value="music">Music</option>
        <option value="gaming">Gaming</option>
        <option value="selling">Selling</option>
    </select>

    <button type="submit" style="width:100%;">🔴 CREATE LIVE LISTING</button>
</form>
<?php else: ?>
<p><a href="login.php">Login</a> to start a stream.</p>
<?php endif; ?>

<hr style="border-color:#333;margin:30px 0;">

<h2>Streams</h2>

<?php foreach ($streams as $stream): ?>
<div class="card">
    <b><?= htmlspecialchars($stream['title']) ?></b><br>

    <small>
        Host: <?= htmlspecialchars($stream['username'] ?? 'Shack Member') ?>
        | <?= htmlspecialchars($stream['created_at']) ?>
    </small>

    <p style="color:<?= $stream['is_live'] ? '#ff4444' : '#aaa' ?>;">
        <?= $stream['is_live'] ? '● LIVE NOW' : '○ ENDED' ?>
        | <?= htmlspecialchars($stream['category']) ?>
    </p>

    <?php if (!empty($stream['stream_url'])): ?>
        <p><a href="<?= htmlspecialchars($stream['stream_url']) ?>"
              target="_blank" rel="noopener">Watch Stream</a></p>
    <?php endif; ?>

    <?php if (
        $stream['is_live'] &&
        $firebaseUid &&
        hash_equals($stream['firebase_uid'], $firebaseUid)
    ): ?>
    <form method="post">
        <input type="hidden" name="csrf_token"
               value="<?= htmlspecialchars($_SESSION['csrf_token']) ?>">
        <input type="hidden" name="action" value="end">
        <input type="hidden" name="stream_id"
               value="<?= htmlspecialchars($stream['id']) ?>">
        <button type="submit">End My Stream</button>
    </form>
    <?php endif; ?>
</div>
<?php endforeach; ?>

<?php if (!$streams): ?>
<p>No streams yet. Be the first to go live!</p>
<?php endif; ?>

<p><a href="index.php">Back to Home</a> |
<a href="posts.php">Posts</a></p>
</body>
</html>
