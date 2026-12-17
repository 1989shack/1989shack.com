
<?php
session_start();
require_once __DIR__ . '/Hyperdrive.php';

if (empty($_SESSION['login_csrf'])) {
    $_SESSION['login_csrf'] = bin2hex(random_bytes(32));
}

$message = '';

function firebaseRequest(string $url, array $payload): array
{
    $context = stream_context_create([
        'http' => [
            'method' => 'POST',
            'header' => "Content-Type: application/json\r\n",
            'content' => json_encode($payload),
            'timeout' => 15,
            'ignore_errors' => true,
        ]
    ]);

    $response = file_get_contents($url, false, $context);

    if ($response === false) {
        throw new RuntimeException('Firebase could not be reached.');
    }

    $data = json_decode($response, true);

    if (!is_array($data)) {
        throw new RuntimeException('Invalid Firebase response.');
    }

    return $data;
}

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    try {
        if (!hash_equals(
            $_SESSION['login_csrf'],
            $_POST['csrf_token'] ?? ''
        )) {
            throw new RuntimeException('Please refresh the page and try again.');
        }

        $apiKey = getenv('FIREBASE_WEB_API_KEY');

        if (!$apiKey) {
            throw new RuntimeException('Firebase login is not configured on the server.');
        }

        $email = trim($_POST['email'] ?? '');
        $password = $_POST['password'] ?? '';

        if (!filter_var($email, FILTER_VALIDATE_EMAIL) || $password === '') {
            throw new RuntimeException('Enter a valid email and password.');
        }

        // Authenticate against Firebase Auth.
        $signIn = firebaseRequest(
            'https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=' .
            rawurlencode($apiKey),
            [
                'email' => $email,
                'password' => $password,
                'returnSecureToken' => true
            ]
        );

        if (empty($signIn['idToken']) || empty($signIn['localId'])) {
            throw new RuntimeException('Email or password is incorrect.');
        }

        // Verify the ID token and retrieve the Firebase account.
        $lookup = firebaseRequest(
            'https://identitytoolkit.googleapis.com/v1/accounts:lookup?key=' .
            rawurlencode($apiKey),
            ['idToken' => $signIn['idToken']]
        );

        $account = $lookup['users'][0] ?? null;

        if (
            !$account ||
            empty($account['localId']) ||
            !hash_equals($signIn['localId'], $account['localId']) ||
            !empty($account['disabled'])
        ) {
            throw new RuntimeException('Firebase account verification failed.');
        }

        $firebaseUid = $account['localId'];
        $accountEmail = $account['email'] ?? $email;
        $displayName = trim($account['displayName'] ?? '');

        if ($displayName === '') {
            $displayName = explode('@', $accountEmail)[0];
        }

        $username = preg_replace('/[^a-zA-Z0-9_.-]/', '', $displayName);
        if ($username === '') {
            $username = 'member';
        }

        // Sync Firebase identity to Supabase profiles.
        $pdo = getDB();

        $profile = $pdo->prepare("
            INSERT INTO public.profiles
                (firebase_uid, email, display_name, avatar_url)
            VALUES
                (:uid, :email, :name, :avatar)
            ON CONFLICT (firebase_uid) DO UPDATE SET
                email = EXCLUDED.email,
                display_name = CASE
                    WHEN public.profiles.display_name IS NULL
                      OR public.profiles.display_name = ''
                    THEN EXCLUDED.display_name
                    ELSE public.profiles.display_name
                END,
                avatar_url = COALESCE(
                    EXCLUDED.avatar_url,
                    public.profiles.avatar_url
                ),
                updated_at = NOW()
        ");

        $profile->execute([
            ':uid' => $firebaseUid,
            ':email' => $accountEmail,
            ':name' => $displayName,
            ':avatar' => $account['photoUrl'] ?? null
        ]);

        // Create a community profile if this is the member's first login.
        $community = $pdo->prepare("
            INSERT INTO public.community_profiles
                (firebase_uid, username, avatar_url)
            VALUES
                (:uid, :username, :avatar)
            ON CONFLICT (firebase_uid) DO NOTHING
        ");

        $community->execute([
            ':uid' => $firebaseUid,
            ':username' => $username,
            ':avatar' => $account['photoUrl'] ?? null
        ]);

        // Use Firebase UID as the PHP session identity.
        session_regenerate_id(true);

        $_SESSION['firebase_uid'] = $firebaseUid;
        $_SESSION['user_id'] = $firebaseUid;
        $_SESSION['username'] = $username;
        $_SESSION['email'] = $accountEmail;

        unset($_SESSION['login_csrf']);

        header('Location: index.php');
        exit;

    } catch (Throwable $e) {
        error_log('1989 SHACK login error: ' . $e->getMessage());
        $message = 'Login failed. Check your email and password, then try again.';
    }
}
?>
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>1989 SHACK Login</title>
<style>
body {
    font-family: Arial, sans-serif;
    background: #111;
    color: white;
    text-align: center;
    padding: 40px 15px;
}
form {
    background: #222;
    padding: 24px;
    display: inline-block;
    border-radius: 12px;
    width: 100%;
    max-width: 360px;
}
input {
    box-sizing: border-box;
    padding: 12px;
    display: block;
    margin: 12px 0;
    width: 100%;
    border-radius: 8px;
    border: 1px solid #555;
}
button {
    background: #FFD700;
    padding: 12px 20px;
    border: none;
    font-weight: bold;
    width: 100%;
    cursor: pointer;
    border-radius: 8px;
}
a { color: #FFD700; }
.error { color: #ff7777; }
</style>
</head>
<body>
<h1 style="color:#FFD700;">1989 SHACK Login</h1>

<?php if ($message): ?>
<p class="error"><?= htmlspecialchars($message) ?></p>
<?php endif; ?>

<form method="post">
    <input type="hidden" name="csrf_token"
           value="<?= htmlspecialchars($_SESSION['login_csrf']) ?>">

    <input name="email" type="email"
           placeholder="Firebase account email" required>

    <input name="password" type="password"
           placeholder="Password" required>

    <button type="submit">Login with Firebase</button>
</form>

<br><br>
<a href="index.php">Back to Home</a>
</body>
</html>
