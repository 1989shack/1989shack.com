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
            throw new RuntimeException('Invalid request. Refresh and try again.');
        }

        $content = trim($_POST['content'] ?? '');

        if ($content === '' || mb_strlen($content) > 10000) {
            throw new RuntimeException('Write a post of up to 10,000 characters.');
        }

        $stmt = $pdo->prepare("
            INSERT INTO public.posts (firebase_uid, content)
            VALUES (?, ?)
        ");
        $stmt->execute([$firebaseUid, $content]);

        header('Location: posts.php');
        exit;

    } catch (Throwable $e) {
        error_log('1989 SHACK post error: ' . $e->getMessage());
        $message = 'Your post could not be published. Please try again.';
    }
}

$stmt = $pdo->query("
    SELECT
        p.id,
        p.content,
        p.image,
        p.created_at,
        cp.username,
        cp.avatar_url,
        (SELECT COUNT(*) FROM public.post_likes l
         WHERE l.post_id = p.id) AS like_count,
        (SELECT COUNT(*) FROM public.comments c
         WHERE c.post_id = p.id) AS comment_count
    FROM public.posts p
    LEFT JOIN public.community_profiles cp
        ON cp.firebase_uid = p.firebase_uid
    ORDER BY p.created_at DESC
    LIMIT 50
");

$posts = $stmt->fetchAll();
$username = $_SESSION['username'] ?? '';
?>
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SHACK Community Feed</title>
<style>
body {
    font-family: Arial, sans-serif;
    background: #111;
    color: white;
    padding: 20px;
    margin: 0;
}
.container { max-width: 700px; margin: auto; }
.card {
    background: #222;
    margin: 14px 0;
    padding: 18px;
    border-radius: 12px;
    text-align: left;
}
textarea {
    box-sizing: border-box;
    width: 100%;
    height: 100px;
    padding: 12px;
    background: #333;
    color: white;
    border: 1px solid #555;
    border-radius: 8px;
}
button {
    background: #FFD700;
    padding: 11px 18px;
    border: none;
    font-weight: bold;
    cursor: pointer;
    border-radius: 8px;
}
a { color: #FFD700; }
.meta { color: #aaa; font-size: 12px; }
.error { color: #ff7777; }
</style>
</head>
<body>
<div class="container">
<h1 style="color:#FFD700;">SHACK Feed</h1>

<?php if ($firebaseUid): ?>
<div class="card">
    <p>Posting as <b><?= htmlspecialchars($username) ?></b></p>

    <?php if ($message): ?>
        <p class="error"><?= htmlspecialchars($message) ?></p>
    <?php endif; ?>

    <form method="post">
        <input type="hidden" name="csrf_token"
               value="<?= htmlspecialchars($_SESSION['csrf_token']) ?>">
        <textarea name="content"
                  placeholder="What's happening in SHACK?"
                  required maxlength="10000"></textarea>
        <br><br>
        <button type="submit">Post to SHACK</button>
    </form>
</div>
<?php else: ?>
<p><a href="login.php">Login</a> to publish a post. You can still read below.</p>
<?php endif; ?>

<h2>Recent Posts</h2>

<?php foreach ($posts as $post): ?>
<div class="card">
    <b style="color:#FFD700;">
        <?= htmlspecialchars($post['username'] ?? 'Shack Member') ?>
    </b>
    <p class="meta"><?= htmlspecialchars($post['created_at']) ?></p>

    <p style="white-space:pre-wrap;line-height:1.5;">
        <?= htmlspecialchars($post['content']) ?>
    </p>

    <?php if (!empty($post['image'])): ?>
        <img src="<?= htmlspecialchars($post['image']) ?>"
             alt="Post image"
             style="max-width:100%;border-radius:8px;">
    <?php endif; ?>

    <p class="meta">
        ❤️ <?= (int)$post['like_count'] ?> Likes
        &nbsp; 💬 <?= (int)$post['comment_count'] ?> Comments
    </p>
</div>
<?php endforeach; ?>

<?php if (!$posts): ?>
<p>No posts yet. Be the first!</p>
<?php endif; ?>

<p><a href="index.php">Back to Home</a></p>
</div>
</body>
</html>
